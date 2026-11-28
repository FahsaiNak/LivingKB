"""Human-feedback memory: recording, recall, DOI normalization and prompt notes."""
import json

import pytest

from agents.common import memory


@pytest.fixture
def store(tmp_path):
    return tmp_path / 'memory.json'


def test_store_path_follows_config_enabled_flag(tmp_path):
    enabled = {'memory': {'enabled': True, 'path': str(tmp_path / 'm.json')}}
    assert memory.store_path(enabled) == (tmp_path / 'm.json').resolve()
    assert memory.store_path({'memory': {'enabled': False, 'path': None}}) is None
    assert memory.store_path({}) is None


def test_missing_store_reads_as_empty(store):
    assert memory.recall(store, '10.1/x') is None
    assert memory.screening_note(store, '10.1/x') == ''
    assert memory.action_note(store, '10.1/x') == ''


def test_screening_decision_is_remembered_and_keyed_by_normalized_doi(store):
    memory.remember_screening(store, 'https://doi.org/10.1101/2020.03.09.20032896v2',
                              decision='override', label='NA', note='model-only')
    for variant in ('10.1101/2020.03.09.20032896', 'doi:10.1101/2020.03.09.20032896',
                    '10.1101/2020.03.09.20032896v5'):
        entry = memory.last_screening(store, variant)
        assert entry is not None and entry['label'] == 'NA' and entry['decision'] == 'override'
    assert 'NA' in memory.screening_note(store, '10.1101/2020.03.09.20032896')


def test_action_decision_is_scoped_per_measurement_stream(store):
    doi = '10.1038/s41564-022-01105-z'
    memory.remember_action(store, doi, decision='reject', action='recruit',
                           warnings=['time unit inferred'], source_mapping_id='src-1')
    memory.remember_action(store, doi, decision='approve', action='recruit', source_mapping_id='src-2')
    assert memory.last_action(store, doi, 'src-1')['decision'] == 'reject'
    assert memory.last_action(store, doi, 'src-2')['decision'] == 'approve'
    # No stream given: the most recent decision overall.
    assert memory.last_action(store, doi)['decision'] == 'approve'
    assert 'rejected' in memory.action_note(store, doi, 'src-1')
    assert 'time unit inferred' in memory.action_note(store, doi, 'src-1')


def test_history_is_append_only_and_newest_last(store):
    doi = '10.1/x'
    memory.remember_screening(store, doi, decision='accept', label='DE')
    memory.remember_screening(store, doi, decision='override', label='DME')
    history = memory.recall(store, doi)['screening']
    assert [e['label'] for e in history] == ['DE', 'DME']


def test_entries_without_a_doi_are_ignored(store):
    assert memory.remember_screening(store, None, decision='accept', label='DE') is None
    assert memory.remember_screening(store, '  ', decision='accept', label='DE') is None
    assert not store.exists()


def test_store_is_valid_json_on_disk(store):
    memory.remember_action(store, '10.1/x', decision='approve', action='no_action')
    data = json.loads(store.read_text())
    assert data['version'] == memory.VERSION
    assert '10.1/x' in data['papers']
