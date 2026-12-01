import copy
import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from agent import application, settings
from agent.models import KBChangeProposal, FieldChange, RowTarget, RowRevision
from test_extraction import extraction_case, run


@pytest.fixture
def application_case(extraction_case, monkeypatch):
    root, bundle, plan, record = extraction_case
    target = root / 'opkc.csv'
    schema = json.loads(settings.schema_path().read_text())
    target.write_text(','.join(schema['fields']) + '\n')
    monkeypatch.setenv('OPKC_KB_PATH', str(target))
    proposal = KBChangeProposal(action='recruit', extraction_plan=plan,
                               reasoning_summary='Complete source', confidence=0.9)
    candidates = run(extraction_case)
    dependencies = [{'path': str(root / bundle['artifacts'][0]['path']),
                     'sha256': bundle['artifacts'][0]['sha256']}]
    return target, proposal, candidates, dependencies


def prepared(case):
    target, proposal, candidates, dependencies = case
    plan = application.prepare(proposal, candidates=candidates, dependencies=dependencies)
    return plan, application.digest(plan)


def test_recruit_diff_is_concrete_and_apply_is_idempotent(application_case):
    path, _, _, _ = application_case
    plan, approved = prepared(application_case)
    assert len(plan['operations']) == 4
    assert plan['operations'][0]['operation'] == 'insert'
    assert plan['operations'][1]['after']['TimeDays'] == '1'
    assert plan['provenance'][0]['BiomarkerQuantity']['column'] == 'load'
    receipt = application.apply(plan, approved, 'test-application')
    after = path.read_bytes()
    assert len(list(csv.DictReader(io.StringIO(after.decode())))) == 4
    again = application.apply(plan, approved, 'test-application')
    assert path.read_bytes() == after and again == receipt
    assert receipt['before_sha256'] == plan['before_sha256']
    assert receipt['outcome'] == 'applied'
    history = Path(receipt['receipt_path']).parent
    assert (history / 'before.csv').exists() and (history / 'after.csv').read_bytes() == after


@pytest.mark.parametrize('change', ['kb', 'source', 'approval', 'plan', 'schema'])
def test_stale_or_tampered_approval_cannot_write(application_case, monkeypatch, change):
    path, _, _, dependencies = application_case
    plan, approved = prepared(application_case)
    if change == 'kb': path.write_bytes(path.read_bytes() + b'\n')
    elif change == 'source': Path(dependencies[0]['path']).write_text('changed')
    elif change == 'approval': approved = 'not-approved'
    elif change == 'schema':
        copied = path.parent / 'schema.json'
        copied.write_text(settings.schema_path().read_text() + '\n')
        monkeypatch.setenv('OPKC_SCHEMA_PATH', str(copied))
    else: plan['operations'][0]['after']['BiomarkerQuantity'] = '999'
    before = path.read_bytes()
    with pytest.raises(ValueError): application.apply(plan, approved, 'stale')
    assert path.read_bytes() == before


@pytest.mark.parametrize('point', ['after_prepare', 'after_csv', 'after_metadata'])
def test_interrupted_application_recovers_without_duplicate_rows(application_case, monkeypatch, point):
    path, _, _, _ = application_case
    plan, approved = prepared(application_case)
    replace, refresh = application._replace, application._refresh
    def interrupted_replace(destination, raw):
        replace(destination, raw)
        if (point == 'after_prepare' and Path(destination).name == 'manifest.json') or (point == 'after_csv' and Path(destination) == path):
            raise RuntimeError('simulated crash')
    def interrupted_refresh(target):
        refresh(target)
        if point == 'after_metadata': raise RuntimeError('simulated crash')
    monkeypatch.setattr(application, '_replace', interrupted_replace)
    monkeypatch.setattr(application, '_refresh', interrupted_refresh)
    with pytest.raises(RuntimeError, match='simulated crash'):
        application.apply(plan, approved, 'interrupted')
    monkeypatch.setattr(application, '_replace', replace)
    monkeypatch.setattr(application, '_refresh', refresh)
    receipt = application.apply(plan, approved, 'interrupted')
    assert receipt['outcome'] == 'applied'
    assert len(list(csv.DictReader(io.StringIO(path.read_text())))) == 4


