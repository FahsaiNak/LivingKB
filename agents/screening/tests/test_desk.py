"""The real desk path prepares papers first and never uses demo gold answers."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from desk import load_desk
from desk_graph import run_desk
from core.paper import load_paper


def test_csv_desk_accepts_spreadsheet_headers_quotes_and_blank_rows(tmp_path):
    path=tmp_path/'papers.csv'
    path.write_text(' DOI , Title ,URL,gold_label\n'
                    ' https://doi.org/10.1000/ONE ,"A paper, with a comma",,NA\n'
                    ',,,\n'
                    '\n'
                    '10.1000/two,Another paper,https://example.org/article,DE\n',encoding='utf-8-sig')
    assert load_desk(path)==[
        {'doi':'10.1000/one','title':'A paper, with a comma','paper_id':'10_1000_one'},
        {'doi':'10.1000/two','title':'Another paper','url':'https://example.org/article','paper_id':'10_1000_two'}]


def test_csv_desk_needs_only_doi_column(tmp_path):
    path=tmp_path/'papers.CSV'
    path.write_text('doi\n10.1000/one\n10.1000/two\n')
    assert load_desk(path)==[
        {'doi':'10.1000/one','title':'','paper_id':'10_1000_one'},
        {'doi':'10.1000/two','title':'','paper_id':'10_1000_two'}]


@pytest.mark.parametrize('contents,error',[
    ('title\nA paper\n',"requires a 'doi' column"),
    ('',"requires a 'doi' column"),
    ('doi,DOI\n10.1000/one,10.1000/two\n','duplicate CSV column'),
    ('doi\n10.1000/one,extra\n','more cells than columns'),
    ('doi,title\n10.1000/one,"unfinished\n','invalid desk CSV'),
    ('doi\nnot-a-doi\n','invalid desk DOI'),
    ('doi\n10.1000/one\nhttps://doi.org/10.1000/ONE\n','duplicate desk DOI'),
    ('doi,title\n,A paper without DOI\n','requires a DOI'),
    ('doi\n10.1000/a-b\n10.1000/a_b\n','duplicate desk paper_id'),
])
def test_csv_desk_rejects_invalid_lists(tmp_path,contents,error):
    path=tmp_path/'papers.csv';path.write_text(contents)
    with pytest.raises(ValueError,match=error):
        load_desk(path)


def test_csv_desk_header_only_is_an_empty_list(tmp_path):
    path=tmp_path/'papers.csv';path.write_text('doi,title,url\n')
    assert load_desk(path)==[]


def test_csv_desk_runs_through_preparation_and_named_outputs(tmp_path):
    path=tmp_path/'papers.csv';path.write_text('doi\n10.1000/one\n10.1000/two\n')
    inbox=tmp_path/'inbox';calls=[]
    def prepare(doi):
        calls.append(doi)
        return publish(inbox,f'p{len(calls)}',doi=doi)
    output=tmp_path/'run'
    rows=run_desk(path,inbox,output,prepare,None)
    assert calls==['10.1000/one','10.1000/two']
    assert [r['status'] for r in rows]==['prepared','prepared']
    assert (output/'10_1000_one/screening.json').exists() and (output/'10_1000_two/screening.json').exists()
    assert len(json.loads((output/'reports/summary.json').read_text()))==2


def test_run_keeps_assessment_and_evidence_per_paper_and_raw_data_in_inbox(tmp_path):
    desk=tmp_path/'papers.json';desk.write_text(json.dumps({'papers':[{'doi':'10.1000/one'}]}))
    inbox=tmp_path/'inbox';output=tmp_path/'run'
    raw=b'id,day,load\na,0,10\na,1,1\n';digest=hashlib.sha256(raw).hexdigest()
    def prepare(doi):
        result=publish(inbox,doi=doi)
        data=inbox/'p1/data/raw.csv';data.parent.mkdir();data.write_bytes(raw)
        return result
    def screen(pid):
        text=(inbox/'p1/paper.md').read_bytes()
        return {'paper_id':pid,'record_id':'test-record','paper':{'content_hash':'sha256:'+hashlib.sha256(text).hexdigest()},
                'label':{'status':'DE'},'review':{'required':False},
                'data_access':{'sources':[{'status':'verified','location':{'file':'p1/data/raw.csv','sha256':digest}}]}}
    report={'status':'acquired','artifacts':[{'file':'p1/data/raw.csv','sha256':digest}]}
    rows=run_desk(desk,inbox,output,prepare,screen,acquire_fn=lambda pid:report)
    paper=output/'10_1000_one'
    assert json.loads((paper/'acquisition.json').read_text())==report
    assert json.loads((paper/'screening.json').read_text())==rows[0]
    bundle=rows[0]['handoff']
    assert (paper/bundle['artifacts'][0]['path']).read_bytes()==raw
    assert (paper/bundle['paper']['path']).read_bytes()==(inbox/'p1/paper.md').read_bytes()
    assert not (output/'data').exists() and not (output/'evidence').exists()


def test_run_retains_cached_acquisition_on_screening_backend_failure(tmp_path):
    from core.llm import LLMBackendError
    desk=tmp_path/'papers.json';desk.write_text(json.dumps({'papers':[{'doi':'10.1000/one'}]}))
    def screen(pid):raise LLMBackendError('backend stopped after data acquisition')
    report={'status':'acquired','artifacts':[]}
    output=tmp_path/'run'
    rows=run_desk(desk,tmp_path/'inbox',output,
        lambda doi:publish(tmp_path/'inbox',doi=doi),screen,acquisition_report_fn=lambda pid:report)
    assert rows[0]['status']=='screening_failed'
    assert json.loads((output/'10_1000_one/acquisition.json').read_text())==report


def publish(inbox, pid='p1', doi=None):
    fixtures=Path(__file__).resolve().parent/'fixtures'
    row=json.loads((fixtures/'papers.json').read_text())[pid]
    text=(fixtures/row['file']).read_text()
    target=inbox/pid;target.mkdir(parents=True,exist_ok=True)
    (target/'paper.md').write_text(text)
    meta={k:v for k,v in row.items() if k not in ('file','tests')}
    if doi:meta['doi']=doi
    meta.update(paper_id=pid,paper_md='paper.md',content_hash='sha256:'+hashlib.sha256(text.encode()).hexdigest())
    (target/f'{pid}.meta.json').write_text(json.dumps(meta))
    index=inbox/'papers.json';rows=json.loads(index.read_text()) if index.exists() else {}
    rows[pid]={**meta,'file':f'{pid}/paper.md','meta':f'{pid}/{pid}.meta.json'}
    index.write_text(json.dumps(rows))
    return {'delivered':True,'paper_id':pid}


def test_desk_only_exposes_identifiers_and_titles(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps({'papers':[{'doi':'https://doi.org/10.1000/ONE',
      'title':'A paper','gold_label':'NA','human_label':'MO','availability':'Expected source URLs'}]}))
    assert load_desk(desk)==[{'doi':'10.1000/one','title':'A paper','paper_id':'10_1000_one'}]


def test_required_preparation_precedes_model_and_failure_does_not_reject(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps({'papers':[{'doi':'10.1000/one'}, {'doi':'10.1000/two'}]}))
    inbox=tmp_path/'inbox';events=[]
    def prepare(doi):
        events.append(('prepare',doi))
        return publish(inbox,doi=doi) if doi.endswith('one') else {'delivered':False,'reason':'no full text'}
    def screen(pid):
        events.append(('screen',pid))
        assert 'gold_label' not in load_paper(pid,fixtures=inbox,verify=True)['meta']
        return {'paper_id':pid,'label':{'status':'DE','derived':'DE'},'review':{'required':False,'curator':None}}
    rows=run_desk(desk,inbox,tmp_path/'out',prepare,screen)
    assert events==[('prepare','10.1000/one'),('screen','p1'),('prepare','10.1000/two')]
    assert rows[1]['status']=='preparation_failed' and rows[1]['record'] is None
    assert (tmp_path/'out/reports/summary.json').exists()


def test_preparation_cannot_claim_ready_without_valid_files(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps({'papers':[{'doi':'10.1000/one'}]}))
    def forbidden(pid):raise AssertionError('must not call screening')
    rows=run_desk(desk,tmp_path/'inbox',tmp_path/'out',lambda d:{'delivered':True,'paper_id':'missing'},forbidden)
    assert rows[0]['status']=='preparation_failed'


def test_external_paper_rejects_hash_mismatch_and_path_escape(tmp_path):
    publish(tmp_path)
    (tmp_path/'p1/paper.md').write_text('tampered')
    with pytest.raises(ValueError,match='hash'):load_paper('p1',fixtures=tmp_path,verify=True)
    index=json.loads((tmp_path/'papers.json').read_text());index['p1']['file']='../outside.md'
    (tmp_path/'papers.json').write_text(json.dumps(index))
    with pytest.raises(ValueError,match='outside'):load_paper('p1',fixtures=tmp_path,verify=True)


def test_real_graph_uses_external_inbox_and_leaves_review_pending(tmp_path):
    from config import Config
    from core.llm import MockLLM
    from screener_graph import screen_paper
    from core.tools import ToolBox
    publish(tmp_path,'p4')
    ctx=SimpleNamespace(kb_enabled=True,cfg=Config(),llm=MockLLM(Config()),papers_dir=tmp_path)
    record=screen_paper('p4',ctx)
    assert record['review']['required'] and record['review']['curator'] is None
    assert record['label']['derived']=='DAI'




def test_external_papers_with_same_id_do_not_share_fixture_cache(tmp_path):
    from core import steps
    a,b=tmp_path/'a',tmp_path/'b'
    publish(a);publish(b)
    row=json.loads((b/'papers.json').read_text());row['p1']['title']='Different source'
    (b/'papers.json').write_text(json.dumps(row))
    assert steps._paper('p1',SimpleNamespace(papers_dir=a))['meta']['title']!=steps._paper('p1',SimpleNamespace(papers_dir=b))['meta']['title']


def test_malformed_prepared_metadata_is_a_preparation_failure(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps({'papers':[{'doi':'10.1000/one'}]}))
    inbox=tmp_path/'inbox'
    def prepare(doi):
        result=publish(inbox,doi=doi)
        path=inbox/'papers.json';rows=json.loads(path.read_text());rows['p1']['title']=None;path.write_text(json.dumps(rows))
        return result
    rows=run_desk(desk,inbox,tmp_path/'out',prepare,lambda pid:pytest.fail('screening must not run'))
    assert rows[0]['status']=='preparation_failed'




def test_data_acquisition_is_a_required_step_for_eligible_predictions(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps({'papers':[{'doi':'10.1000/one'}]}))
    inbox=tmp_path/'inbox';events=[]
    def prepare(doi):
        events.append('prepare');return publish(inbox,doi=doi)
    def screen(pid):
        events.append('screen');return {'label':{'status':'DE','derived':'DE'},'review':{'required':False,'curator':None}}
    def acquire(pid):
        events.append('acquire');return {'status':'partial','artifacts':[],'source_errors':[{'error':'HTTP 403'}]}
    rows=run_desk(desk,inbox,tmp_path/'out',prepare,screen,acquire_fn=acquire)
    assert events==['prepare','screen','acquire']
    assert rows[0]['record']['label']['status']=='DE'
    assert rows[0]['data_acquisition']['status']=='partial'


def test_desk_accepts_url_only_and_passes_url_to_preparation(tmp_path):
    url = 'https://www.nature.com/articles/example'
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'url':url}]))
    from agents.common.desk_layout import url_slug
    assert load_desk(desk) == [{'doi':None, 'title':'', 'url':url, 'paper_id':url_slug(url)}]
    inbox = tmp_path/'inbox'
    def prepare(doi, url=None):
        assert doi is None and url == 'https://www.nature.com/articles/example'
        return {**publish(inbox, doi='10.1000/one'), 'doi':'10.1000/one'}
    rows = run_desk(desk, inbox, tmp_path/'out', prepare, None)
    assert rows[0]['status'] == 'prepared'
    assert rows[0]['doi'] == '10.1000/one'


def test_verified_paper_preserves_publisher_url(tmp_path):
    publish(tmp_path)
    index = tmp_path/'papers.json'; rows = json.loads(index.read_text())
    rows['p1']['publisher_url'] = 'https://www.nature.com/articles/example'
    index.write_text(json.dumps(rows))
    assert load_paper('p1', fixtures=tmp_path, verify=True)['meta']['publisher_url'].startswith('https://')
@pytest.mark.parametrize('verified,accepted', [(True,True),(False,False)])
def test_desk_accepts_only_a_recorded_verified_version_change(tmp_path,verified,accepted):
    old,new='10.1101/2022.02.10.479935','10.1000/published'
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':old}]))
    inbox=tmp_path/'inbox'
    proof={'requested_doi':old,'resolved_doi':new,'steps':[
        {'requested_doi':old,'resolved_doi':new,'verified':verified,'provider':'biorxiv',
         'relation':'published_version','evidence_url':'https://api.biorxiv.org/details/biorxiv/'+old}]}
    def prepare(doi):
        result=publish(inbox,doi=new)
        rows=json.loads((inbox/'papers.json').read_text())
        rows['p1'].update(requested_doi=old,retrieval={'version_resolution':proof})
        (inbox/'papers.json').write_text(json.dumps(rows))
        meta={k:v for k,v in rows['p1'].items() if k not in ('file','meta')}
        (inbox/'p1/p1.meta.json').write_text(json.dumps(meta))
        return {**result,'doi':new,'requested_doi':old,'version_resolution':proof}
    rows=run_desk(desk,inbox,tmp_path/'out',prepare,None)
    assert rows[0]['status']==('prepared' if accepted else 'preparation_failed')
    assert rows[0]['doi']==old
    if accepted:
        assert rows[0]['preparation']['doi']==new


def test_desk_still_rejects_an_unrelated_prepared_doi_without_version_proof(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/requested'}]))
    inbox=tmp_path/'inbox'
    rows=run_desk(desk,inbox,tmp_path/'out',lambda doi:publish(inbox,doi='10.1000/unrelated'),None)
    assert rows[0]['status']=='preparation_failed'
    assert 'DOI does not match' in rows[0]['error']


def test_awaiting_fulltext_is_pending_without_scientific_label(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/one'}]))
    rows=run_desk(desk,tmp_path/'inbox',tmp_path/'out',
        lambda doi:{'doi':doi,'delivered':False,'status':'awaiting_full_text',
                    'human_request_file':'request.json','reason':'PDF needed'},
        lambda pid:pytest.fail('screening must wait'))
    assert rows[0]['status']=='awaiting_full_text' and rows[0]['record'] is None


def test_resume_retries_pending_paper_and_preserves_completed_screening(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/one'},{'doi':'10.1000/two'}]))
    inbox=tmp_path/'inbox';out=tmp_path/'out'
    def first(doi):
        if doi.endswith('one'):return publish(inbox,pid='p1',doi=doi)
        return {'doi':doi,'delivered':False,'status':'awaiting_full_text','reason':'PDF needed'}
    def screen(pid):return {'label':{'status':'NA','derived':'NA'},'review':{'required':False,'curator':None}}
    initial=run_desk(desk,inbox,out,first,screen)
    saved=(out/'10_1000_one/screening.json').read_bytes();events=[]
    def ready(doi):
        events.append(doi)
        assert doi=='10.1000/two'
        return publish(inbox,pid='p2',doi=doi)
    rows=run_desk(desk,inbox,out,ready,screen,resume=True)
    assert events==['10.1000/two'] and rows[0]==initial[0]
    assert rows[1]['status']=='screened' and (out/'10_1000_one/screening.json').read_bytes()==saved


def test_resume_cannot_silently_start_a_new_run(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/one'}]))
    with pytest.raises(ValueError,match='existing'):
        run_desk(desk,tmp_path/'inbox',tmp_path/'out',lambda doi:pytest.fail('must not prepare'),None,resume=True)


def test_resume_preserves_url_only_entries(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'url':'https://www.nature.com/example'}]))
    inbox=tmp_path/'inbox';out=tmp_path/'out'
    rows=run_desk(desk,inbox,out,lambda doi,**kw:publish(inbox,doi='10.1000/one'),None)
    again=run_desk(desk,inbox,out,lambda *a,**kw:pytest.fail('completed preparation must remain'),None,resume=True)
    assert rows==again


def test_desk_writes_checkable_contact_tasks_without_resetting_checks(tmp_path):
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': '10.1000/one'}]))
    inbox = tmp_path/'inbox'; out = tmp_path/'out'
    def prepare(doi):
        return publish(inbox, doi=doi)
    def screen(pid):
        return {'label': {'status': 'DE-NEA', 'derived': 'DE-NEA'},
                'review': {'required': False, 'curator': None},
                'human_tasks': [{'type': 'request_data', 'question': 'Contact the authors.'}]}
    run_desk(desk, inbox, out, prepare, screen)
    tasks = out/'reports/human_tasks.md'
    text = tasks.read_text()
    assert '## 10_1000_one · ' in text and '10.1000/one' in text
    assert '- [ ] Send the data request' in text
    tasks.write_text(text.replace('- [ ] Send the data request', '- [x] Send the data request'))
    run_desk(desk, inbox, out, prepare, screen, resume=True)
    text = tasks.read_text()
    assert '- [x] Send the data request' in text and '- [ ] Find the corresponding author' in text


def test_backend_failure_preserves_partial_and_stops_remaining_desk(tmp_path):
    from core.llm import LLMBackendError

    desk=tmp_path/'desk.json'
    desk.write_text(json.dumps([{'doi':'10.1000/one'},{'doi':'10.1000/two'},{'doi':'10.1000/three'}]))
    inbox=tmp_path/'inbox';prepared=[]
    def prepare(doi):
        prepared.append(doi)
        return publish(inbox,pid='p1' if doi.endswith('one') else 'p2',doi=doi)
    def screen(pid):
        if pid=='p2':raise LLMBackendError('empty backend response after recovery')
        return {'label':{'status':'NA','derived':'NA'},'review':{'required':False,'curator':None}}
    rows=run_desk(desk,inbox,tmp_path/'out',prepare,screen)
    assert prepared==['10.1000/one','10.1000/two']
    assert len(rows)==2 and rows[0]['status']=='screened'
    assert rows[1]['status']=='screening_failed' and 'LLMBackendError' in rows[1]['error']
    assert json.loads((tmp_path/'out/reports/summary.json').read_text())==rows


def test_explicit_pending_decision_is_not_finalized_by_a_legacy_curator_note(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/one'}]))
    def prepare(doi):return publish(tmp_path/'inbox',doi=doi)
    def screen(pid):return {'label':{'status':'DME','derived':'DME'},'review_status':'pending',
        'review':{'required':True,'curator':{'label':'DME','note':'Still unresolved'}}}
    rows=run_desk(desk,tmp_path/'inbox',tmp_path/'run',prepare,screen)
    assert rows[0]['status']=='pending_review'


def test_technical_recovery_has_own_desk_status_and_queue(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/one'}]))
    def prepare(doi):return publish(tmp_path/'inbox',doi=doi)
    def screen(pid):return {'label':{'status':'DME','derived':'DME'},'review_status':'pending',
        'verification_resolution':{'route':'recovery_needed','tasks':[
            {'type':'recover_field_evidence','fields':['Units'],'status':'queued','question':'Inspect units footnotes.'}]},
        'human_tasks':[], 'review':{'required':True,'curator':None}}
    output=tmp_path/'run'
    rows=run_desk(desk,tmp_path/'inbox',output,prepare,screen)
    assert rows[0]['status']=='pending_recovery'
    assert 'recover_field_evidence' in (output/'reports/recovery_tasks.md').read_text()
    assert '10.1000/one' not in (output/'reports/human_tasks.md').read_text()
    resumed=run_desk(desk,tmp_path/'inbox',output,lambda doi:pytest.fail('Do not silently rerun queued recovery.'),
                     lambda pid:pytest.fail('Do not silently rerun queued recovery.'),resume=True)
    assert resumed==rows


def test_reused_preparation_screens_without_preparing_again(tmp_path):
    desk=tmp_path/'desk.json';desk.write_text(json.dumps([{'doi':'10.1000/one'},{'doi':'10.1000/two'}]))
    inbox=tmp_path/'inbox'
    def prepare(doi):
        if doi.endswith('two'):
            return {'doi':doi,'delivered':False,'status':'awaiting_full_text','reason':'no full text'}
        return publish(inbox,doi=doi)
    first=run_desk(desk,inbox,tmp_path/'old',prepare,None)
    assert [r['status'] for r in first]==['prepared','awaiting_full_text']
    screened=[]
    def screen(pid):
        screened.append(pid);return {'label':{'status':'NA','derived':'NA'},'review':{'required':False,'curator':None}}
    rows=run_desk(desk,inbox,tmp_path/'new',lambda *a,**k:pytest.fail('must not prepare again'),screen,
                  reuse_preparation=tmp_path/'old')
    assert [r['status'] for r in rows]==['screened','awaiting_full_text'] and len(screened)==1
    assert rows[0]['preparation']['reused_from']==str(tmp_path/'old')


def test_desk_emits_portable_hashed_paper_without_repeating_preparation(tmp_path):
    from agents.common.handoff import read_verified
    desk = tmp_path / 'desk.json'
    desk.write_text(json.dumps({'papers': [{'doi': '10.1000/one'}]}))
    inbox, output = tmp_path / 'inbox', tmp_path / 'run'
    calls = []
    def prepare(doi):
        calls.append('prepare')
        return publish(inbox, doi=doi)
    def screen(pid):
        paper = load_paper(pid, fixtures=inbox, verify=True)
        return {'record_id': 'screened-p1', 'paper_id': pid, 'paper': paper['meta'],
                'label': {'status':'DE'}, 'review': {'required':False,'curator':None}}
    row = run_desk(desk, inbox, output, prepare, screen)[0]
    assert calls == ['prepare']
    assert row['handoff']['record_id'] == 'screened-p1'
    assert read_verified(output/'10_1000_one', row['handoff']['paper']).decode() == load_paper('p1', fixtures=inbox)['text']


def test_queue_folder_is_one_paper_per_file(tmp_path):
    q = tmp_path/'queue'; q.mkdir()
    (q/'10_1000_b.json').write_text(json.dumps({'doi': 'https://doi.org/10.1000/B', 'title': 'B'}))
    (q/'10_1000_a.json').write_text(json.dumps({'doi': '10.1000/a'}))
    (q/'.DS_Store').write_text('x'); (q/'README.md').write_text('notes')
    assert load_desk(q) == [{'doi': '10.1000/a', 'title': '', 'paper_id': '10_1000_a'},
                            {'doi': '10.1000/b', 'title': 'B', 'paper_id': '10_1000_b'}]


def test_queue_folder_rejects_duplicate_doi(tmp_path):
    q = tmp_path/'queue'; q.mkdir()
    (q/'a.json').write_text(json.dumps({'doi': '10.1000/a'})); (q/'b.json').write_text(json.dumps({'doi': '10.1000/A'}))
    with pytest.raises(ValueError, match='duplicate'):
        load_desk(q)


def test_empty_queue_folder_is_an_empty_desk(tmp_path):
    (tmp_path/'queue').mkdir()
    assert load_desk(tmp_path/'queue') == []


@pytest.mark.parametrize('content, problem', [('{"doi": ', 'not valid JSON'), ('[{"doi": "10.1000/a"}]', 'one JSON object')])
def test_bad_queue_file_is_named(tmp_path, content, problem):
    q = tmp_path/'queue'; q.mkdir()
    (q/'10_1000_ok.json').write_text(json.dumps({'doi': '10.1000/ok'})); (q/'10_1000_bad.json').write_text(content)
    with pytest.raises(ValueError, match=rf'10_1000_bad\.json.*{problem}'):
        load_desk(q)


def test_duplicate_queue_doi_names_both_files(tmp_path):
    q = tmp_path/'queue'; q.mkdir()
    (q/'a.json').write_text(json.dumps({'doi': '10.1000/a'})); (q/'b.json').write_text(json.dumps({'doi': '10.1000/A'}))
    with pytest.raises(ValueError, match=r'a\.json.*b\.json'):
        load_desk(q)


def test_entry_written_by_paper_id(tmp_path):
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': '10.1000/a'}]))
    inbox, out = tmp_path/'inbox', tmp_path/'out'
    run_desk(desk, inbox, out, lambda doi: publish(inbox, doi=doi), None)
    assert (out/'10_1000_a/screening.json').exists() and not (out/'000.json').exists()
    assert json.loads((out/'reports/summary.json').read_text())[0]['paper_id'] == '10_1000_a'
    assert json.loads((out/'10_1000_a/screening.json').read_text())['paper_id'] == '10_1000_a'
    assert not (out/'summary.json').exists()


def test_resume_after_inserting_queue_file(tmp_path):
    q = tmp_path/'queue'; q.mkdir()
    (q/'10_1000_b.json').write_text(json.dumps({'doi': '10.1000/b'}))
    inbox, out = tmp_path/'inbox', tmp_path/'out'
    screened = []
    def screen(pid):
        screened.append(pid)
        return {'label': {'status': 'NA', 'derived': 'NA'}, 'review': {'required': False, 'curator': None}}
    run_desk(q, inbox, out, lambda doi: publish(inbox, pid='p2', doi=doi), screen)
    assert screened == ['p2']
    (q/'10_1000_a.json').write_text(json.dumps({'doi': '10.1000/a'}))   # sorts before b
    prepared = []
    def prepare(doi):
        prepared.append(doi)
        return publish(inbox, pid='p1', doi=doi)
    rows = run_desk(q, inbox, out, prepare, screen, resume=True)
    assert prepared == ['10.1000/a'] and screened == ['p2', 'p1']
    assert [r['paper_id'] for r in rows] == ['10_1000_a', '10_1000_b']
    summary = json.loads((out/'reports/summary.json').read_text())
    assert [r['paper_id'] for r in summary] == ['10_1000_a', '10_1000_b']


def test_preprint_and_published_entries_distinct(tmp_path):
    from agents.common.desk_layout import entry_files, paper_id_for
    pre, pub = '10.1101/2020.03.09.20032896', '10.1000/published'
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': pre}, {'doi': pub}]))
    inbox, out = tmp_path/'inbox', tmp_path/'out'
    rows = run_desk(desk, inbox, out, lambda doi: publish(inbox, pid='p1', doi=doi), None)
    assert {r['preparation']['paper_id'] for r in rows} == {'p1'}
    assert {p.parent.name for p in entry_files(out)} == {paper_id_for(pre),paper_id_for(pub)}


def test_task_ticks_preserved_by_paper_id(tmp_path):
    from core.task_report import SECTION_RE, read_checked
    assert SECTION_RE.match('## 10_1000_one · Title').group(1) == '10_1000_one'
    path = tmp_path/'t.md'
    path.write_text('## 10_1000_one · T\n- [x] Do it\n## 10_1000_two · U\n- [ ] Other\n')
    assert read_checked(path) == {('10_1000_one', 'Do it')}


def test_old_positional_summary_still_resumes(tmp_path):
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': '10.1000/one'}]))
    inbox, out = tmp_path/'inbox', tmp_path/'out'
    prep = publish(inbox, doi='10.1000/one')
    old = {'doi': '10.1000/one', 'status': 'screened', 'preparation': {**prep, 'doi': '10.1000/one'},
           'record': {'label': {'status': 'NA'}}, 'data_acquisition': None, 'error': None}
    (out/'reports').mkdir(parents=True)
    (out/'reports/summary.json').write_text(json.dumps([old]))
    rows = run_desk(desk, inbox, out, lambda *a, **k: pytest.fail('must not prepare'), lambda pid: pytest.fail('must not screen'), resume=True)
    assert rows[0]['status'] == 'screened' and rows[0]['paper_id'] == '10_1000_one'


def test_reuse_preparation_reads_old_layout_summary(tmp_path):
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': '10.1000/one'}]))
    inbox = tmp_path/'inbox'
    first = run_desk(desk, inbox, tmp_path/'new0', lambda doi: publish(inbox, doi=doi), None)
    (tmp_path/'old').mkdir()
    (tmp_path/'old/summary.json').write_text(json.dumps(first))
    rows = run_desk(desk, inbox, tmp_path/'new', lambda *a, **k: pytest.fail('no prepare'), None,
                    reuse_preparation=tmp_path/'old')
    assert rows[0]['status'] == 'prepared'


def test_resume_refuses_old_layout_run(tmp_path):
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': '10.1000/one'}]))
    out = tmp_path/'out'; out.mkdir(); (out/'summary.json').write_text('[]')
    with pytest.raises(ValueError, match='reports/summary.json'):
        run_desk(desk, tmp_path/'inbox', out, lambda *a, **k: pytest.fail('no'), None, resume=True)


def test_resume_persist_keeps_ticks_of_papers_not_yet_reached(tmp_path):
    desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': '10.1000/one'}, {'doi': '10.1000/two'}]))
    inbox = tmp_path/'inbox'; out = tmp_path/'out'
    def screen(pid):
        return {'label': {'status': 'DE-NEA', 'derived': 'DE-NEA'}, 'review': {'required': False, 'curator': None},
                'human_tasks': [{'type': 'request_data', 'question': 'Contact the authors.'}]}
    def first(doi):  # paper one is still awaiting its PDF, so resume re-processes it before reaching paper two
        if doi.endswith('one'):
            return {'doi': doi, 'delivered': False, 'status': 'awaiting_full_text', 'reason': 'PDF needed'}
        return publish(inbox, pid='p2', doi=doi)
    run_desk(desk, inbox, out, first, screen)
    tasks = out/'reports/human_tasks.md'
    assert tasks.read_text().count('- [ ] Send the data request') == 1
    tasks.write_text(tasks.read_text().replace('- [ ] Send the data request', '- [x] Send the data request'))
    seen = {}
    def second(doi):
        assert doi.endswith('one')
        return publish(inbox, pid='p1', doi=doi)
    def screen_one(pid):
        seen['p1'] = True
        return {'label': {'status': 'NA', 'derived': 'NA'}, 'review': {'required': False, 'curator': None}}
    run_desk(desk, inbox, out, second, screen_one, resume=True)
    assert seen and '- [x] Send the data request' in tasks.read_text()


def test_desk_rejects_dois_mapping_to_the_same_paper_id(tmp_path):
    for a, b in [('10.1000/x.v1', '10.1000/x.v2'), ('10.1000/a-b', '10.1000/a.b')]:
        desk = tmp_path/'desk.json'; desk.write_text(json.dumps([{'doi': a}, {'doi': b}]))
        try:
            ids = {e['paper_id'] for e in load_desk(desk)}
        except ValueError as exc:
            assert 'duplicate desk paper_id' in str(exc) and a in str(exc) and b in str(exc)
        else:
            assert len(ids) == 2, (a, b)

