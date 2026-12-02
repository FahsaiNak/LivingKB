import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from core.rules import derive_label
from core.schema import NECESSARY_FIELDS

VALUES=dict(in_domain='yes',empirical='reuses_others',granularity='individual_longitudinal',data_exists='yes',access='public',kb_relation='new')
FIELDS={k:'present' for k in NECESSARY_FIELDS}


def test_reused_empirical_data_are_not_automatically_dme():
    assert derive_label(VALUES,FIELDS,{'status':'none','verified':True})[0]=='DE'


@pytest.mark.parametrize('relation',['same_doi','same_cohort','preprint_of','sub_study_of'])
def test_relationship_alone_never_establishes_complete_data_coverage(relation):
    assert derive_label({**VALUES,'kb_relation':relation},FIELDS,{'status':'unknown','verified':False})[0]=='DME'


@pytest.mark.parametrize('coverage,expected',[
    ({'status':'all','verified':True,'critic_confirmed':True,'additional_data':'no'},'DAI'),
    ({'status':'all','verified':True,'critic_confirmed':False},'DME'),
    ({'status':'partial','verified':True,'additional_data':'yes'},'DE'),
    ({'status':'none','verified':True},'DE'),
    ({'status':'unknown','verified':False},'DME'),
])
def test_coverage_is_separate_from_reuse_and_access(coverage,expected):
    assert derive_label(VALUES,FIELDS,coverage)[0]==expected


def test_kb_unavailable_is_distinct_from_an_empty_available_snapshot(tmp_path):
    from core.kb import lookup
    assert lookup(None,'10.1000/a')['status']=='skipped'
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,dataset_id,data_scope\n')
    result=lookup(kb,'10.1000/a')
    assert result['status']=='available' and result['matches']==[] and result['snapshot_sha256']


def test_kb_doi_search_is_exact_and_does_not_export_reference_labels(tmp_path):
    from core.kb import lookup
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,dataset_id,data_scope,status,gold_label\ns1,10.1000/a12,Study,C,DS1,All subjects,DIGESTED,DE\n')
    assert lookup(kb,'10.1000/a1')['matches']==[]
    hit=lookup(kb,'10.1000/a12')['matches'][0]
    assert hit['record_id'] and hit['dataset_id']=='DS1' and hit['data_scope']=='All subjects'
    assert 'status' not in hit and 'gold_label' not in hit


def test_coverage_cannot_be_supported_by_doi_match_without_data_scope():
    from core.provenance import validate_coverage
    source={'source_id':'source-0','source_doi':'10.1000/a','dataset_id':'','scope':'Daily viral loads',
            'contribution':'reused','evidence':[{'quote':'Daily viral loads were obtained from study A.'}]}
    provenance={'sources':[source],'additional_data':'no','issues':[]}
    proposal={'status':'all','matches':[{'source_id':'source-0','kb_record_id':'kb1','coverage':'all',
                 'source_quote':source['evidence'][0]['quote'],'kb_quote':''}]}
    result=validate_coverage(proposal,provenance,{'kb1':{'doi':'10.1000/a','data_scope':''}},True)
    assert result['status']=='unknown' and not result['verified']


def test_coverage_requires_every_source_and_no_additional_observations():
    from core.provenance import validate_coverage
    a={'source_id':'source-0','source_doi':'10.1000/a','dataset_id':'','scope':'Daily viral loads',
       'contribution':'reused','evidence':[{'quote':'Daily viral loads were obtained from study A.'}]}
    b={**a,'source_id':'source-1','source_doi':'10.1000/b','contribution':'original'}
    edge={'source_id':'source-0','kb_record_id':'kb1','coverage':'all','source_quote':a['evidence'][0]['quote'],'kb_quote':'Daily viral loads'}
    hits={'kb1':{'doi':'10.1000/a','data_scope':'Daily viral loads'}}
    assert validate_coverage({'status':'all','matches':[edge]},{'sources':[a,b],'additional_data':'no','issues':[]},hits,True)['status']=='unknown'
    assert validate_coverage({'status':'all','matches':[edge]},{'sources':[a],'additional_data':'yes','issues':[]},hits,True)['status']=='unknown'
    assert validate_coverage({'status':'all','matches':[edge]},{'sources':[a],'additional_data':'no','issues':[]},hits,False)['status']=='unknown'
    assert validate_coverage({'status':'all','matches':[edge]},{'sources':[a],'additional_data':'no','issues':[]},hits,True)['status']=='all'


def test_partial_coverage_only_hands_off_uncovered_artifact_bindings():
    from core.provenance import remaining_access
    access={'access':'public','status':'verified','issues':[],
            'sources':[{'evidence_tool_call_id':'old'},{'evidence_tool_call_id':'new'}]}
    provenance={'sources':[{'source_id':'source-0','source_call_ids':['old']},
                           {'source_id':'source-1','source_call_ids':['new']}]}
    coverage={'status':'partial','matches':[{'source_id':'source-0','coverage':'all'}]}
    result=remaining_access(access,provenance,coverage)
    assert [s['evidence_tool_call_id'] for s in result['sources']]==['new']
    provenance['sources'][1]['source_call_ids']=[]
    assert remaining_access(access,provenance,coverage)['issues']


