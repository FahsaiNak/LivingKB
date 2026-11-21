"""Recovery uses the existing owners and replan budget, including Critic gaps."""
from types import SimpleNamespace
from config import Config
from core.steps import init_state, after_verifier, planner


def test_unresolved_critic_fact_uses_remaining_replan_budget():
    state=init_state('p1');state.update(inspection={'status':'complete'},unresolved=['granularity'],debate_round=3)
    assert after_verifier(state,Config())=='planner'
    state['replans']=Config().max_replans
    assert after_verifier(state,Config())=='gate'


def test_planner_passes_exact_critic_gap_to_owner_and_resets_review_cycle():
    state=init_state('p1');state.update(owners_ran=1,inspection={'status':'complete'},unresolved=['granularity'],debate_round=3,
        debate=[{'cycle':0,'round':2,'critic':[{'fact':'granularity','argument':'Patient versus study ID is unresolved.'}]}])
    class LLM:
        def complete(self,role,pid,system,user,schema,**kwargs):
            assert 'Patient versus study ID is unresolved.' in user
            assert 'search_paper' in user
            return {'study_type':'animal','focus':'Inspect individual linkage.','reflection':'Read the identification methods.'}
    update=planner(state,SimpleNamespace(cfg=Config(),llm=LLM()))
    assert update['owners_to_run']==['reader']
    assert 'unresolved' not in update and update['critic_agreed'] is None
    assert update['replans']==1
    assert update['recovery']['attempts'][0]['requests'][0]['target']=='granularity'


def test_no_new_evidence_stops_even_when_context_counter_claims_progress():
    from core.recovery import evidence_signature
    state=init_state('p1');state.update(replans=1,missing_fields=['Units'],inspection={'status':'complete'},
        reconciliation={'new_context_hits':3})
    state['recovery']={'attempts':[{'cycle':1,'evidence_before':evidence_signature(state),'requests':[]}]}
    assert after_verifier(state,Config())=='gate'


def test_new_owner_tool_evidence_allows_retry_without_new_structural_preview():
    from core.recovery import evidence_signature
    state=init_state('p1');state.update(replans=1,missing_fields=['Units'],
        inspection={'status':'complete','last_replan':1,'last_new_previews':0},reconciliation={'new_context_hits':0})
    state['recovery']={'attempts':[{'cycle':1,'evidence_before':evidence_signature(state),'requests':[]}]}
    state['tool_log']=[{'id':'reader-1-1','tool':'read_section','args':{'name':'Methods'},'result':'Reported as copies/mL.'}]
    assert after_verifier(state,Config())=='planner'


def test_repeated_tool_payload_with_new_call_id_is_not_new_evidence():
    from core.recovery import evidence_signature
    state=init_state('p1')
    call={'id':'reader-0-1','tool':'read_section','args':{'name':'Methods'},'result':'Reported as copies/mL.'}
    state['tool_log']=[call];before=evidence_signature(state)
    state['tool_log'].append({**call,'id':'reader-1-1'})
    assert evidence_signature(state)==before
    state['tool_log'].append({'id':'reader-1-2','tool':'read_section','result':{'error':'Unavailable'}})
    assert evidence_signature(state)==before


def test_critic_gap_cannot_disappear_when_retry_finds_no_new_evidence():
    state=init_state('p1');state.update(owners_ran=1,inspection={'status':'complete'},unresolved=['granularity'],
        label='DE',rule='Public data',deciding=[],debate_round=3)
    class LLM:
        def complete(self,*args,**kw):return {'study_type':'animal','focus':'Check identity.','reflection':'Read methods.'}
    ctx=SimpleNamespace(cfg=Config(),llm=LLM())
    state.update(planner(state,ctx))
    assert after_verifier(state,ctx.cfg)=='gate'
    assert state['unresolved']==['granularity']
    from core.steps import gate,finalize
    state.update(gate(state,ctx))
    assert finalize(state,ctx)['record']['final_label'] is None


def test_existing_graph_recovers_critic_gap_then_requires_fresh_critic_review():
    from copy import deepcopy
    from core.llm import MockLLM
    from screener_graph import screen_paper
    class LLM(MockLLM):
        critics=0
        recovery_tool_used=False
        def complete(self,role,pid,*args,**kwargs):
            if role=='planner':
                return {'study_type':'animal','focus':'Resolve the identified fact with a targeted source read.',
                        'reflection':'Inspect individual linkage.'}
            if role=='critic':
                self.critics+=1
                if self.critics==1:
                    return {'verdicts':[{'fact':'data_exists','position':'challenge','proposed_value':'no',
                        'argument':'Verify the public file location for the individual observations.',
                        'evidence':[{'quote':'Fabricated sentence not present in the source.'}]}]}
                return {'verdicts':[]}
            if role=='locator.step' and self.critics:
                assert 'TARGETED RECOVERY' in args[1] and 'public file location' in args[1]
                if not self.recovery_tool_used:
                    self.recovery_tool_used=True
                    return {'action':'read_section','args':{'name':'Data availability'}}
                return {'action':'finish','args':{}}
            if role in {'reader.reconcile','locator.final'}:
                return deepcopy(self.script[pid][role][0])
            return super().complete(role,pid,*args,**kwargs)
    cfg=Config();llm=LLM(cfg)
    record=screen_paper('p1',SimpleNamespace(cfg=cfg,llm=llm))
    assert llm.recovery_tool_used and llm.critics==2
    assert record['final_label']=='DE'
    assert record['path']['replans']==1
    assert len(record['recovery']['attempts'])==1
    assert record['recovery']['stop_reason']=='no_remaining_targeted_gap'
    assert any(c['tool']=='read_section' and c['args'].get('name')=='Data availability' for c in record['tool_log'])
    assert [d['cycle'] for d in record['path']['debate'] if d['round']==0]==[0,1]


def test_last_allowed_replan_still_gets_critic_review_of_new_evidence():
    from core.recovery import evidence_signature
    state=init_state('p1');state.update(replans=Config().max_replans,inspection={'status':'complete'},
        unresolved=['granularity'],deciding=['granularity'],debate_round=0)
    state['recovery']={'attempts':[{'cycle':state['replans'],'evidence_before':evidence_signature(state),'requests':[]}]}
    state['tool_log']=[{'id':'reader-2-1','tool':'read_section','args':{'name':'Methods'},'result':'Each animal has a unique ear tag.'}]
    assert after_verifier(state,Config())=='critic'


def test_defense_tool_citations_are_unique_across_recovery_cycles():
    from core.steps import defend
    state=init_state('p1');state.update(challenges={'granularity':{}},
        facts={'granularity':{'value':'individual_longitudinal','evidence':[]}})
    class LLM:
        def complete(self,role,pid,system,user,schema,**kw):
            if role.endswith('.step'):
                return {'action':'finish','args':{}} if 'Transcript so far:' in user else {'action':'read_section','args':{'name':'Methods'}}
            return {'responses':[]}
    ctx=SimpleNamespace(cfg=Config(),llm=LLM())
    first=defend(state,ctx,'reader');state['replans']=1
    second=defend(state,ctx,'reader')
    assert first['tool_log'] and second['tool_log']
    assert not {c['id'] for c in first['tool_log']} & {c['id'] for c in second['tool_log']}
