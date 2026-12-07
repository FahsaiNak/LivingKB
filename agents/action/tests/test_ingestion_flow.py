import hashlib
import json
from pathlib import Path

import pytest

from agent import database, settings
import scripted
from agent.models import KBChangeProposal
from flowkit import make_flow
from test_extraction import extraction_case, PAPER


@pytest.fixture
def ingestion_flow(extraction_case, monkeypatch, tmp_path):
    root, bundle, plan, _ = extraction_case
    template = Path(__file__).parent / 'fixtures/screening_outputs/10_1038_s41564_022_01105_z.json'
    envelope = json.loads(template.read_text())
    record = envelope['record']
    record['paper_id'] = 'p1'
    record['paper'].update(doi='10.1234/test', content_hash='sha256:' + hashlib.sha256(PAPER.encode()).hexdigest())
    (root / 'paper.md').write_bytes(PAPER.encode())   # exact hashed bytes; avoid Windows CRLF rewrite
    bundle['paper']['path'] = 'paper.md'
    bundle.update(version='1', record_id=record['record_id'])
    # Keep the published legacy screening source shape; the bundle supplies the full file.
    record['data_access']['sources'] = [{**record['data_access']['sources'][0], **bundle['artifacts'][0]['source']}]
    envelope.update(doi='10.1234/test', handoff=bundle, status='screened')
    (root / 'record.json').write_text(json.dumps(envelope))
    target = root / 'opkc.csv'
    target.write_text(','.join(json.loads(settings.schema_path().read_text())['fields']) + '\n')
    monkeypatch.setenv('OPKC_KB_PATH', str(target))
    flow = make_flow(monkeypatch, tmp_path, root)
    proposal = KBChangeProposal(action='recruit', extraction_plan=plan, reasoning_summary='Complete selected source', confidence=.9)
    flow.install([proposal])
    flow.target, flow.plan, flow.bundle = target, plan, bundle
    return flow


def run(flow):
    return flow.rm.run_screened(flow.root, 'record.json')


def test_nested_run_can_review_and_apply_exact_diff(ingestion_flow):
    flow=ingestion_flow
    (flow.root/'reports').mkdir()
    paper=flow.root/'p1';paper.mkdir()
    for name in ('paper.md','data.csv'):
        (flow.root/name).replace(paper/name)
    (flow.root/'record.json').replace(paper/'screening.json')
    result=flow.rm.run_screened(flow.root,'10.1234/test')
    assert result.get('__interrupt__') and database.load_kb().empty
    index=json.loads((flow.root/'reports/paper_status_index.json').read_text())
    thread=index['10.1234/test']['kb_thread_id']
    saved=json.loads((flow.root/'reports/action_configuration.json').read_text())['configurations']
    assert len(saved)==1 and saved[0]['threads']==[thread]
    assert saved[0]['configuration']['model']==settings.model_name()
    assert result['workflow_configuration']==saved[0]['configuration']
    flow.rm.resume(thread,'approve')
    assert len(database.load_kb())==4
    index=json.loads((flow.root/'reports/paper_status_index.json').read_text())
    assert index['10.1234/test']['processing_status']=='kb_updated'
    assert index['10.1234/test']['record_path']=='p1/screening.json'


def test_empty_kb_recruit_requires_review_of_exact_diff(ingestion_flow):
    flow = ingestion_flow
    result = run(flow)
    assert result.get('__interrupt__') and database.load_kb().empty
    payload = result['__interrupt__'][0].value
    assert len(payload['application_plan']['operations']) == 4
    assert payload['application_plan']['operations'][3]['after']['BiomarkerQuantity'] == '25'
    assert payload['approval_sha256']
    thread = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']['kb_thread_id']
    flow.rm.resume(thread, 'approve')
    assert len(database.load_kb()) == 4
    entry = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']
    assert entry['processing_status'] == 'kb_updated' and Path(entry['kb_receipt_path']).exists()


def test_rejecting_concrete_rows_preserves_empty_kb(ingestion_flow):
    flow = ingestion_flow
    run(flow)
    thread = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']['kb_thread_id']
    flow.rm.resume(thread, 'reject')
    assert database.load_kb().empty


