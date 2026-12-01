"""Regressions from the OPKC data-pointer comparison (2026-11-24 creation runs).

Waickman 2024: a Day x participant sheet mapped as id '301' / value '302' failed verification, and the
retry dropped the source as 'other'. Jones 2021: the curators' per-person time series is JSON.
"""
import json
from types import SimpleNamespace

from config import Config
from core.data_access import WIDE, verify_table
from core.steps import init_state

WIDE_SHEET = [['Day', '301', '302', '303'], ['0', '1', '1', '1'], ['1', '3.2', '2.0', '1'], ['2', '5.1', '4.4', '2.2']]


def test_two_individual_headers_as_id_and_value_verify_as_wide_table():
    result = verify_table(WIDE_SHEET, {'file': 'source.xlsx', 'sheet': 'Figure 1B'},
                          {'individual_id': '301', 'time': 'Day', 'measurement': '302'}, 'read_spreadsheet')
    assert result['status'] == 'verified', result.get('reason')
    assert result['layout'] == 'wide' and result['columns']['individual_id'].startswith(WIDE)


def test_long_mapping_without_repeats_hints_at_wide_layout():
    head = [['Day', 'Code', 'P01', 'P02', 'P03', 'P04', 'P05'], ['0', 'x', '1', '2', '3', '4', '5'],
            ['1', 'y', '4', '5', '6', '7', '8']]
    result = verify_table(head, {'file': 'f.csv'}, {'individual_id': 'Code', 'time': 'Day', 'measurement': 'P01'}, 'read_csv')
    assert result['status'] == 'unverified' and WIDE in result['reason']
    plain = verify_table([['id', 'day', 'ct'], ['A', '0', '30'], ['B', '1', '31']], {'file': 'f.csv'},
                         {'individual_id': 'id', 'time': 'day', 'measurement': 'ct'}, 'read_csv')
    assert WIDE not in plain['reason']   # no individual-like columns: no hint


def test_long_table_with_participant_and_numbered_measures_stays_long():
    # Savela 2022: 'Participant' and 'Viral Load N1' both contain id-like tokens; this is a long table.
    head = [['Participant', 'Days Post-Enrollment', 'Sample Type', 'Viral Load N1 (copies/mL)', 'Viral Load N2 (copies/mL)'],
            ['P1', '0', 'saliva', '10', '11'], ['P1', '1', 'saliva', '20', '21'], ['P2', '0', 'saliva', '30', '31']]
    result = verify_table(head, {'file': 'Fig_2A_data.xlsx'}, {'individual_id': 'Participant', 'time': 'Days Post-Enrollment',
                          'measurement': 'Viral Load N1 (copies/mL)'}, 'read_spreadsheet')
    assert result['status'] == 'verified' and result.get('layout') != 'wide', result.get('reason')
    single = [head[0], ['P1', '0', 'saliva', '10', '11'], ['P2', '1', 'saliva', '20', '21']]
    result = verify_table(single, {'file': 'f.xlsx'}, {'individual_id': 'Participant', 'time': 'Days Post-Enrollment',
                          'measurement': 'Viral Load N1 (copies/mL)'}, 'read_spreadsheet')
    assert result['status'] == 'unverified' and WIDE not in result['reason']


def test_retry_cannot_silently_drop_a_source_chosen_as_kinetics():
    from core.inspection import inspect_data

    class Backend:
        def data_sources(self):
            return {'status': 'complete', 'sources': [{'url': 'https://example.org/d', 'file': 'cows.csv', 'format': '.csv'}]}

        def peek_table(self, url, file, sheet=None, row_offset=0):
            return {'head': [['id', 'day', 'ct'], ['A', '0', '30'], ['B', '1', '31'], ['C', '2', '29']], 'file': file}

    class LLM:
        calls = 0

        def complete(self, *args, **kwargs):
            LLM.calls += 1
            relevance = 'individual_kinetics' if LLM.calls == 1 else 'other'
            return {'mappings': [{'source_id': 'file-0', 'relevance': relevance, 'id_column': 'id',
                                  'time_column': 'day', 'value_column': 'ct', 'reason': 'no repeats in preview'}]}

    ctx = SimpleNamespace(cfg=Config(), llm=LLM(), tool_backend=Backend())
    inventory = inspect_data(init_state('p1'), ctx)['inspection']['inventory']
    entry = next(e for e in inventory if e['source_id'] == 'file-0')
    assert LLM.calls >= 2
    assert entry['status'] == 'uncertain' and entry['relevance'] == 'uncertain'
    assert 'selected as individual kinetics' in entry['reason']


PEOPLE = {'nPeople': 2, 'people': [
    {'personHash': 'a1', 'gender': 'F', 'onset': None, 'viralLoad': [0.0, 4.1, 3.9],
     'date': ['2020-10-02', '2020-10-09', '2020-10-23'], 'age': [15.8, 15.8, 15.9], 'B117': False},
    {'personHash': 'b2', 'gender': 'M', 'onset': '2020-11-01', 'viralLoad': [5.0, 2.0],
     'date': ['2020-11-02', '2020-11-05'], 'age': [40.0, 40.0], 'B117': True}]}