def test_provenance_rejects_invented_doi_even_when_dataset_name_exists():
    from core.provenance import validate_sources
    paper={'meta':{'doi':'10.1000/current'},'text':'The longitudinal observations are in dataset DATASET-123.'}
    out={'origin':'reused','additional_data':'unknown','sources':[{'source_doi':'10.1000/invented','dataset_id':'DATASET-123','scope':'Longitudinal observations','contribution':'reused','source_call_ids':[],
         'evidence':[{'quote':paper['text']}]}]}
    assert validate_sources(out,paper,[])['sources']==[]


def test_partial_claim_needs_distinguishable_additional_source_scope():
    from core.provenance import validate_coverage
    source={'source_id':'source-0','source_doi':'10.1000/a','dataset_id':'','scope':'Daily viral loads',
            'contribution':'reused','evidence':[{'quote':'Daily viral loads were obtained from study A.'}]}
    p={'sources':[source],'additional_data':'yes','issues':[]}
    edge={'source_id':'source-0','kb_record_id':'kb1','coverage':'partial','source_quote':source['evidence'][0]['quote'],'kb_quote':'Daily viral loads'}
    assert validate_coverage({'status':'partial','matches':[edge]},p,{'kb1':{'doi':'10.1000/a','data_scope':'Daily viral loads'}},True)['status']=='unknown'


def test_source_trace_queries_original_study_before_allowing_reuse_to_de(tmp_path):
    from config import Config
    from core.steps import init_state
    from core.provenance import resolve_provenance
    from core.kb import lookup
    from core.paper import load_paper
    kb=tmp_path/'empty.csv';kb.write_text('study_id,doi,title,cohort,data_scope\n')
    queries=[]
    class Backend:
        def kb_lookup(self,query):
            queries.append(query);return lookup(kb,query)
    class LLM:
        def complete(self,role,*args,**kwargs):
            if role=='critic.provenance':return {'origin_confirmed':True,'additional_data_confirmed':True,'confirmed_source_ids':['source-0'],'reason':'Synthetic evidence supports this trace.'}
            assert role=='reader.provenance'
            return selected_trace({'origin':'reused','additional_data':'no','additions_evidence':[{'quote':'No additional participants, measurements or follow-up are included in this preprint.'}],
                'sources':[{'source_doi':'10.0000/synthetic.doe2025-journal','dataset_id':'','cohort':'FICTCOHORT','scope':'85 participants, daily swabs for 14 days','contribution':'reused','source_call_ids':[],
                'evidence':[{'quote':'These observations are exactly the 85-participant daily nasal-swab dataset reported in 10.0000/synthetic.doe2025-journal.'}]}]},args[2])
    state=init_state('p4');state.update(facts={k:{'value':v} for k,v in VALUES.items()})
    result=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))
    assert '10.0000/synthetic.doe2025-journal' in queries and 'FICTCOHORT' in queries
    assert result['data_coverage']['status']=='none' and result['data_coverage']['verified']
    assert derive_label(VALUES,FIELDS,result['data_coverage'])[0]=='DE'


def test_unconfigured_target_kb_never_becomes_a_no_match_claim():
    from config import Config
    from core.steps import init_state
    from core.provenance import resolve_provenance
    class Backend:
        def kb_lookup(self,query):return {'status':'unavailable','matches':[]}
    class LLM:
        def complete(self,*args,**kwargs):pytest.fail('No model needed to declare a target KB unavailable for primary data.')
    state=init_state('p1');state.update(facts={k:{'value':v} for k,v in {**VALUES,'empirical':'new_data'}.items()})
    result=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))
    assert result['data_coverage']['status']=='unknown' and not result['data_coverage']['verified']
    assert derive_label({**VALUES,'empirical':'new_data'},FIELDS,result['data_coverage'])[0]=='DME'


def test_new_record_requires_confirmed_coverage_for_derived_dai(tmp_path):
    import copy,jsonschema
    from harness import run
    record=run('mock',['p4'],quiet=True,out_dir=tmp_path)[0]
    schema=json.loads((Path(__file__).resolve().parents[2]/'schemas/screening_record.schema.json').read_text())
    assert record['label']['derived']=='DAI' and record['data_coverage']['critic_confirmed']
    assert record['kb_match']['found_by'] in record['data_coverage']['lookup_tool_call_ids']
    for field in ['data_coverage','data_provenance','field_mappings','schema_vocabulary']:
        bad=copy.deepcopy(record);del bad[field]
        with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad,schema)
    bad=copy.deepcopy(record);bad['data_coverage']['critic_confirmed']=False
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad,schema)


def test_invalid_kb_snapshot_is_unavailable_not_empty(tmp_path):
    from core.kb import lookup
    kb=tmp_path/'bad.csv';kb.write_text('not,a,kb\nthis,is,unrelated\n')
    assert lookup(kb,'10.1000/a')['status']=='unavailable'


