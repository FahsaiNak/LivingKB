"""F01/F03: file naming never changes policy, and status writes preserve the desk."""
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent import intake

FIXTURES = Path(__file__).parent / 'fixtures/screening_outputs'
ROOT = Path(__file__).resolve().parents[2]
DOI = '10.1038/s41564-022-01105-z'


@pytest.fixture
def desk(tmp_path):
    for name in ('10_1038_s41564_022_01105_z.json', '10_1038_s41467_023_41941_z.json'):
        shutil.copy(FIXTURES / name, tmp_path / name)
    return tmp_path


def read(root, name='10_1038_s41564_022_01105_z.json'):
    return json.loads((root / name).read_text())


def write(root, payload, name='10_1038_s41564_022_01105_z.json'):
    (root / name).write_text(json.dumps(payload))


def load(root, form):
    payload = read(root)
    if form == 'single_file':
        return intake.load_intake(root / '10_1038_s41564_022_01105_z.json')
    keys = {'doi': payload['doi'], 'paper_id': payload['record']['paper_id'],
            'record_id': payload['record']['record_id'], 'filename': '10_1038_s41564_022_01105_z.json',
            'absolute_file': str(root / '10_1038_s41564_022_01105_z.json')}
    return intake.load_intake(root, keys[form])


@pytest.mark.parametrize('form', ['doi', 'paper_id', 'record_id', 'filename', 'absolute_file', 'single_file'])
@pytest.mark.parametrize('change', ['pending', 'excluded', 'acquisition_not_ready'])
def test_every_input_form_rejects_ineligible_records(desk, form, change):
    payload = read(desk)
    if change == 'pending':
        payload['status'] = 'pending_review'
        payload['record']['review'].update(required=True, curator=None)
    elif change == 'excluded':
        payload['record']['label']['status'] = 'NA'
    else:
        payload['data_acquisition']['screening_handoff_ready'] = False
    write(desk, payload)
    with pytest.raises(ValueError, match='not ready'):
        load(desk, form)


@pytest.fixture(scope='module')
def current_record(tmp_path_factory):
    output = tmp_path_factory.mktemp('current-screening')
    code = ("import sys; sys.path[:0]=['tests','.']; import conftest; from harness import run; "
            "run('mock', ['p1'], quiet=True, out_dir=sys.argv[1])")
    subprocess.run([sys.executable, '-c', code, str(output)], cwd=ROOT / 'screening',
                   check=True, capture_output=True, text=True)
    return json.loads((output / 'p1.json').read_text())


@pytest.mark.parametrize('change', ['pending', 'no_final_label', 'recovery'])
def test_current_review_and_recovery_fields_block_intake(tmp_path, current_record, change):
    record = copy.deepcopy(current_record)
    if change == 'pending':
        record['review_status'] = 'pending'
        record['final_label'] = None
    elif change == 'no_final_label':
        record['final_label'] = None
    else:
        record['verification_resolution'] = {'route': 'recovery_needed', 'tasks': []}
    payload = {'doi': record['paper']['doi'], 'status': 'screened', 'record': record}
    write(tmp_path, payload)
    with pytest.raises(ValueError, match='not ready'):
        intake.load_intake(tmp_path / '10_1038_s41564_022_01105_z.json')
    assert intake.list_ready(tmp_path)[0] == []


@pytest.mark.parametrize('mutation', ['missing_identity', 'future_version'])
def test_malformed_or_unknown_screening_contract_is_rejected(desk, mutation):
    payload = read(desk)
    if mutation == 'missing_identity':
        del payload['record']['record_id']
    else:
        payload['record']['schema_version'] = '1.999'
    write(desk, payload)
    with pytest.raises(ValueError, match='schema|record_id'):
        intake.load_intake(desk / '10_1038_s41564_022_01105_z.json')


def test_first_status_write_preserves_other_papers_and_metadata(desk):
    before = intake.load_index(desk)
    intake.mark_status(desk, DOI, before[DOI]['record_id'], 'kb_review_pending', thread_id='t1')
    after = intake.load_index(desk)
    assert set(after) == set(before)
    for key in before:
        for field in ('paper_id', 'record_id', 'screening_label', 'review_status', 'record_path'):
            assert after[key][field] == before[key][field]
    other = next(k for k in before if k != DOI)
    assert other in intake.list_ready(desk)[0]
    with pytest.raises(ValueError, match='not ready'):
        intake.load_intake(desk / '10_1038_s41564_022_01105_z.json')


def test_aliases_resolve_to_one_canonical_status_key(desk):
    payload = read(desk)
    for form in ('doi', 'paper_id', 'record_id', 'filename', 'absolute_file', 'single_file'):
        assert load(desk, form).key == DOI
    intake.mark_status(desk, '10_1038_s41564_022_01105_z.json', payload['record']['record_id'], 'kb_no_change')
    assert set(intake.load_index(desk)) == {DOI, read(desk, '10_1038_s41467_023_41941_z.json')['doi']}
    assert intake.load_index(desk)[DOI]['processing_status'] == 'kb_no_change'


