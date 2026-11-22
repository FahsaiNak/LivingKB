"""Creation mode skips duplicate assessment, never scientific/access evidence."""
from types import SimpleNamespace
import pytest
from core.rules import derive_label
from core.steps import init_state
from core.schema import NECESSARY_FIELDS

VALUES=dict(in_domain='yes',empirical='reuses_others',granularity='individual_longitudinal',data_exists='yes',access='public',kb_relation='unknown')
FIELDS={k:'present' for k in NECESSARY_FIELDS}
SKIPPED={'status':'not_assessed','kb_check':'skipped','reason':'no_kb_index_provided','mode':'creation','verified':False,'issues':[]}


def test_creation_skips_duplicate_coverage_but_does_not_claim_absence():
    assert derive_label(VALUES,FIELDS,SKIPPED)[0]=='DE'
    assert derive_label({**VALUES,'access':'on_request'},FIELDS,SKIPPED)[0]=='DE-NEA'
    assert derive_label({**VALUES,'granularity':'unknown'},FIELDS,SKIPPED)[0]=='DME'
    assert derive_label(VALUES,{**FIELDS,'IndivID':'missing'},SKIPPED)[0]=='DME'
    assert derive_label(VALUES,FIELDS,{**SKIPPED,'mode':'snapshot'})[0]=='DME'


def test_creation_never_calls_kb_and_skips_librarian_model():
    from core.steps import owner_step
    class LLM:
        def complete(self,*args,**kwargs):pytest.fail('Creation mode must not run the KB Librarian.')
    result=owner_step(init_state('p1'),SimpleNamespace(llm=LLM()),'librarian')
    assert result['facts']['kb_relation']['value']=='unknown'
    assert not result.get('tool_log')


def test_no_index_lookup_explicitly_skipped_and_empty_index_has_total_rows(tmp_path):
    from core.kb import lookup
    assert lookup(None,'10.1000/a')['status']=='skipped'
    p=tmp_path/'kb.csv';p.write_text('study_id,doi\n')
    assert lookup(p,'10.1000/a')['record_count']==0
    p.write_text('study_id,doi\nOne,10.1000/other\n')
    assert lookup(p,'10.1000/a')['record_count']==1


def test_supplied_invalid_index_fails_before_screening(tmp_path,monkeypatch):
    import run_desk,sys
    monkeypatch.setattr(run_desk,'RetrievalTools',lambda *a,**kw:pytest.fail('Invalid index must stop before retrieval.'))
    monkeypatch.setattr(sys,'argv',['run_desk.py','--kb-index',str(tmp_path/'absent.csv')])
    with pytest.raises(SystemExit):run_desk.main()


def test_empty_snapshot_resolves_coverage_despite_optional_provenance_failure():
    from core.provenance import resolve_provenance
    from config import Config
    class Backend:
        def kb_lookup(self,query):return {'status':'available','record_count':0,'snapshot_sha256':'a'*64,'matches':[],'truncated':False}
    class LLM:
        def complete(self,role,*args,**kwargs):
            if role=='reader.provenance':return {'origin':'unknown','additional_data':'unknown','additions_evidence':[], 'sources':[]}
            return {'confirmed_source_ids':[],'additional_data_confirmed':False,'origin_confirmed':False,'reason':'Uncertain'}
    state=init_state('p1');state['facts']={k:{'value':v,'evidence':[]} for k,v in VALUES.items()}
    result=resolve_provenance(state,SimpleNamespace(kb_enabled=True,cfg=Config(),llm=LLM(),tool_backend=Backend()))
    assert result['data_coverage']['status']=='none' and result['data_coverage']['verified']
    assert result['data_coverage']['basis']=='empty_snapshot'


def test_full_creation_graph_has_no_kb_calls_or_dai_and_separate_decision_fields():
    from config import Config
    from core.llm import MockLLM
    from screener_graph import screen_paper
    record=screen_paper('p1',SimpleNamespace(cfg=Config(),llm=MockLLM(Config())))
    assert record['label']['derived']=='DE'
    assert record['data_coverage']['status']=='not_assessed'
    assert record['data_coverage']['kb_check']=='skipped'
    assert not any(c['tool']=='kb_lookup' for c in record['tool_log'])
    assert record['proposed_label']=='DE' and record['final_label']=='DE'
    assert record['review_status']=='not_required'
    assert record['confidence']['calibrated'] is False and record['confidence']['used_for_review'] is False
    import json,jsonschema
    from pathlib import Path
    schema=json.loads((Path(__file__).resolve().parents[2]/'schemas/screening_record.schema.json').read_text())
    jsonschema.validate(record,schema)