def test_partial_overlap_trace_keeps_new_observations_out_of_dai(tmp_path,monkeypatch):
    from config import Config
    from core.steps import init_state
    from core import steps
    from core.provenance import resolve_provenance,remaining_access
    from core.kb import lookup
    reused='We reused the individual measurements published in 10.1000/original.'
    added='Ten additional patients were sampled daily in the current study.'
    paper={'id':'case','meta':{'doi':'10.1000/current','title':'Additional longitudinal observations'},
           'text':reused+' '+added,'sections':{'Methods':reused+' '+added}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,data_scope\nOld,10.1000/original,Original study,C,Original patients daily measurements\n')
    hit=lookup(kb,'10.1000/original')['matches'][0]
    class Backend:
        def kb_lookup(self,query):return lookup(kb,query)
    class LLM:
        def complete(self,role,*args,**kwargs):
            if role=='critic.provenance':return {'origin_confirmed':True,'additional_data_confirmed':True,'confirmed_source_ids':['source-0','source-1'],'reason':'Synthetic old/new observations are distinct.'}
            if role=='reader.provenance':return selected_trace({'origin':'mixed','additional_data':'yes','additions_evidence':[{'quote':added}],
                'sources':[{'source_doi':'10.1000/original','dataset_id':'','cohort':'C','scope':'Original patients daily measurements','contribution':'reused','source_call_ids':['old'],'evidence':[{'quote':reused}]},
                           {'source_doi':'10.1000/current','dataset_id':'','cohort':'C','scope':'Ten additional patients sampled daily','contribution':'original','source_call_ids':['new'],'evidence':[{'quote':added}]}]},args[2])
            if role=='librarian.coverage':return {'status':'partial','matches':[{'source_id':'source-0','kb_record_id':hit['record_id'],'coverage':'all','source_quote':reused,'kb_quote':hit['data_scope']}],'reason':'Current study adds ten patients.'}
            assert role=='critic.coverage'
            return {'confirmed':True,'reason':'Old observations included; ten new patients are distinct.'}
    state=init_state('case');state.update(facts={k:{'value':v} for k,v in VALUES.items()},
        tool_log=[{'id':k,'tool':'verify_data_access','result':{'status':'verified'}} for k in ['old','new']])
    result=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))
    assert result['data_coverage']['status']=='partial'
    assert derive_label(VALUES,FIELDS,result['data_coverage'])[0]=='DE'
    access={'access':'public','status':'verified','issues':[],'sources':[{'evidence_tool_call_id':'old'},{'evidence_tool_call_id':'new'}]}
    handoff=remaining_access(access,result['data_provenance'],result['data_coverage'])
    assert [s['evidence_tool_call_id'] for s in handoff['sources']]==['new']
    assert handoff['sources'][0]['observation_scope'][0]['scope']=='Ten additional patients sampled daily'


def test_same_cohort_with_demonstrably_distinct_observations_can_have_no_coverage():
    from core.provenance import validate_coverage
    quote='Ten new participants were sampled in 2026, outside the original 2020 cohort.'
    source={'source_id':'source-0','source_doi':'10.1000/new','dataset_id':'','scope':'Ten new participants in 2026','contribution':'original','evidence':[{'quote':quote}]}
    provenance={'sources':[source],'additional_data':'yes','issues':[]}
    hit={'doi':'10.1000/old','data_scope':'Original participants sampled in 2020.'}
    proposal={'status':'none','matches':[{'source_id':'source-0','kb_record_id':'kb1','coverage':'none','source_quote':quote,'kb_quote':hit['data_scope']}]}
    result=validate_coverage(proposal,provenance,{'kb1':hit},True)
    assert result['status']=='none' and result['verified']
    assert derive_label(VALUES,FIELDS,result)[0]=='DE'
    proposal['matches']=[]
    assert validate_coverage(proposal,provenance,{'kb1':hit},True)['status']=='unknown'


def test_dai_still_requires_supported_scientific_eligibility(tmp_path):
    from harness import run
    from core.steps import init_state,verifier
    record=run('mock',['p4'],quiet=True,out_dir=tmp_path)[0]
    state=init_state('p4');state.update(facts=record['facts'],necessary=record['necessary_fields'],
        tool_log=record['tool_log'],data_provenance=record['data_provenance'],data_coverage=record['data_coverage'])
    state['facts']['in_domain']['evidence']=[{'quote':'Invented claim that this paper measures pathogen kinetics.'}]
    result=verifier(state,SimpleNamespace(kb_enabled=True))
    assert result['check_results']['screening_eligibility']['status']=='uncertain'
    assert result['label']=='DME'


def test_provenance_context_follows_author_year_data_source_beyond_reference_prefix():
    from core.tools import ToolBox
    methods='We used data from the IDAMS study (Jaenisch et al., 2016).'
    target='Jaenisch T. 2016. The IDAMS observational study. DOI: 10.1000/idams.'
    refs=('Unrelated B. 2001. Other research.\n\n'*200)+target
    paper={'id':'p','meta':{'doi':'10.1000/current','title':'Study'},'text':methods+'\n'+refs,
           'sections':{'Methods':methods,'References':refs}}
    result=ToolBox(paper,'reader',0).call('read_data_provenance_context',{})['result']
    assert any(target in r for r in result['source_references'])
    assert result['source_passages'] and len(result['source_references'])<=6


def test_coverage_rejects_contradictory_duplicate_comparisons():
    from core.provenance import validate_coverage
    quote='Daily measurements are from the original cohort.'
    p={'sources':[{'source_id':'source-0','source_doi':'10.1000/a','dataset_id':'','contribution':'reused','evidence':[{'quote':quote}]}],'additional_data':'no','issues':[]}
    hit={'doi':'10.1000/a','data_scope':'All cohort measurements.'}
    edge={'source_id':'source-0','kb_record_id':'kb1','coverage':'all','source_quote':quote,'kb_quote':hit['data_scope']}
    result=validate_coverage({'status':'all','matches':[edge,{**edge,'coverage':'none'}]},p,{'kb1':hit},True)
    assert result['status']=='unknown'