def test_same_application_id_cannot_mean_a_different_diff(application_case):
    plan, approved = prepared(application_case)
    application.apply(plan, approved, 'same-id')
    plan['proposal']['reasoning_summary'] = 'different'
    with pytest.raises(ValueError, match='identity|different'):
        application.apply(plan, application.digest(plan), 'same-id')


def test_row_scoped_revisions_change_independent_values(application_case):
    path, _, _, _ = application_case
    plan, approved = prepared(application_case)
    application.apply(plan, approved, 'seed')
    proposal = KBChangeProposal(action='revise', confidence=1, reasoning_summary='Two independent edits',
        row_revisions=[RowRevision(target=RowTarget(match={'GlobalIndivID': 'Test2026_a', 'TimeDays': str(day)}),
                           changes=[FieldChange(field='BiomarkerQuantity', old_value=old, new_value=new)])
                       for day,old,new in [(0,'12','13'),(1,'15','17')]])
    diff = application.prepare(proposal)
    assert [op['after']['BiomarkerQuantity'] for op in diff['operations']] == ['13', '17']
    application.apply(diff, application.digest(diff), 'revision')
    rows = list(csv.DictReader(path.open()))
    assert [r['BiomarkerQuantity'] for r in rows] == ['13', '17', '22', '25']


def test_living_kb_rows_carry_workflow_provenance(application_case):
    """A target with the schema's workflow columns gets them filled for inserted rows and marked on
    revisions; proposals can never revise a workflow column."""
    path, proposal, candidates, dependencies = application_case
    schema = json.loads(settings.schema_path().read_text())
    workflow = settings.store.workflow_fields(schema)
    assert workflow and 'RecordOrigin' in workflow
    path.write_text(','.join(list(schema['fields']) + workflow) + '\n')
    record = {'paper': {'doi': 'https://doi.org/10.1/CURRENT', 'title': 'A reuse study'},
              'data_provenance': {'sources': [
                  {'source_doi': '10.1/current', 'cohort': 'Cohort X', 'contribution': 'original', 'evidence': []},
                  {'source_doi': '10.1/Original', 'contribution': 'reused',
                   'evidence': [{'quote': 'Data were obtained from Smith et al.'}]}]}}
    context = {'application_id': 'app-1', 'screening_record_id': 'rec-1', 'source_mapping_id': 'map-1',
               'source_sha256': 'abc', 'lineage': application.lineage(record)}
    plan = application.prepare(proposal, candidates=candidates, dependencies=dependencies, context=context)
    inserted = plan['operations'][0]['after']
    assert {k: inserted[k] for k in ('RecordOrigin', 'ApplicationID', 'ScreeningRecordID', 'SourceMappingID',
                                     'SourceSHA256')} == {'RecordOrigin': 'agent_recruit', 'ApplicationID': 'app-1',
                                     'ScreeningRecordID': 'rec-1', 'SourceMappingID': 'map-1', 'SourceSHA256': 'abc'}
    assert inserted['AddedAt'] and inserted['SourceDOI'] == '10.1/original' and inserted['OriginRelease'] == ''
    study = plan['studies'][0]
    assert (study['related_dois'], study['relation'], study['cohort'], study['confirmed']) == \
        ('10.1/original', 'contains_data_from', 'Cohort X', 'no')
    application.apply(plan, application.digest(plan), 'app-1')
    studies = list(csv.DictReader((path.parent / 'studies.csv').open()))
    assert [(s['study_id'], s['related_dois'], s['confirmed']) for s in studies] == \
        [(inserted['StudyID'], '10.1/original', 'no')]
    assert 'Data were obtained from Smith et al.' in studies[0]['evidence']
    two = application.lineage({**record, 'data_provenance': {'sources': record['data_provenance']['sources'] + [
        {'source_doi': '10.1/second', 'contribution': 'reused', 'evidence': []}]}})
    assert two['source_doi'] == '' and [r['doi'] for r in two['related']] == ['10.1/original', '10.1/second']
    rows = list(csv.DictReader(path.open()))
    assert list(rows[0])[-len(workflow):] == workflow and rows[0]['ApplicationID'] == 'app-1'
    target = RowTarget(match={'GlobalIndivID': 'Test2026_a', 'TimeDays': '0'})
    revise = KBChangeProposal(action='revise', confidence=1, reasoning_summary='Fix a value',
        target_rows=[target], changes=[FieldChange(field='BiomarkerQuantity', old_value='12', new_value='13')])
    diff = application.prepare(revise, context={'application_id': 'app-2'})
    assert diff['operations'][0]['after']['RevisedByApplicationID'] == 'app-2'
    assert diff['operations'][0]['after']['ApplicationID'] == 'app-1'
    tamper = KBChangeProposal(action='revise', confidence=1, reasoning_summary='Rewrite provenance',
        target_rows=[target], changes=[FieldChange(field='RecordOrigin', old_value='agent_recruit', new_value='opkc_import')])
    with pytest.raises(ValueError, match='workflow provenance column'):
        application.prepare(tamper)