def test_review_can_keep_proposed_de_without_finalizing_it():
    from core.steps import gate,finalize
    from config import Config
    state=init_state('p1');state.update(label='DE',rule='Eligible public data',route='full',critic_agreed=True,
        data_coverage=SKIPPED,data_access={'status':'source_verified'},deciding=[],facts={},
        necessary=FIELDS)
    ctx=SimpleNamespace(cfg=Config(),llm=SimpleNamespace(usage={}))
    state.update(gate(state,ctx));record=finalize(state,ctx)['record']
    assert record['proposed_label']=='DE' and record['final_label'] is None
    assert record['review_status']=='pending'
    assert any(r['code']=='visual_confirmation' for r in record['review_reasons'])


def test_creation_cannot_finalize_dai_even_by_curator_override():
    from core.steps import finalize
    state=init_state('p1');state.update(label='DAI',curator_answer={'label':'DAI'})
    with pytest.raises(ValueError,match='DAI'):finalize(state,SimpleNamespace())


def test_nondeciding_access_gap_does_not_escalate_supported_exclusion():
    from core.steps import gate
    state=init_state('p5');state.update(label='NA',rule='Aggregate observations',deciding=['granularity'],
        critic_agreed=True,route='full',unsupported=[{'fact':'access','reason':'Unknown'}])
    result=gate(state,SimpleNamespace())
    assert not result['escalate_reasons']


def test_runner_persists_creation_mode_without_starting_models(tmp_path,monkeypatch):
    import run_desk,sys,json
    desk=tmp_path/'desk.json';desk.write_text('[]')
    monkeypatch.setattr(sys,'argv',['run_desk.py','--desk',str(desk),'--inbox',str(tmp_path/'inbox'),
                                  '--output',str(tmp_path/'run'),'--prepare-only','--creation'])
    run_desk.main()
    config=json.loads((tmp_path/'run/reports/run_configuration.json').read_text())
    assert config['kb_mode']=='creation' and config['kb_index'] is None


def test_snapshot_mode_still_requires_actual_kb_evidence(tmp_path):
    import json,copy,jsonschema
    from pathlib import Path
    from harness import run
    record=run('mock',['p4'],quiet=True,out_dir=tmp_path)[0]
    schema=json.loads((Path(__file__).resolve().parents[2]/'schemas/screening_record.schema.json').read_text())
    for version in ('1.5','1.6'):
        bad=copy.deepcopy(record);bad['schema_version']=version;bad['facts']['kb_relation']['evidence']=[]
        with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad,schema)


def test_unresolved_review_does_not_ask_human_to_accept_dme():
    from core.steps import gate
    state=init_state('p1');state.update(label='DME',rule='Required information unresolved',route='full',critic_agreed=True)
    result=gate(state,SimpleNamespace())
    assert result['proposed_label'] is None
    assert 'Accept DME' not in result['question']
    assert 'No supported label yet' in result['question']


def test_runner_defaults_to_the_central_target_without_starting_models(tmp_path, monkeypatch):
    import run_desk, sys, json
    from pathlib import Path
    desk = tmp_path / 'desk.json'
    desk.write_text('[]')
    monkeypatch.setattr(sys, 'argv', ['run_desk.py', '--desk', str(desk), '--inbox',
                                    str(tmp_path / 'inbox'), '--output', str(tmp_path / 'run'),
                                    '--prepare-only'])
    run_desk.main()
    config = json.loads((tmp_path / 'run/reports/run_configuration.json').read_text())
    expected = Path(__file__).resolve().parents[3] / 'KB/opkc/kb_index.csv'
    assert config['kb_mode'] == 'snapshot' and config['kb_index'] == str(expected)
    assert config['kb_snapshot_sha256']


@pytest.mark.parametrize('stale', ['run_configuration.json', 'summary.json', '000.json'])
def test_runner_refuses_old_layout_output(tmp_path, monkeypatch, stale):
    import run_desk, sys
    desk = tmp_path/'desk.json'; desk.write_text('[]')
    out = tmp_path/'run'; out.mkdir(); (out/stale).write_text('{}')
    monkeypatch.setattr(sys, 'argv', ['run_desk.py', '--desk', str(desk), '--inbox', str(tmp_path/'inbox'),
                                      '--output', str(out), '--prepare-only', '--creation'])
    with pytest.raises(SystemExit):
        run_desk.main()
    assert not (out/'reports').exists()