def test_source_changed_after_review_cannot_be_inserted(ingestion_flow):
    flow = ingestion_flow
    run(flow)
    thread = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']['kb_thread_id']
    (flow.root / 'data.csv').write_text('changed')
    flow.rm.resume(thread, 'approve')
    assert database.load_kb().empty
    entry = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']
    assert entry['processing_status'] != 'kb_updated'


def test_invalid_extraction_is_not_sent_for_approval(ingestion_flow):
    flow = ingestion_flow
    flow.plan['fields']['Pathogen']['value'] = 'Invented'
    flow.install([KBChangeProposal(action='recruit', extraction_plan=flow.plan, reasoning_summary='Wrong', confidence=.9)])
    result = run(flow)
    assert result['status'] == 'failed' and not result.get('__interrupt__')
    assert database.load_kb().empty


def test_extraction_backed_revisions_use_observed_values_for_each_row(ingestion_flow):
    import pandas as pd
    flow = ingestion_flow
    from agent.extraction import extract
    from agent.ingestion_models import ExtractionPlan
    envelope = json.loads((flow.root / 'record.json').read_text())
    rows = extract(ExtractionPlan.model_validate(flow.plan), flow.bundle, flow.root, PAPER, envelope['record'], [])['rows']
    frame = pd.DataFrame(rows)
    frame['BiomarkerQuantity'] = ['1', '2', '3', '4']
    frame.to_csv(flow.target, index=False)
    flow.install([KBChangeProposal(action='revise', extraction_plan=flow.plan,
                                  reasoning_summary='Replace old values with observed cells', confidence=.9)])
    result = run(flow)
    assert result.get('__interrupt__')
    operations = result['__interrupt__'][0].value['application_plan']['operations']
    assert [op['before']['BiomarkerQuantity'] for op in operations] == ['1', '2', '3', '4']
    assert [op['after']['BiomarkerQuantity'] for op in operations] == ['12', '15', '22', '25']
    thread = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']['kb_thread_id']
    flow.rm.resume(thread, 'approve')
    assert database.load_kb()['BiomarkerQuantity'].tolist() == ['12', '15', '22', '25']


def test_generic_quote_cannot_authorize_automatic_revision(ingestion_flow):
    import pandas as pd
    from agent.extraction import extract
    from agent.ingestion_models import ExtractionPlan
    flow = ingestion_flow
    record = json.loads((flow.root / 'record.json').read_text())['record']
    rows = extract(ExtractionPlan.model_validate(flow.plan), flow.bundle, flow.root, PAPER, record, [])['rows']
    pd.DataFrame(rows).to_csv(flow.target, index=False)
    before = flow.target.read_bytes()
    proposal = scripted.revise_proposal(record, match={'GlobalIndivID': 'Test2026_a', 'TimeDays': '0'},
        field='BiomarkerQuantity', old='12', new='999', quote=PAPER)
    flow.install([proposal])
    run(flow)
    thread = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']['kb_thread_id']
    flow.rm.resume(thread, 'approve')
    assert flow.target.read_bytes() == before


def test_successful_application_keeps_its_receipt_when_status_write_fails(ingestion_flow, monkeypatch, capsys):
    flow = ingestion_flow
    run(flow)
    thread = json.loads((flow.root / 'paper_status_index.json').read_text())['10.1234/test']['kb_thread_id']
    original = flow.rm.intake.mark_status
    def interrupted_status(folder, key, record_id, status, **extra):
        if status == 'kb_updated': raise RuntimeError('status storage unavailable')
        return original(folder, key, record_id, status, **extra)
    monkeypatch.setattr(flow.rm.intake, 'mark_status', interrupted_status)
    flow.rm.resume(thread, 'approve')
    assert len(database.load_kb()) == 4
    assert list(flow.root.glob('.opkc.csv.applications/*/receipt.json'))
    assert 'recover-application' in capsys.readouterr().out


