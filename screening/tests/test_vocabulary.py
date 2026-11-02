import pytest
from core.paper import load_paper
from core.tools import ToolBox, valid_tool_ref


def test_opkc_vocabulary_has_evidence_requirements_and_ambiguous_aliases():
    from core.vocabulary import VOCABULARY, guidance
    fields=VOCABULARY['fields']
    assert len(fields)==9 and 'Code' in fields['IndivID']['aliases']
    assert 'DOI' in fields['TimeDays']['aliases']
    assert 'day of illness' in guidance(['DOI','TimeDays']).lower()
    assert all(v['definition'] and v['evidence_required'] and v['counterexamples'] for v in fields.values())


def test_vocabulary_is_guidance_not_data_evidence():
    box=ToolBox(load_paper('p1'),'reader',0)
    call=box.call('schema_vocabulary',{'fields':['IndivID']})
    assert 'error' not in call['result']
    assert not valid_tool_ref(call['id'],box.calls)


def test_only_evidenced_fields_become_versioned_mappings():
    from core.vocabulary import accepted_mappings
    fields={'IndivID':'present','TimeDays':'missing'}
    ev={'IndivID':[{'quote':'Code','tool_call_id':'source-1'}]}
    log=[{'id':'source-1','tool':'verify_data_access','result':{'columns':{'individual_id':'Code'},'preview':[['Code'],['P1']]}}]
    mapped=accepted_mappings(fields,ev,{'text':''},log)
    assert set(mapped)=={'IndivID'} and mapped['IndivID']['source_columns']==[{'tool_call_id':'source-1','column':'Code'}]
    assert accepted_mappings(fields,{'IndivID':[{'quote':'Ind','tool_call_id':'source-1'}]},{'text':''},log)=={}
