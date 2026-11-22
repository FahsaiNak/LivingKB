"""The action and screening agents share OPKC fields, never identifier aliases."""
import csv
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from agent import columns, database, settings

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / 'KB/opkc/schema.json'
ESSENTIAL = {'Pathogen', 'TimeDays', 'Biomarker', 'BiomarkerQuantity', 'AssayType',
             'Units', 'DOI', 'IndivID', 'IndivSpecies'}


def test_default_schema_is_shared_and_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.delenv('OPKC_SCHEMA_PATH', raising=False)
    monkeypatch.chdir(tmp_path)
    assert settings.schema_path() == SHARED
    schema = columns.load_schema()
    with (ROOT / 'KB/opkc/opkc.csv').open() as f:
        assert list(schema['fields']) == next(csv.reader(f))
    assert set(columns.essential_columns(schema, schema['fields'])) == ESSENTIAL
    assert schema['fields']['IndivID']['definition'] != schema['fields']['GlobalIndivID']['definition']
    assert columns.resolve_column('IndivID', schema['fields']) == ('IndivID', None)
    assert columns.resolve_column('GlobalIndivID', schema['fields']) == ('GlobalIndivID', None)


def proposal(study='StudyA', local='1', global_id=None):
    changes = [NS(field=f, old_value=None, new_value=v, evidence_ids=[f])
               for f, v in [('StudyID', study), ('IndivID', local)] if v is not None]
    if global_id is not None:
        changes.append(NS(field='GlobalIndivID', old_value=None, new_value=global_id,
                          evidence_ids=['IndivID']))
    return NS(action='recruit', changes=changes, target_rows=[])


def test_recruit_derives_global_id_without_replacing_local_id():
    names = ['StudyID', 'IndivID', 'GlobalIndivID']
    for study in ['StudyA', 'StudyB']:
        result, errors = columns.normalize_proposal(proposal(study=study), names)
        assert not errors
        changes = {c.field: c for c in result.changes}
        assert changes['IndivID'].new_value == '1'
        assert changes['GlobalIndivID'].new_value == study + '_1'
        assert set(changes['GlobalIndivID'].evidence_ids) == {'StudyID', 'IndivID'}
        twice, errors = columns.normalize_proposal(result, names)
        assert not errors and len(twice.changes) == 3


@pytest.mark.parametrize('study,local', [(None, '1'), ('StudyA', None), ('', '1'),
                                          ('StudyA', ''), ('<NA>', '1'), ('StudyA', 'nan')])
def test_missing_components_do_not_generate_global_ids(study, local):
    result, errors = columns.normalize_proposal(proposal(study, local),
                                                ['StudyID', 'IndivID', 'GlobalIndivID'])
    assert not errors
    assert 'GlobalIndivID' not in {c.field for c in result.changes}


def test_conflicting_global_id_is_rejected():
    _, errors = columns.normalize_proposal(proposal(global_id='StudyB_1'),
                                           ['StudyID', 'IndivID', 'GlobalIndivID'])
    assert any('GlobalIndivID' in e and 'StudyA_1' in e for e in errors)


def test_row_targets_use_canonical_identity_names_and_keep_local_fallback():
    assert database._row_identity({'StudyID': 'A', 'GlobalIndivID': 'A_1',
                                   'IndivID': '1', 'TimeDays': '1.0'}) == {
        'StudyID': 'A', 'GlobalIndivID': 'A_1', 'TimeDays': '1'}
    assert database._row_identity({'StudyID': 'A', 'IndivID': '1'}) == {
        'StudyID': 'A', 'IndivID': '1'}


def test_schema_tool_returns_full_shared_vocabulary_for_selected_fields(real_env):
    from agent.tools import get_opkc_schema
    result = json.loads(get_opkc_schema.invoke({'fields': ['IndivID', 'TimeDays']}))
    schema = columns.load_schema()
    assert set(result['fields']) == {'IndivID', 'TimeDays'}
    for field in result['fields']:
        assert result['fields'][field]['definition'] == schema['fields'][field]['definition']
        assert result['fields'][field]['counterexamples'] == schema['fields'][field]['counterexamples']
        assert result['fields'][field]['allowed_derivations'] == schema['fields'][field]['allowed_derivations']