def test_label_rules_fail_closed_for_invalid_coverage_or_added_data_in_all_claim():
    assert derive_label(VALUES,FIELDS,{'status':'bogus','verified':True})[0]=='DME'
    assert derive_label(VALUES,FIELDS,{'status':'all','verified':True,'critic_confirmed':True,'additional_data':'yes'})[0]=='DME'


def test_partial_coverage_requires_positive_overlap_not_only_negative_comparisons():
    from core.provenance import validate_coverage
    source={'source_id':'source-0','source_doi':'10.1000/a','dataset_id':'','scope':'New daily viral loads',
            'contribution':'original','evidence':[{'quote':'New daily viral loads were measured.'}]}
    edge={'source_id':'source-0','kb_record_id':'kb1','coverage':'none',
          'source_quote':source['evidence'][0]['quote'],'kb_quote':'Different observations'}
    result=validate_coverage({'status':'partial','matches':[edge]},
        {'sources':[source],'additional_data':'yes','issues':[]},
        {'kb1':{'doi':'10.1000/b','data_scope':'Different observations'}},True)
    assert result['status']=='unknown' and not result['verified']


def _publication_case(tmp_path, monkeypatch, coverage_status, edge_coverage):
    """A paper whose reused source cannot be confirmed, but whose own DOI is filed in the KB as two records."""
    from config import Config
    from core.steps import init_state
    from core import steps
    from core.provenance import resolve_provenance
    from core.kb import lookup
    reused='We retrieved longitudinal milk Ct values from two experimentally infected cows [7], see 10.1000/other.'
    natural='Ct values from twelve naturally infected cows were also analysed.'
    paper={'id':'case','meta':{'doi':'10.1000/current','title':'Viral kinetics in dairy cattle'},
           'text':reused+' '+natural,'sections':{'Methods':reused+' '+natural}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,data_scope\n'
        'Cur_A,10.1000/current,,,2 distinct individuals; host: Dairy cattle; specimen: milk\n'
        'Cur_B,10.1000/current,,,12 distinct individuals; host: Dairy cattle; specimen: milk\n')
    hits=lookup(kb,'10.1000/current')['matches']
    roles=[]
    class Backend:
        def kb_lookup(self,query):return lookup(kb,query)
    class LLM:
        def complete(self,role,*args,**kwargs):
            roles.append(role)
            if role=='reader.provenance':return selected_trace({'origin':'reused','additional_data':'yes','additions_evidence':[{'quote':natural}],
                'sources':[{'source_doi':'10.1000/other','dataset_id':'','cohort':'C','scope':'Two cows','contribution':'reused','source_call_ids':['src'],'evidence':[{'quote':reused}]}]},args[2])
            if role=='critic.provenance':return {'origin_confirmed':True,'additional_data_confirmed':True,'confirmed_source_ids':[],'reason':'Cited DOI is not the data source.'}
            if role=='librarian.coverage':
                assert 'filed under this publication' in args[1]
                return {'status':coverage_status,'matches':[{'source_id':'publication','kb_record_id':h['record_id'],'coverage':edge_coverage,
                        'source_quote':q,'kb_quote':h['data_scope']} for h,q in zip(hits,[reused,natural])],'reason':'Compared by host, specimen and individuals.'}
            assert role=='critic.coverage'
            return {'confirmed':True,'reason':'Both records match the analysed cows.'}
    state=init_state('case');state.update(facts={k:{'value':v} for k,v in VALUES.items()},
        tool_log=[{'id':'src','tool':'verify_data_access','result':{'status':'verified'}}])
    result=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))
    return result, roles


def test_unresolved_reuse_still_compares_kb_records_filed_under_the_paper_doi(tmp_path,monkeypatch):
    result,roles=_publication_case(tmp_path,monkeypatch,'all','partial')
    coverage=result['data_coverage']
    assert 'librarian.coverage' in roles and coverage['basis']=='publication_doi'
    assert coverage['status']=='all' and coverage['verified'] and coverage['additional_data']=='no'
    assert 'source_relationship_not_confirmed' in coverage['provenance_issues']
    assert derive_label(VALUES,FIELDS,coverage)[0]=='DAI'


def test_publication_level_partial_coverage_is_new_data(tmp_path,monkeypatch):
    coverage=_publication_case(tmp_path,monkeypatch,'partial','partial')[0]['data_coverage']
    assert coverage['status']=='partial' and coverage['additional_data']=='yes'
    assert derive_label(VALUES,FIELDS,coverage)[0]=='DE'


def test_kb_lookup_accepts_a_labelled_doi_query(tmp_path):
    from core.kb import lookup
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,dataset_id,data_scope\ns1,10.1000/a12,Study,C,DS1,All subjects\n')
    for query in ['DOI 10.1000/a12','doi:10.1000/A12','https://doi.org/10.1000/a12']:
        assert [m['match_type'] for m in lookup(kb,query)['matches']]==['identifier']


def _cohort_index(tmp_path):
    kb=tmp_path/'kb_index.csv'
    kb.write_text('study_id,doi,title,cohort,cohort_aliases,collection_period,source_dois,confirmed_source_dois,data_scope\n'
        'Kissler2023,10.1038/k23,Viral kinetics,NBA occupational health program,NBA; National Basketball Association,'
        '2020-03 to 2022-07,10.1371/pbio1; 10.1056/nejm1,10.1371/pbio1,1918 distinct individuals\n')
    return kb