def test_ambiguous_revision_and_overlapping_cells_are_blocked(application_case):
    plan, approved = prepared(application_case)
    application.apply(plan, approved, 'seed')
    p = KBChangeProposal(action='revise', confidence=1, reasoning_summary='Ambiguous',
        target_rows=[RowTarget(match={'GlobalIndivID': 'Test2026_a'})],
        changes=[FieldChange(field='BiomarkerQuantity', old_value='12', new_value='13')])
    with pytest.raises(ValueError, match='exactly one'): application.prepare(p)
    p.target_rows = [RowTarget(match={'GlobalIndivID': 'Test2026_a', 'TimeDays': '0'})] * 2
    with pytest.raises(ValueError, match='Overlapping'): application.prepare(p)


def test_pending_journal_blocks_other_writer_until_recovery(application_case, monkeypatch):
    plan, approved = prepared(application_case)
    replace = application._replace
    def crash(path, raw):
        replace(path, raw)
        if Path(path).name == 'manifest.json': raise RuntimeError('crash')
    monkeypatch.setattr(application, '_replace', crash)
    with pytest.raises(RuntimeError): application.apply(plan, approved, 'pending')
    monkeypatch.setattr(application, '_replace', replace)
    with pytest.raises(ValueError, match='Pending application'):
        application.apply(plan, approved, 'another')
    application.apply(plan, approved, 'pending')


def test_only_one_of_two_concurrent_approved_writers_can_apply(application_case):
    from concurrent.futures import ThreadPoolExecutor
    plan, approved = prepared(application_case)
    def write(name):
        try:
            return application.apply(plan, approved, name)['outcome']
        except ValueError:
            return 'stale'
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(write, ['writer-a', 'writer-b']))
    assert sorted(outcomes) == ['applied', 'stale']


def test_recovery_command_uses_the_original_approved_journal(application_case, monkeypatch):
    plan, approved = prepared(application_case)
    replace = application._replace
    def crash(path, raw):
        replace(path, raw)
        if Path(path).name == 'manifest.json': raise RuntimeError('crash')
    monkeypatch.setattr(application, '_replace', crash)
    with pytest.raises(RuntimeError): application.apply(plan, approved, 'resume-me')
    monkeypatch.setattr(application, '_replace', replace)
    receipt = application.recover('resume-me')
    assert receipt['approval_sha256'] == approved and receipt['outcome'] == 'applied'


def test_recruit_into_a_malformed_target_cannot_drop_a_column(application_case):
    path, _, _, _ = application_case
    fields = path.read_text().strip().split(',')
    fields.remove('BiomarkerQuantity')
    path.write_text(','.join(fields) + '\n')
    before = path.read_bytes()
    with pytest.raises(ValueError, match='headers|columns'):
        prepared(application_case)
    assert path.read_bytes() == before
