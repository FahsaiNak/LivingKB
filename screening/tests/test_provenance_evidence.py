from core.paper import load_paper
from core.tools import ToolBox


def test_provenance_choices_attach_the_real_context_reference():
    from core.provenance import provenance_choices,expand_trace
    paper=load_paper('p1');call=ToolBox(paper,'reader','trace').call('read_data_provenance_context',{})
    choices,candidates=provenance_choices(paper,call,[])
    assert candidates['current']['source_doi']==paper['meta']['doi']
    eid=next(iter(choices))
    result=expand_trace({'origin':'primary','origin_evidence_ids':[eid],'additional_data':'unknown','additions_evidence_ids':[],
       'sources':[{'source_key':'current','cohort':'','scope':'Current-study observations','contribution':'original','source_call_ids':[],'evidence_ids':[eid]}]},choices,candidates)
    assert result['sources'][0]['evidence'][0]['tool_call_id']==call['id']
    assert result['sources'][0]['evidence'][0]['quote']==choices[eid]['quote']


def test_invented_evidence_id_is_retained_as_a_specific_rejection():
    from core.provenance import expand_trace,validate_sources
    paper=load_paper('p1')
    out=expand_trace({'origin':'primary','origin_evidence_ids':[],'additional_data':'unknown','additions_evidence_ids':[],
       'sources':[{'source_key':'invented','cohort':'','scope':'Observations','contribution':'original','source_call_ids':[],'evidence_ids':['fake']} ]},{},{})
    result=validate_sources(out,paper,[])
    assert result['rejected_candidates'] and not result['sources']
    assert 'unknown_source_key' in result['rejected_candidates'][0]['reasons']
    assert 'unknown_evidence_id' in result['rejected_candidates'][0]['reasons']


def test_citation_retrieval_handles_parentheses_and_inline_numbers():
    for citation in ('(19)','[19]','study.19'):
        body=f'We used data from the previous study {citation}.'
        reference='19. Original investigators. Longitudinal data. 10.1000/original.'
        paper={'id':'p','meta':{'doi':'10.1000/current','title':'Study'},'text':body+'\n'+reference,
               'sections':{'Methods':body,'References':reference}}
        result=ToolBox(paper,'reader',0).call('read_data_provenance_context',{})['result']
        assert reference in result['source_references']


def test_unrelated_real_quote_cannot_establish_no_additions_or_source_relationship(monkeypatch):
    from types import SimpleNamespace
    from config import Config
    from core import steps
    from core.steps import init_state
    from core.provenance import resolve_provenance
    quote='We established and validated two independent assays.'
    paper={'id':'p','meta':{'doi':'10.1000/current','title':'Primary study'},'text':quote,
           'sections':{'Methods':quote}}
    monkeypatch.setattr(steps,'_paper',lambda *a:paper)
    class LLM:
        def complete(self,role,pid,system,user,schema,**kwargs):
            if role=='reader.provenance':return {'origin':'reused','origin_evidence_ids':['e0'],
                'additional_data':'no','additions_evidence_ids':['e0'],'sources':[{'source_key':'current','cohort':'',
                'scope':'No additional observations','contribution':'reused','source_call_ids':[],'evidence_ids':['e0']}]}
            assert role=='critic.provenance'
            return {'origin_confirmed':False,'additional_data_confirmed':False,'confirmed_source_ids':[],
                    'reason':'Assay development does not establish observation reuse or absence of additions.'}
    state=init_state('p');state['facts']={'empirical':{'value':'reuses_others','evidence':[]}}
    result=resolve_provenance(state,SimpleNamespace(cfg=Config(),llm=LLM()))
    assert not result['data_provenance']['sources']
    assert result['data_provenance']['additional_data']=='unknown'
    assert result['data_provenance']['rejected_candidates'][0]['reasons']==['source_relationship_not_confirmed']
    assert result['data_coverage']['status']=='not_assessed'


def test_study_name_column_is_not_an_individual_identifier():
    from core.data_access import verify_table
    result=verify_table([['original_study','day','viral_load'],['ranawaka',0,8.0],['ranawaka',1,7.0]],{},
        {'individual_id':'original_study','time':'day','measurement':'viral_load'},'read_csv')
    assert result['status']=='unverified' and 'study' in result['reason']


def test_provenance_doi_candidates_preserve_balanced_parentheses():
    doi='10.1016/s2213-2600(22)00226-0'
    paper={'id':'p','meta':{'doi':'10.1000/current','title':'Study'},'text':f'Original study ({doi}).',
           'sections':{'Methods':f'We used data from ({doi}).'}}
    result=ToolBox(paper,'reader',0).call('read_data_provenance_context',{})['result']
    assert doi in result['candidate_dois']


def test_descriptive_provenance_json_failure_is_recorded_without_inventing_evidence():
    from types import SimpleNamespace
    from config import Config
    from core.llm import LLMError,LLMBackendError
    from core.steps import init_state
    from core.provenance import resolve_provenance
    import pytest
    class LLM:
        error=LLMError
        def complete(self,*args,**kwargs):raise self.error('Invalid response')
    llm=LLM();state=init_state('p1');state['facts']={'empirical':{'value':'reuses_others'}}
    ctx=SimpleNamespace(cfg=Config(),llm=llm)
    result=resolve_provenance(state,ctx)
    assert result['data_provenance']['issues']==['provenance_response_invalid']
    assert result['data_coverage']['kb_check']=='skipped'
    llm.error=LLMBackendError
    with pytest.raises(LLMBackendError):resolve_provenance(state,ctx)