def test_kb_lookup_finds_related_publications_and_named_cohorts(tmp_path):
    from core.kb import lookup, cohort_mentions
    kb=_cohort_index(tmp_path)
    related=lookup(kb,'DOI 10.1371/PBIO1')['matches']
    assert [(m['study_id'],m['match_type'],m['link_confirmed']) for m in related]==[('Kissler2023','related',True)]
    assert lookup(kb,'10.1056/nejm1')['matches'][0]['link_confirmed'] is False
    assert lookup(kb,'National Basketball Association occupational health program')['matches'][0]['match_type'] in ('cohort','candidate')
    assert lookup(kb,'NBA')['matches'][0]['match_type']=='cohort'
    assert cohort_mentions(kb,'Participants from the NBA were sampled daily.')==['NBA']
    assert cohort_mentions(kb,'the nba draft')==[]                                  # acronyms are case-sensitive
    assert cohort_mentions(kb,'members of the National Basketball Association')==['National Basketball Association']


def test_paper_naming_a_kb_cohort_is_compared_not_assumed_new(tmp_path,monkeypatch):
    """No DOI links the paper to the KB, but it names a cohort a KB study holds: coverage must be
    assessed against that study instead of being recorded as a verified 'none'."""
    from config import Config
    from core.steps import init_state
    from core import steps
    from core.provenance import resolve_provenance
    from core.kb import lookup
    kb=_cohort_index(tmp_path)
    text='We sampled 173 participants of the National Basketball Association occupational health program daily.'
    paper={'id':'case','meta':{'doi':'10.1000/unlinked','title':'Viral dynamics'},'text':text,'sections':{'Methods':text}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    roles=[]
    class Backend:
        tools=SimpleNamespace(kb_index=kb)
        def kb_lookup(self,query):return lookup(kb,query)
    class LLM:
        def complete(self,role,*args,**kwargs):
            roles.append(role)
            if role=='librarian.coverage':return {'status':'unknown','matches':[],'reason':'Same cohort; overlap needs review.'}
            return {'confirmed':False,'reason':'Cannot tell which participants overlap.'}
    values={**VALUES,'empirical':'new_data'}
    state=init_state('case');state.update(facts={k:{'value':v,'evidence':[{'quote':text}]} for k,v in values.items()},
        tool_log=[{'id':'src','tool':'verify_data_access','result':{'status':'verified'}}])
    coverage=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))['data_coverage']
    assert 'librarian.coverage' in roles and coverage['status']=='unknown' and not coverage['verified']
    assert [r['match_type'] for r in coverage['kb_records']]==['cohort']
    assert derive_label(values,FIELDS,coverage)[0]=='DME'


def test_related_doi_counts_as_an_identifier_for_coverage():
    from core.provenance import validate_coverage
    source={'source_id':'s0','source_doi':'10.1371/pbio1','dataset_id':'','evidence':[{'quote':'q'}],'contribution':'original'}
    hit={'doi':'10.1038/k23','source_doi':'','source_dois':'10.1371/pbio1; 10.1056/nejm1','data_scope':'scope'}
    edge={'source_id':'s0','kb_record_id':'k','coverage':'all','source_quote':'q','kb_quote':'scope'}
    result=validate_coverage({'status':'all','matches':[edge]},{'sources':[source],'additional_data':'no','issues':[]},{'k':hit},True)
    assert result['status']=='all' and result['verified']


def test_repeated_agreeing_edges_and_scope_excerpts_are_accepted():
    from core.provenance import validate_coverage
    source={'source_id':'s0','source_doi':'10.1/p','dataset_id':'','contribution':'original',
            'evidence':[{'quote':'We sampled 68 NBA players daily between June and December 2020.'}]}
    scope='21554 measurement rows; 1918 distinct individuals; host: Human; specimen: nasal+oropharyngeal'
    hit={'doi':'10.1/k','source_doi':'','source_dois':'10.1/p','data_scope':scope}
    edge=lambda cov,q='68 NBA players daily':{'source_id':'s0','kb_record_id':'k','coverage':cov,'source_quote':q,
                                             'kb_quote':'1918 distinct individuals; host: Human'}
    prov={'sources':[source],'additional_data':'no','issues':[]}
    ok=validate_coverage({'status':'all','matches':[edge('all'),edge('all','between June and December 2020')]},prov,{'k':hit},True)
    assert ok['status']=='all' and ok['verified'] and len(ok['matches'])==1
    clash=validate_coverage({'status':'all','matches':[edge('all'),edge('partial')]},prov,{'k':hit},True)
    assert clash['status']=='unknown' and any('contradictory' in i for i in clash['issues'])
    short=validate_coverage({'status':'all','matches':[{**edge('all'),'kb_quote':'Human'}]},prov,{'k':hit},True)
    assert short['status']=='unknown'                                   # a few words are not a quote


