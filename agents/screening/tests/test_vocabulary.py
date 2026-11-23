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


def test_day_of_illness_header_is_not_publication_doi_evidence():
    from core.vocabulary import field_mapping_ok
    paper={'text':'The DOI column records day of illness.','meta':{'doi':'10.1000/source'}}
    log=[{'id':'table-1','tool':'verify_data_access','result':{'columns':{'time':'DOI'},'preview':[['Code','DOI','vir']]}}]
    assert not field_mapping_ok('DOI',[{'quote':'DOI','tool_call_id':'table-1'}],paper,log)
    log.append({'id':'metadata-1','tool':'read_required_context','result':{'paper':{'doi':'10.1000/source'}}})
    assert field_mapping_ok('DOI',[{'quote':'10.1000/source','tool_call_id':'metadata-1'}],paper,log)


def test_publication_doi_evidence_cannot_match_only_a_prefix():
    from core.vocabulary import field_mapping_ok
    paper={'text':'Publication DOI: 10.1000/a12','meta':{'doi':'10.1000/a1'}}
    assert not field_mapping_ok('DOI',[{'quote':paper['text']}],paper,[])


def test_publication_doi_accepts_equivalent_typographic_hyphen():
    from core.vocabulary import field_mapping_ok
    quote='Publication DOI: 10.1000/source\u2011paper'
    paper={'text':quote,'meta':{'doi':'10.1000/source-paper'}}
    assert field_mapping_ok('DOI',[{'quote':quote}],paper,[])


def test_screening_uses_the_shared_schema_and_keeps_only_essential_fields():
    import json
    from pathlib import Path
    from core.vocabulary import SCHEMA_PATH, VOCABULARY
    from core.schema import NECESSARY_FIELDS
    shared = Path(__file__).resolve().parents[3] / 'KB/opkc/schema.json'
    assert SCHEMA_PATH == shared
    schema = json.loads(shared.read_text())
    essential = {k: v for k, v in schema['fields'].items() if v['tier'] == 'essential'}
    assert VOCABULARY['fields'] == essential
    assert set(NECESSARY_FIELDS) == set(essential)
    assert 'IndivID' in essential and 'GlobalIndivID' not in essential