def test_failed_attempt_is_retried_only_when_asked():
    from agent.intake import _entry_problem
    entry = {'processing_status': 'kb_agent_failed', 'screening_label': 'DE', 'review_status': 'auto_accepted'}
    assert _entry_problem(entry) == 'processing_status=kb_agent_failed'
    assert _entry_problem({**entry, 'processing_status': 'kb_review_pending'}, retry_failed=True)
    assert _entry_problem(entry, retry_failed=True) in (None, _entry_problem({**entry, 'processing_status': 'screened'}))


def test_streams_are_gated_by_their_own_status():
    from agent.intake import _entry_problem
    base = {'screening_label': 'DE', 'review_status': 'auto_accepted'}
    entry = {**base, 'processing_status': 'kb_review_pending',
             'streams': {'s1': {'processing_status': 'kb_review_pending'}, 's2': {'processing_status': 'kb_agent_failed'}}}
    assert _entry_problem(entry) == 'processing_status=kb_review_pending'          # paper-level run: locked
    assert _entry_problem(entry, stream='s1').startswith('stream s1')                # this stream awaits review
    assert _entry_problem(entry, stream='s3') is None                                # a new stream may run
    assert _entry_problem(entry, stream='s2').startswith('stream s2')                # failed: only with retry
    assert _entry_problem(entry, retry_failed=True, stream='s2') is None


def test_mark_status_records_each_stream(screening_dir):
    from agent import intake
    index = intake.load_index(screening_dir)
    key, entry = next(iter(index.items()))
    intake.mark_status(screening_dir, key, entry['record_id'], 'kb_review_pending', stream='s1', thread_id='t1')
    intake.mark_status(screening_dir, key, entry['record_id'], 'kb_agent_failed', stream='s2', thread_id='t2')
    streams = intake.load_index(screening_dir)[key]['streams']
    assert streams['s1']['processing_status'] == 'kb_review_pending' and streams['s2']['kb_thread_id'] == 't2'


def test_first_stream_on_an_old_entry_keeps_the_pending_proposal(screening_dir, tmp_path):
    import json
    from agent import intake
    index = intake.load_index(screening_dir)
    key, entry = next(iter(index.items()))
    old = tmp_path / 'scr-x-a-app1-review_pending.json'
    old.write_text(json.dumps({'proposal': {'extraction_plan': {'source_mapping_id': 'saliva'}}}))
    intake.mark_status(screening_dir, key, entry['record_id'], 'kb_review_pending', thread_id='t-saliva',
                       proposal_path=str(old))
    intake.mark_status(screening_dir, key, entry['record_id'], 'kb_agent_failed', stream='nasal', thread_id='t-nasal')
    streams = intake.load_index(screening_dir)[key]['streams']
    assert streams['saliva']['kb_thread_id'] == 't-saliva' and streams['saliva']['processing_status'] == 'kb_review_pending'
    assert streams['nasal']['processing_status'] == 'kb_agent_failed'


def test_prior_failure_reaches_the_proposal_prompt(ingestion_flow):
    """An informed retry: a `prior_failure` recorded on the overlay is rendered into the proposer's
    prompt so the retry addresses the pass-1 reasons instead of retrying blind."""
    flow = ingestion_flow
    # Seed the overlay as a retried, previously-failed paper carrying its pass-1 reasons.
    overlay = flow.root / 'paper_status_index.json'
    key = '10.1234/test'
    index = {key: {'doi': key, 'paper_id': 'p1', 'record_id': flow.bundle['record_id'],
                   'record_path': 'record.json', 'processing_status': 'screened',
                   'screening_label': 'DE', 'review_status': 'auto_accepted',
                   'prior_failure': ['Duplicate or conflicting measurement identity; 36 conflicting keys',
                                     "Units does not explicitly state copies/mL -- interpretation note"]}}
    overlay.write_text(json.dumps(index))
    flow.rm.run_screened(flow.root, key, retry_failed=True)
    prompts = '\n'.join(flow.mg.table_llm.prompts)
    assert 'ONE ISSUE TO FIX FROM A PREVIOUS ATTEMPT' in prompts
    # The deterministic blocker is shown; the verifier interpretation opinion is filtered out.
    assert 'Duplicate or conflicting measurement identity' in prompts
    assert 'interpretation note' not in prompts