def test_partial_index_is_repaired_without_losing_status_and_new_files(desk):
    record = read(desk)['record']
    (desk / 'paper_status_index.json').write_text(json.dumps({DOI: {
        'record_id': record['record_id'], 'processing_status': 'kb_no_change', 'kb_thread_id': 'old'}}))
    index = intake.load_index(desk)
    assert len(index) == 2 and index[DOI]['kb_thread_id'] == 'old'
    assert index[DOI]['record_path'] == '10_1038_s41564_022_01105_z.json'
    shutil.copy(FIXTURES / '10_1128_jcm_01785_21.json', desk / '10_1128_jcm_01785_21.json')
    assert len(intake.load_index(desk)) == 3


def test_rescreen_invalidates_old_status_and_rejects_stale_writes(desk):
    payload = read(desk)
    old_id = payload['record']['record_id']
    intake.mark_status(desk, DOI, old_id, 'kb_review_pending', thread_id='old')
    payload['record']['record_id'] = 'scr-new-run'
    write(desk, payload)
    index = intake.load_index(desk)
    assert index[DOI]['record_id'] == 'scr-new-run'
    assert index[DOI]['processing_status'] == 'screened' and 'kb_thread_id' not in index[DOI]
    with pytest.raises(RuntimeError, match='changed since intake'):
        intake.mark_status(desk, DOI, old_id, 'kb_updated')


def test_standalone_json_does_not_downgrade_rejected_screening_to_paper_text(desk, monkeypatch):
    monkeypatch.setenv('KB_CHECKPOINT_DB', str(desk / 'checkpoints.sqlite'))
    import run_maintenance
    payload = read(desk)
    payload['status'] = 'pending_review'
    write(desk, payload)

    class NoModel:
        def invoke(self, *args, **kwargs):
            pytest.fail('Rejected screening JSON reached standalone model execution')

    monkeypatch.setattr(run_maintenance, 'graph', NoModel())
    with pytest.raises(ValueError, match='not ready'):
        run_maintenance.run_standalone(desk / '10_1038_s41564_022_01105_z.json')


@pytest.mark.parametrize('bad', [{'record': []}, {'schema_version': '1.6', 'paper': 'bad'}])
def test_malformed_messages_are_reported_not_executed(desk, bad):
    write(desk, bad)
    with pytest.raises(ValueError, match='schema'):
        intake.load_intake(desk / '10_1038_s41564_022_01105_z.json')
    assert intake.list_ready(desk)[0] == [read(desk, '10_1038_s41467_023_41941_z.json')['doi']]


def test_existing_index_cannot_override_a_new_pending_source(desk):
    index = intake.load_index(desk)
    (desk / 'paper_status_index.json').write_text(json.dumps(index))
    payload = read(desk)
    payload['status'] = 'pending_review'
    write(desk, payload)
    with pytest.raises(ValueError, match='not ready'):
        intake.load_intake(desk / '10_1038_s41564_022_01105_z.json')


def test_filename_still_requires_explicit_demo_opt_in(desk):
    index = intake.load_index(desk)
    index[DOI]['review_status'] = 'demo_auto_curator'
    (desk / 'paper_status_index.json').write_text(json.dumps(index))
    with pytest.raises(ValueError, match='demo_auto_curator'):
        intake.load_intake(desk / '10_1038_s41564_022_01105_z.json')
    assert intake.load_intake(desk / '10_1038_s41564_022_01105_z.json', allow_demo=True).key == DOI


def test_conflicting_legacy_alias_statuses_do_not_reopen_a_processed_record(desk):
    entry = intake.load_index(desk)[DOI]
    (desk / 'paper_status_index.json').write_text(json.dumps({
        DOI: {**entry, 'processing_status': 'kb_updated'},
        '10_1038_s41564_022_01105_z.json': {**entry, 'processing_status': 'screened'},
    }))
    assert DOI not in intake.list_ready(desk)[0]
    with pytest.raises(ValueError, match='conflicting'):
        intake.load_intake(desk / '10_1038_s41564_022_01105_z.json')


def test_current_resolved_screening_record_is_accepted(tmp_path, current_record):
    payload = {'doi': current_record['paper']['doi'], 'status': 'screened',
               'record': current_record}
    write(tmp_path, payload)
    item = intake.load_intake(tmp_path / '10_1038_s41564_022_01105_z.json')
    release=json.loads(intake.settings.store.SCHEMA_PATH.read_text())['version']
    assert item.record['schema_version'] == item.record['schema_vocabulary']['version'] == release
    assert item.record['final_label'] == 'DE'
    assert item.key in intake.list_ready(tmp_path)[0]


def test_release_and_historical_screening_versions_are_supported():
    release=json.loads(intake.settings.store.SCHEMA_PATH.read_text())['version']
    assert intake.is_supported_schema(release)
    assert all(intake.is_supported_schema(f'1.{minor}') for minor in range(8))
    assert not intake.is_supported_schema('999.0.0')


def test_current_release_rejects_mismatched_vocabulary(tmp_path,current_record):
    record=copy.deepcopy(current_record)
    record['schema_vocabulary']['version']='0.0.0'
    write(tmp_path,{'doi':record['paper']['doi'],'status':'screened','record':record})
    with pytest.raises(ValueError,match='schema_vocabulary'):
        intake.load_intake(tmp_path/'10_1038_s41564_022_01105_z.json')