@pytest.mark.parametrize('local', ['001', '0'])
def test_local_identifier_format_is_preserved(local):
    result, errors = columns.normalize_proposal(proposal(local=local),
                                                ['StudyID', 'IndivID', 'GlobalIndivID'])
    assert not errors
    assert {c.field: c.new_value for c in result.changes}['GlobalIndivID'] == 'StudyA_' + local


def test_light_mode_includes_shared_counterexamples(real_env):
    from agent.light import kb_context
    context = kb_context({'paper': {}, 'kb_match': None})
    counterexample = columns.load_schema()['fields']['Units']['counterexamples'][0]
    assert counterexample in context


def test_demo_scratch_copy_retains_shared_contract(tmp_path):
    import shutil
    import run_demo
    project = tmp_path / 'source/screening'
    project.mkdir(parents=True)
    (project / 'core').mkdir()
    (project / 'core/__init__.py').write_text('')
    shutil.copy(ROOT / 'screening/core/vocabulary.py', project / 'core/vocabulary.py')
    (project.parent / 'KB/opkc').mkdir(parents=True)
    shutil.copy(SHARED, project.parent / 'KB/opkc/schema.json')
    (project / 'run_demo.py').write_text(
        'from core.vocabulary import OPKC_SCHEMA\n'
        'from pathlib import Path\n'
        'assert len(OPKC_SCHEMA["fields"]) == 41\n'
        'Path("outputs").mkdir()\n'
        'Path("outputs/paper_status_index.json").write_text("{}")\n')
    dest = tmp_path / 'scratch/screening'
    run_demo.screener_output(project, dest)
    assert (dest.parent / 'KB/opkc/schema.json').read_bytes() == SHARED.read_bytes()


def test_default_kb_is_central_and_custom_kb_does_not_read_frozen_references(tmp_path, monkeypatch):
    monkeypatch.delenv('OPKC_KB_PATH', raising=False)
    monkeypatch.delenv('OPKC_CORPUS_DIR', raising=False)
    monkeypatch.chdir(tmp_path)
    expected = ROOT / 'KB/opkc'
    assert settings.kb_path() == expected / 'opkc.csv'
    assert settings.corpus_dir() == expected
    monkeypatch.setenv('OPKC_KB_PATH', str(tmp_path / 'other.csv'))
    assert settings.corpus_dir() is None


def test_writing_the_central_target_refreshes_derived_metadata_on_a_private_copy(tmp_path, monkeypatch):
    from KB.opkc import store
    import hashlib
    import shutil
    shutil.copy(SHARED, tmp_path / 'schema.json')
    header = ','.join(json.loads(SHARED.read_text())['fields']) + '\n'
    import csv, io
    buffer = io.StringIO()
    fields = list(json.loads(SHARED.read_text())['fields'])
    csv.DictWriter(buffer, fieldnames=fields, lineterminator='\n').writerow(
        {'StudyID': 'RefreshTest', 'DOI': '10.1234/refresh', 'TimeDays': '0'})
    first = buffer.getvalue()
    path = tmp_path / 'opkc.csv'
    path.write_text(header + first)
    store.refresh(tmp_path)
    refresh = store.refresh
    monkeypatch.setattr(store, 'KB_PATH', path)
    monkeypatch.setattr(store, 'refresh', lambda: refresh(tmp_path))
    monkeypatch.setenv('OPKC_KB_PATH', str(path))
    frame = database.load_kb()
    frame.loc[0, 'TimeDays'] = '999'
    database.save_kb(frame)
    report = json.loads((tmp_path / 'inspection/summary.json').read_text())
    assert report['source_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report['row_count'] == 1