def test_nested_json_series_become_long_rows(tmp_path):
    from agents.common.tables import read_json, read_table_rows
    path = tmp_path / 'min-3-timeseries.json'
    path.write_text(json.dumps(PEOPLE))
    rows = read_table_rows(path)
    header = rows[0]
    assert header[:3] == ['personHash', 'gender', 'onset'] and 'viralLoad' in header and 'date' in header
    assert len(rows) == 1 + 5
    first = dict(zip(header, rows[1]))
    assert first['personHash'] == 'a1' and first['viralLoad'] == '0.0' and first['date'] == '2020-10-02'
    assert first['onset'] is None and first['B117'] == 'FALSE'
    assert read_json(path.read_bytes(), max_rows=2) == rows[:3]
    # A plain list of records is a table as is; the individual repeats across rows -> verifiable.
    path.write_text(json.dumps([{'id': 'A', 'day': 0, 'ct': 30}, {'id': 'A', 'day': 1, 'ct': 28}]))
    result = verify_table(read_table_rows(path), {'file': 'x.json'},
                          {'individual_id': 'id', 'time': 'day', 'measurement': 'ct'}, 'read_json')
    assert result['status'] == 'verified'


def test_json_without_records_is_rejected(tmp_path):
    import pytest
    from agents.common.tables import read_json
    path = tmp_path / 'meta.json'
    path.write_text(json.dumps({'version': 1, 'values': [1, 2, 3]}))
    with pytest.raises(ValueError):
        read_json(path)


def _kinetics(value='Viral Load N1'):
    return [['Participant', 'Day', 'Sample Type', value], ['P1', '0', 'saliva', '10'], ['P1', '1', 'saliva', '20'],
            ['P2', '0', 'saliva', '30'], ['P2', '1', 'saliva', '40']]


class _Repo:
    """Backend with named CSV heads; data_sources lists them in the given order."""
    def __init__(self, heads):
        self.heads, self.peeked = heads, []

    def data_sources(self):
        return {'status': 'complete', 'sources': [{'url': 'https://example.org/repo', 'file': name, 'format': '.csv'}
                                                  for name in self.heads]}

    def peek_table(self, url, file, sheet=None, row_offset=0):
        self.peeked.append(file)
        return {'head': self.heads[file], 'file': file}


class _MapFirst:
    """Maps the first previewed source with the columns it actually has."""
    def complete(self, role, pid, system, user, schema, **kwargs):
        props = schema['properties']['mappings']['items']['properties']
        values = props['value_column']['enum']
        value = 'Viral Load N1' if 'Viral Load N1' in values else next(v for v in values if 'Viral' in v)
        return {'mappings': [{'source_id': props['source_id']['enum'][0], 'relevance': 'individual_kinetics',
                              'id_column': 'Participant', 'time_column': 'Day', 'value_column': value, 'reason': 'kinetics'}]}


def test_sibling_files_with_the_verified_columns_are_verified_without_the_model():
    from core.inspection import inspect_data
    heads = {'Fig_2A_data.csv': _kinetics(), 'Fig_2C_data.csv': _kinetics(),
             'SI_Fig_4G_data.csv': _kinetics('Adjusted Viral Load N1'),
             **{f'calibration_{i}.csv': [['Standard', 'Cq'], ['1', '30'], ['2', '28']] for i in range(6)}}
    ctx = SimpleNamespace(cfg=Config(max_inspection_previews=1), llm=_MapFirst(), tool_backend=_Repo(heads))
    inspection = inspect_data(init_state('p1'), ctx)['inspection']
    verified = {e['file'] for e in inspection['inventory'] if e['status'] == 'verified'}
    assert verified == {'Fig_2A_data.csv', 'Fig_2C_data.csv', 'SI_Fig_4G_data.csv'}
    assert inspection['verified_sources'] == 3
    siblings = [e for e in inspection['inventory'] if e.get('sibling_of')]
    assert len(siblings) == 2 and all('checked by code' in e['reason'] for e in siblings)


def test_small_repository_opens_every_table():
    from core.inspection import inspect_data
    heads = {f'table_{i}.csv': [['a', 'b'], ['1', '2']] for i in range(8)}

    class LLM:
        def complete(self, *args, **kwargs):
            return {'mappings': []}
    repo = _Repo(heads)
    inspection = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(max_inspection_previews=6), llm=LLM(),
                                                                tool_backend=repo))['inspection']
    assert {p.get('file') for p in inspection['previews'] if p.get('file')} == set(heads)   # every table opened
    many = {f'table_{i}.csv': [['a', 'b'], ['1', '2']] for i in range(12)}   # well over budget: still bounded
    inspection = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(max_inspection_previews=6), llm=LLM(),
                                                                tool_backend=_Repo(many)))['inspection']
    assert len(inspection['previews']) == 6 and inspection['status'] == 'budget_limited'   # no slack applied


def test_mapping_prompt_admits_pooled_vector_surveillance():
    import inspect as pyinspect
    from core import inspection
    source = pyinspect.getsource(inspection.inspect_data)
    assert 'Pooled vector surveillance is in scope' in source and 'trap/site as id_column' in source


def test_sibling_calls_share_their_templates_source_review():
    from core.source_review import review_sources
    from test_relevance_recovery import _review_case
    state, item = _review_case()
    template = state['tool_log'][0]
    sibling = {**template, 'id': 'locator-inspect-9', 'sibling_of': template['id'],
               'result': {**template['result'], 'location': {'file': 'raw_fig2.csv'}}}
    state['tool_log'] = [template, sibling]

    class LLM:
        calls = []

        def complete(self, role, pid, system, user, schema, **kwargs):
            LLM.calls.append(schema['properties']['sources']['items']['properties']['source_id']['enum'])
            return {'sources': [item]}
    update = review_sources(state, SimpleNamespace(cfg=Config(max_source_reviews=1), llm=LLM()))
    assert LLM.calls == [[template['id']], [template['id']]]   # Reader + Critic on the template only
    reviews = update['source_reviews']
    assert reviews[sibling['id']] is reviews[template['id']] and reviews[template['id']]['status'] == 'relevant'