def test_strongest_match_per_record_and_confirmed_link_reach_the_comparison(tmp_path,monkeypatch):
    """The paper's DOI finds Kissler2023 as 'related' (confirmed) and a cohort lookup finds it again as
    'cohort': the record keeps 'related', the publication is compared as a whole, and the models are told
    the link is curator-confirmed and that a larger KB record can still cover everything."""
    from config import Config
    from core.steps import init_state
    from core import steps
    from core.provenance import resolve_provenance
    from core.kb import lookup
    kb=_cohort_index(tmp_path)
    text='We followed 68 players of the National Basketball Association with daily tests.'
    paper={'id':'case','meta':{'doi':'10.1371/pbio1','title':'Viral dynamics'},'text':text,'sections':{'Methods':text}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    prompts={}
    class Backend:
        tools=SimpleNamespace(kb_index=kb)
        def kb_lookup(self,query):return lookup(kb,query)
    class LLM:
        def complete(self,role,paper_id,system,user,*args,**kwargs):
            prompts[role]=system
            if role=='reader.provenance':return selected_trace({'origin':'primary','additional_data':'yes','additions_evidence':[{'quote':text}],
                'sources':[{'source_doi':'10.1371/pbio1','dataset_id':'','cohort':'NBA','scope':'68 players','contribution':'original','source_call_ids':['src'],'evidence':[{'quote':text}]}]},user)
            if role=='critic.provenance':return {'origin_confirmed':True,'additional_data_confirmed':True,'confirmed_source_ids':['source-0'],'reason':'ok'}
            if role=='librarian.coverage':
                rid=json.loads(user)['kb_matches'];rid=next(iter(rid))
                return {'status':'all','matches':[{'source_id':'publication','kb_record_id':rid,'coverage':'all',
                        'source_quote':text,'kb_quote':'1918 distinct individuals'}],'reason':'Confirmed link; no contradiction.'}
            return {'confirmed':True,'reason':'Period, host and specimen agree.'}
    state=init_state('case');state.update(facts={k:{'value':v,'evidence':[{'quote':text}]} for k,v in {**VALUES,'empirical':'new_data'}.items()},
        tool_log=[{'id':'src','tool':'verify_data_access','result':{'status':'verified'}}])
    coverage=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))['data_coverage']
    assert [(r['study_id'],r['match_type'],r['link_confirmed']) for r in coverage['kb_records']]==[('Kissler2023','related',True)]
    assert coverage['basis']=='publication_doi' and coverage['status']=='all' and coverage['additional_data']=='no'
    assert 'Curators have established' in prompts['librarian.coverage'] and 'hold MORE' in prompts['critic.coverage']
    assert 'KB counts LARGER' in prompts['critic.coverage']
    assert 'IN THE KB never prevent all' in prompts['critic.coverage'] and 'no new patients' not in prompts['critic.coverage']
    assert derive_label({**VALUES,'empirical':'new_data'},FIELDS,coverage)[0]=='DAI'


def test_kb_quotes_may_cite_any_record_field_with_labels():
    from core.provenance import _kb_quote_ok
    hit={'cohort':'NBA occupational health program','cohort_aliases':'National Basketball Association; NBA',
         'collection_period':'2020-03-11 to 2022-07-28',
         'data_scope':'21554 measurement rows; 1918 distinct individuals; host: Human; subtype: BA.1, Delta; specimen: nasal+oropharyngeal'}
    assert _kb_quote_ok('collection_period: 2020-03-11 to 2022-07-28', hit)
    assert _kb_quote_ok('cohort: NBA occupational health program; collection_period: 2020-03-11 to 2022-07-28', hit)
    assert _kb_quote_ok('data_scope: subtype: BA.1, Delta; host: Human', hit)          # reordered data_scope parts
    assert not _kb_quote_ok('cohort: NBA occupational health program; 68 players', hit)  # invented part
    assert not _kb_quote_ok('Human', hit)                                               # too little to be a quote


def test_models_see_relation_and_confirmation_plainly_and_combined_totals():
    from core.provenance import _for_models, _combined
    matches={'a':{'record_id':'a','match_type':'related','link_confirmed':True,'study_id':'K','data_scope':'x'},
             'b':{'record_id':'b','match_type':'identifier','link_confirmed':False,'study_id':'E1',
                  'data_scope':'485 measurement rows; 2 distinct individuals; TimeDays 0 to 24'},
             'c':{'record_id':'c','match_type':'identifier','study_id':'E2',
                  'data_scope':'167 measurement rows; 13 distinct individuals; TimeDays 1 to 92.0226. Rows present.'}}
    seen=_for_models(matches,{})
    assert seen['a']['inclusion_confirmed_by_curator'] is True and 'match_type' not in seen['a']
    assert seen['b']['relation_to_publication'].startswith("filed under this publication")
    total=_combined({k:matches[k] for k in ('b','c')})
    assert (total['measurement_rows'],total['distinct_individuals_summed_across_records'],total['TimeDays_span'])==(652,15,'0 to 92.0226')


def test_records_opkc_curated_from_the_paper_count_as_confirmed_and_bring_their_evidence():
    from core.provenance import _for_models, publication_provenance
    text='We pooled two studies. The data for the 12 naturally infected cows are from Caserta et al.'
    paper={'id':'e','meta':{'doi':'10.1101/eales'},'text':text,'sections':{'Methods':text}}
    own={'k1':{'record_id':'k1','match_type':'identifier','doi':'10.1101/eales','record_origin':'opkc_import',
               'study_id':'Eales_Caserta','data_scope':'167 rows',
               'evidence':'The data for the 12 naturally infected cows are from Caserta et al. | invented sentence'},
         'k2':{'record_id':'k2','match_type':'identifier','doi':'10.1101/eales','record_origin':'agent_recruit',
               'study_id':'Eales_Agent','data_scope':'5 rows'}}
    seen=_for_models(own,paper)
    assert seen['k1']['inclusion_confirmed_by_curator'] is True and 'curated by OPKC' in seen['k1']['relation_to_publication']
    assert seen['k2']['inclusion_confirmed_by_curator'] is False                     # agent rows get the full comparison
    state={'facts':{'empirical':{'evidence':[{'quote':'We pooled two studies.'}]}},'tool_log':[]}
    pub=publication_provenance({'origin_evidence':[],'additions_evidence':[]},paper,state,own)
    quotes=[e['quote'] for e in pub['sources'][0]['evidence']]
    assert 'The data for the 12 naturally infected cows are from Caserta et al.' in quotes and 'invented sentence' not in quotes


def test_a_pair_is_judged_by_its_valid_edges_and_quotes_may_come_from_study_evidence_or_the_paper():
    from core.provenance import validate_coverage
    text='Thirty-four healthy adult volunteers were inoculated. Eighteen developed sustained infection.'
    paper={'id':'w','meta':{'doi':'10.1/w'},'text':text,'sections':{'Main':text}}
    source={'source_id':'publication','source_doi':'10.1/w','dataset_id':'','contribution':'original',
            'evidence':[{'quote':'Eighteen developed sustained infection.'}]}
    hit={'doi':'10.1/w','source_doi':'','data_scope':'1368 measurement rows; 18 distinct individuals',
         'evidence':'individual-level VL data were previously presented in the challenge study'}
    prov={'sources':[source],'additional_data':'no','issues':[]}
    bad={'source_id':'publication','kb_record_id':'k','coverage':'all','source_quote':'an invented sentence about cows',
         'kb_quote':'1368 measurement rows'}
    from_paper={'source_id':'publication','kb_record_id':'k','coverage':'all',
                'source_quote':'Thirty-four healthy adult volunteers were inoculated.',
                'kb_quote':'individual-level VL data were previously presented'}
    ok=validate_coverage({'status':'all','matches':[bad,from_paper]},prov,{'k':hit},True,paper=paper)
    assert ok['status']=='all' and ok['verified'] and ok['matches']==[from_paper]
    none=validate_coverage({'status':'all','matches':[bad]},prov,{'k':hit},True,paper=paper)
    assert none['status']=='unknown' and any('lacks source evidence' in i for i in none['issues'])
    no_paper=validate_coverage({'status':'all','matches':[from_paper]},prov,{'k':hit},True)
    assert no_paper['status']=='unknown'                       # without the paper, only traced evidence counts


@pytest.mark.parametrize('failing',['librarian.coverage','critic.coverage'])
def test_a_coverage_model_crash_leaves_the_paper_for_review_instead_of_stopping(failing):
    from core.provenance import assess_coverage
    from core.llm import LLMBackendError
    class LLM:
        def complete(self,role,*args,**kwargs):
            if role==failing:raise LLMBackendError('CUDA error: an illegal memory access was encountered')
            if role=='librarian.coverage':return {'status':'all','matches':[],'reason':'r'}
            return {'confirmed':True,'reason':'ok'}
    source={'source_id':'publication','source_doi':'10.1/p','dataset_id':'','contribution':'original','evidence':[{'quote':'q'}]}
    coverage=assess_coverage({'sources':[source],'additional_data':'no','issues':[]},
        {'k':{'record_id':'k','match_type':'identifier','doi':'10.1/p','data_scope':'s'}},
        {'id':'p','meta':{'doi':'10.1/p'},'text':'q','sections':{}},SimpleNamespace(llm=LLM()),{'tier':'small'},publication_level=True)
    assert coverage['status']=='unknown' and not coverage['verified']
    assert any('failed' in str(i) for i in coverage['issues']) or coverage['critic_assessment']['confirmed'] is False


def test_confirmed_complete_kb_coverage_outranks_a_scientific_exclusion():
    covered={'status':'all','verified':True,'critic_confirmed':True,'additional_data':'no'}
    excluded={**VALUES,'empirical':'model_only','granularity':'aggregate'}
    assert derive_label(excluded,FIELDS,covered)[0]=='DAI'
    assert derive_label(excluded,FIELDS,{**covered,'critic_confirmed':False})[0]=='NA'     # unconfirmed: exclusion stands


def test_an_excluded_paper_with_own_kb_records_still_gets_the_kb_check(tmp_path,monkeypatch):
    from config import Config
    from core.steps import init_state
    from core import steps
    from core.provenance import resolve_provenance
    from core.kb import lookup
    text='We collected 19,941 viral samples from 173 participants of the National Basketball Association.'
    paper={'id':'n','meta':{'doi':'10.1056/nejm1','title':'Viral dynamics'},'text':text,'sections':{'Main':text}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    kb=_cohort_index(tmp_path)
    roles=[]
    class Backend:
        tools=SimpleNamespace(kb_index=kb)
        def kb_lookup(self,query):return lookup(kb,query)
    class LLM:
        def complete(self,role,paper_id,system,user,*a,**k):
            roles.append(role)
            if role=='librarian.coverage':
                rid=next(iter(json.loads(user)['kb_matches']))
                return {'status':'all','matches':[{'source_id':'publication','kb_record_id':rid,'coverage':'all',
                        'source_quote':text,'kb_quote':'1918 distinct individuals'}],'reason':'Same NBA cohort, in the KB.'}
            return {'confirmed':True,'reason':'No contradiction.'}
    values={**VALUES,'empirical':'model_only','granularity':'aggregate'}
    state=init_state('n');state.update(facts={k:{'value':v,'evidence':[{'quote':text}]} for k,v in values.items()},tool_log=[])
    result=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))
    coverage=result['data_coverage']
    assert roles==['librarian.coverage','critic.coverage'] and coverage['basis']=='publication_doi_excluded'
    assert derive_label(values,FIELDS,coverage)[0]=='DAI'
    state['data_provenance']=result['data_provenance']                                  # unchanged basis: reused
    assert 'reuse' in resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))['trace'][-1]
    unrelated={**paper,'meta':{'doi':'10.1/unrelated','title':'x'}}
    monkeypatch.setattr(steps,'_paper',lambda *a:unrelated);roles.clear()
    state=init_state('u');state.update(facts={k:{'value':v,'evidence':[{'quote':text}]} for k,v in values.items()},tool_log=[])
    none=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))
    assert roles==[] and none['data_coverage']['status']=='unknown'                     # no own records: no model call


def _dai_state(records, matches):
    from core.steps import init_state
    coverage={'status':'all','verified':True,'critic_confirmed':True,'additional_data':'no','issues':[],
              'kb_records':records,'matches':matches}
    state=init_state('p');state.update(label='DAI',rule='R3',deciding=['kb_relation'],critic_agreed=True,
                                       facts={'kb_relation':{'value':'same_cohort','evidence':[],'owner':'librarian'}},data_coverage=coverage)
    return state


@pytest.mark.parametrize('records,reviewed',[
    ([{'record_id':'k','match_type':'identifier','record_origin':'opkc_import'}],False),     # OPKC-curated own DOI
    ([{'record_id':'k','match_type':'related','link_confirmed':True}],False),                # confirmed link
    ([{'record_id':'k','match_type':'related','link_confirmed':False}],True),                # inferred, unconfirmed
    ([{'record_id':'k','match_type':'identifier','record_origin':'agent_recruit'}],True),    # agent-recruited rows
])
def test_dai_resting_on_curator_established_inclusion_skips_review(records,reviewed):
    from core.steps import gate
    state=_dai_state(records,[{'source_id':'publication','kb_record_id':'k','coverage':'all'}])
    reasons=gate(state,SimpleNamespace(kb_enabled=True))['review_reasons']
    assert bool(reasons)==reviewed
    if reviewed:
        assert any('DAI requires curator review' in str(r) for r in reasons)


def test_dai_with_any_unestablished_record_is_still_reviewed():
    from core.provenance import inclusion_established
    records=[{'record_id':'a','match_type':'identifier','record_origin':'opkc_import'},
             {'record_id':'b','match_type':'cohort'}]
    state=_dai_state(records,[{'kb_record_id':'a','coverage':'all'},{'kb_record_id':'b','coverage':'all'}])
    assert not inclusion_established(state['data_coverage'])
    assert not inclusion_established({**state['data_coverage'],'critic_confirmed':False,'matches':[{'kb_record_id':'a'}]})


def test_unresolved_origins_with_nothing_in_the_kb_are_no_overlap(tmp_path,monkeypatch):
    """A meta-analysis whose source trace was rejected, and a KB with nothing for the paper, its cohorts or the
    rejected candidate DOIs: coverage is a verified none (DE), not unresolved (DME)."""
    from config import Config
    from core.steps import init_state
    from core import steps
    from core.provenance import resolve_provenance
    from core.kb import lookup
    reused='We pooled published viral loads from non-human primate studies, see 10.1000/other.'
    paper={'id':'m','meta':{'doi':'10.1000/meta','title':'A meta-analysis'},'text':reused,'sections':{'Methods':reused}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,data_scope\nX,10.9/x,Unrelated,,1 measurement rows\n')
    queries=[]
    class Backend:
        def kb_lookup(self,query):queries.append(query);return lookup(kb,query)
    class LLM:
        def complete(self,role,*args,**kwargs):
            if role=='reader.provenance':return selected_trace({'origin':'reused','additional_data':'no','additions_evidence':[],
                'sources':[{'source_doi':'10.1000/other','dataset_id':'','cohort':'','scope':'NHP studies','contribution':'reused',
                            'source_call_ids':['src'],'evidence':[{'quote':reused}]}]},args[2])
            if role=='critic.provenance':return {'origin_confirmed':True,'additional_data_confirmed':True,'confirmed_source_ids':[],'reason':'unclear'}
            raise AssertionError(role)
    state=init_state('m');state.update(facts={k:{'value':v,'evidence':[{'quote':reused}]} for k,v in VALUES.items()},
        tool_log=[{'id':'src','tool':'verify_data_access','result':{'status':'verified'}}])
    coverage=resolve_provenance(state,SimpleNamespace(kb_enabled=True,llm=LLM(),cfg=Config(),tool_backend=Backend()))['data_coverage']
    assert '10.1000/other' in queries                                                 # rejected candidate looked up
    assert coverage['status']=='none' and coverage['verified'] and coverage['basis']=='no_kb_match'
    assert 'source_relationship_not_confirmed' in coverage['provenance_issues']
    assert derive_label(VALUES,FIELDS,coverage)[0]=='DE'


def selected_trace(raw, user):
    payload=json.loads(user);choices=payload['evidence_choices'];candidates=payload['source_candidates']
    def select(proof):
        return [next(k for k,v in choices.items() if v['quote']==e['quote']) for e in proof]
    return {'origin':raw['origin'],'origin_evidence_ids':select(raw['sources'][0]['evidence']),
        'additional_data':raw['additional_data'],'additions_evidence_ids':select(raw['additions_evidence']),
        'sources':[{**{k:s[k] for k in ('cohort','scope','contribution','source_call_ids')},
            'source_key':next(k for k,v in candidates.items() if v['source_doi']==s['source_doi']),
            'evidence_ids':select(s['evidence'])} for s in raw['sources']]}
