"""Cross-paper scientific regressions, independent of model self-approval."""
import copy
import hashlib

import pytest

from agent import planning
from agent.extraction import extract
from agent.ingestion_models import ExtractionPlan
from test_extraction import extraction_case, PAPER
from test_ingestion_flow import ingestion_flow


def replace_table(case, raw):
    root, bundle, values, record = case
    (root/'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = values['artifact_sha256'] = hashlib.sha256(raw).hexdigest()


def test_hakki_raw_copy_cannot_be_labelled_ct(extraction_case):
    root, bundle, values, record = extraction_case
    replace_table(extraction_case, b'id,hours,copy\na,0,1000\na,24,10000\n')
    bundle['artifacts'][0]['source']['columns']['measurement'] = 'copy'
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['BiomarkerQuantity']['column'] = 'copy'
    paper = PAPER + ' The cycle threshold (Ct) values were converted to genome copies.'
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    values['fields']['Units'] = {'value': 'Ct', 'quote': paper}
    with pytest.raises(ValueError, match='Units|copies'):
        extract(ExtractionPlan(**values), bundle, root, paper, record, [])


def test_hakki_peak_column_cannot_take_first_positive_anchor(extraction_case):
    root, bundle, values, record = extraction_case
    replace_table(extraction_case, b'id,days_since_peak,load\na,-2,12\na,0,15\n')
    bundle['artifacts'][0]['source']['columns']['time'] = 'days_since_peak'
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['TimeDays']['column'] = 'days_since_peak'
    paper = PAPER + ' Time was measured in days since first positive PCR.'
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    values.update(time_unit='days',time_anchor='first positive PCR',time_quote='Time was measured in days since first positive PCR.')
    with pytest.raises(ValueError, match='time_anchor|peak'):
        extract(ExtractionPlan(**values), bundle, root, paper, record, [])


def test_other_study_specimen_quote_does_not_support_this_source(extraction_case):
    root, bundle, values, record = extraction_case
    paper = PAPER + ' One previous study measured saliva in a separate cohort.'
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    values['fields']['SampleSource'] = {'value':'saliva','quote':'One previous study measured saliva in a separate cohort.'}
    with pytest.raises(ValueError, match='SampleSource|background|cohort'):
        extract(ExtractionPlan(**values), bundle, root, paper, record, [])


def test_cow_identifier_does_not_support_human_host_from_risk_passage(extraction_case):
    root, bundle, values, record = extraction_case
    replace_table(extraction_case,b'COW_ID,hours,load\n4,0,12\n4,24,15\n')
    bundle['artifacts'][0]['source']['columns']['individual_id']='COW_ID'
    record['data_access']['sources'][0]=copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['IndivID']['column']='COW_ID'
    paper=PAPER+' Human-to-human transmission may cause a future pandemic.'
    bundle['paper']['sha256']=hashlib.sha256(paper.encode()).hexdigest()
    values['fields']['IndivSpecies']={'value':'Human','quote':'Human-to-human transmission may cause a future pandemic.'}
    with pytest.raises(ValueError,match='IndivSpecies|host|cohort'):
        extract(ExtractionPlan(**values),bundle,root,paper,record,[])


def test_global_dictionary_does_not_remove_supported_new_source_constants(extraction_case):
    from agent.ingestion_models import ConstantChoice
    case=extraction_case
    context=planning.build_context({'handoff':case[1],'screening':case[3],'paper_text':PAPER})
    schema=planning.decision_schema(context)
    # Even if a dictionary match exists elsewhere, a new supported literal value
    # must remain representable, with evidence validation before extraction.
    field=schema.model_fields['decision'].annotation.__args__[0].model_fields['semantic_fields'].annotation
    assert 'ConstantChoice' in str(field.model_fields['Units'].annotation)


def test_header_time_evidence_preserves_peak_basis(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,days_since_peak,load\na,-2,12\na,0,15\n')
    bundle['artifacts'][0]['source']['columns']['time']='days_since_peak'
    record['data_access']['sources'][0]=copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['TimeDays']['column']='days_since_peak'
    values.update(time_unit='days',time_anchor='peak',time_quote='days_since_peak',time_quote_source='table_header')
    result=extract(ExtractionPlan(**values),bundle,root,PAPER,record,[])
    assert [r['TimeDays'] for r in result['rows']]==['-2','0']
    assert result['provenance'][0]['TimeDays']['time_quote_source']=='table_header'


def test_explicit_log10_preserves_raw_values_and_checks_domain(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,hours,load\na,0,100\na,24,1000\n')
    paper=PAPER+' Report log10(copies/mL) by log10 transformation of positive source measurements.'
    bundle['paper']['sha256']=hashlib.sha256(paper.encode()).hexdigest()
    values['fields']['BiomarkerQuantity'].update(transform='log10',quote=paper)
    values['fields']['Units']={'value':'log10(copies/mL)','quote':paper}
    result=extract(ExtractionPlan(**values),bundle,root,paper,record,[])
    assert [r['BiomarkerQuantity'] for r in result['rows']]==['2','3']
    assert result['provenance'][0]['BiomarkerQuantity']['raw_value']=='100'
    assert result['provenance'][0]['BiomarkerQuantity']['transform']=='log10'
    replace_table(extraction_case,b'id,hours,load\na,0,0\n')
    with pytest.raises(ValueError,match='positive|log10|censor'):
        extract(ExtractionPlan(**values),bundle,root,paper,record,[])


def test_iso_date_alignment_has_explicit_per_individual_fallback(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,date,onset,load\na,2026-01-04,2026-01-02,12\na,2026-01-05,,15\nb,2026-02-03,,22\nb,2026-02-05,,25\n')
    bundle['artifacts'][0]['source']['columns']['time']='date'
    record['data_access']['sources'][0]=copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['TimeDays']['column']='date'
    paper=PAPER+' Time is measured in days since symptom onset or the first sample when onset is unknown.'
    bundle['paper']['sha256']=hashlib.sha256(paper.encode()).hexdigest()
    values.update(time_unit='days',time_anchor='symptom onset',time_quote=paper,
                  time_origin_column='onset',time_origin_fallback='first_sample')
    result=extract(ExtractionPlan(**values),bundle,root,paper,record,[])
    assert [r['TimeDays'] for r in result['rows']]==['2','3','0','2']
    assert result['provenance'][2]['TimeDays']['reference_date']=='2026-02-03'
    assert result['provenance'][2]['TimeDays']['reference_basis']=='first_sample'


def test_global_source_evidence_cannot_cross_measurement_mapping(extraction_case):
    from test_real_paper_repairs import decision
    case=extraction_case
    other=copy.deepcopy(case[1]['artifacts'][0]);other['source']['columns']['measurement']='hours'
    case[1]['artifacts'].append(other)
    known=planning.build_context({'handoff':case[1],'screening':case[3],'paper_text':PAPER})
    draft=decision(case[2]).model_dump();draft['decision']['source_index']=1
    draft['decision']['semantic_fields']['Biomarker']={'kind':'evidence','evidence_index':0}
    from agent.ingestion_models import TableDecision
    with pytest.raises(ValueError,match='another source'):
        planning.assemble(TableDecision.model_validate(draft),known)


def test_numeric_quantity_affine_conversion_preserves_declared_formula(extraction_case):
    root,bundle,values,record=extraction_case
    paper=PAPER+' Calibration: transformed copies/mL = 2 * source copies/mL + 1.'
    bundle['paper']['sha256']=hashlib.sha256(paper.encode()).hexdigest()
    values['fields']['BiomarkerQuantity'].update(scale='2',offset='1',quote=paper)
    result=extract(ExtractionPlan(**values),bundle,root,paper,record,[])
    assert result['rows'][0]['BiomarkerQuantity']=='25'


def test_episode_column_cannot_be_silently_dropped(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,hours,load,InfectionEvent\na,0,12,1\na,24,15,1\n')
    with pytest.raises(ValueError,match='retain the episode mapping'):
        extract(ExtractionPlan(**values),bundle,root,PAPER,record,[])


def test_mixed_specimens_cannot_take_one_constant(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,hours,load,sample_type\na,0,12,nasal\na,24,15,saliva\n')
    with pytest.raises(ValueError,match='varies by row'):
        extract(ExtractionPlan(**values),bundle,root,PAPER,record,[])


def test_assay_evidence_for_nasal_measurements_cannot_label_saliva(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,hours,Saliva_Ct\na,0,12\na,24,15\n')
    bundle['artifacts'][0]['source']['columns']['measurement']='Saliva_Ct'
    record['data_access']['sources'][0]=copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['BiomarkerQuantity']['column']='Saliva_Ct'
    values['fields']['SampleSource']={'value':'saliva','quote':'Saliva was collected from each participant.'}
    values['fields']['AssayType']={'value':'Nasal swab RT-qPCR','quote':'Nasal swab RT-qPCR was performed.'}
    paper=PAPER+' Saliva was collected from each participant. Nasal swab RT-qPCR was performed.'
    bundle['paper']['sha256']=hashlib.sha256(paper.encode()).hexdigest()
    with pytest.raises(ValueError,match='AssayType|specimen'):
        extract(ExtractionPlan(**values),bundle,root,paper,record,[])


def test_row_id_is_not_automatically_a_sample_id(extraction_case):
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,hours,load,RowID\na,0,12,1\na,0,15,2\n')
    values['fields']['SampleID']={'column':'RowID'}
    with pytest.raises(ValueError,match='physical sample|identity evidence'):
        extract(ExtractionPlan(**values),bundle,root,PAPER,record,[])


def test_figure_only_handoff_queues_work_without_model_calls(ingestion_flow):
    import json
    flow=ingestion_flow
    payload=json.loads((flow.root/'record.json').read_text())
    payload['handoff']['artifacts']=[]
    source=payload['record']['data_access']['sources'][0]
    source.update(extraction_method='digitize_figure',method_status='visually_verified',
                  verification_scope='figure_image',visual_inspection={'status':'verified'})
    (flow.root/'record.json').write_text(json.dumps(payload))
    agent,proposer=flow.install([])
    result=flow.rm.run_screened(flow.root,'record.json')
    assert result['status']=='needs_digitization'
    assert not agent.seen and not proposer.prompts and result['application_plan'] is None


def test_visual_verification_claim_requires_retained_verification_metadata():
    import json
    from pathlib import Path
    from agent.intake import _record_schema_problem
    record=json.loads((Path(__file__).parent/'fixtures/screening_outputs/10_1038_s41564_022_01105_z.json').read_text())['record']
    source=record['data_access']['sources'][0]
    source.update(extraction_method='digitize_figure',method_status='visually_verified',verification_scope='figure_image')
    source.pop('visual_inspection',None)
    assert _record_schema_problem(record)
    source['visual_inspection']={'status':'verified'}
    assert _record_schema_problem(record) is None


def test_current_bound_decision_materializes_a_scoped_contract(extraction_case):
    from test_real_paper_repairs import decision
    root,bundle,values,record=extraction_case
    known=planning.build_context({'handoff':bundle,'screening':record,'paper_text':PAPER})
    draft=decision(values).model_dump()
    draft['decision'].update(cohort='Test2026 ferret cohort',cohort_quote=PAPER,
        source_origin='primary',source_doi='10.1234/test',raw_units='copies/mL',raw_scale='linear',time_evidence_index=0)
    for name,binding in draft['decision']['semantic_fields'].items():binding['evidence_scope']='current_cohort'
    draft['decision']['semantic_fields']['SampleSource']={'kind':'constant',**values['fields']['SampleSource'],'evidence_scope':'current_cohort'}
    model=planning.decision_schema(known).model_validate(draft)
    proposal=planning.assemble(model,known);proposal,errors=planning.prefill(proposal,known)
    assert not errors and proposal.extraction_plan.source_context is not None
    result=extract(proposal.extraction_plan,bundle,root,PAPER,record,[])
    assert result['report']['source_readiness']['status']=='ready' and len(result['rows'])==4
    record['paper']['doi']='10.1234/another-publication'
    with pytest.raises(ValueError,match='primary source publication'):
        extract(proposal.extraction_plan,bundle,root,PAPER,record,[])


def test_optional_metadata_rejects_invented_headers_and_semantic_overrides(extraction_case):
    from pydantic import ValidationError,TypeAdapter
    known=planning.build_context({'handoff':extraction_case[1],
        'screening':extraction_case[3],'paper_text':PAPER,
        'paper_path':str(extraction_case[0]/'record.json')})
    table=planning.decision_schema(known).model_fields['decision'].annotation.__args__[0]
    metadata=TypeAdapter(table.model_fields['optional_fields'].annotation)
    with pytest.raises(ValidationError):
        metadata.validate_python({'SampleMethod':{'kind':'column','column':'a paper sentence'}})
    with pytest.raises(ValidationError):
        metadata.validate_python({'SampleSource':{'kind':'column','column':'id'}})
    with pytest.raises(ValidationError):
        metadata.validate_python({'SampleMethod':{'kind':'column','column':'id','value':'nasal'}})
    with pytest.raises(ValidationError):
        metadata.validate_python({'SampleID':{'kind':'column','column':'id'}})
    with pytest.raises(ValidationError):
        metadata.validate_python({'LOD_min':{'kind':'column','column':'hours'}})
    assert metadata.validate_python({}).model_dump(exclude_none=True)=={}


def test_bound_decision_retains_real_sample_and_episode_columns(extraction_case):
    from pydantic import TypeAdapter
    root,bundle,values,record=extraction_case
    replace_table(extraction_case,b'id,hours,load,SampleID,InfectionEvent\na,0,12,s1,e1\na,24,15,s2,e1\n')
    known=planning.build_context({'handoff':bundle,'screening':record,'paper_text':PAPER,
                                  'paper_path':str(root/'record.json')})
    table=planning.decision_schema(known).model_fields['decision'].annotation.__args__[0]
    metadata=TypeAdapter(table.model_fields['optional_fields'].annotation)
    mapped=metadata.validate_python({'SampleID':{'kind':'column','column':'SampleID'},
        'InfectionID':{'kind':'column','column':'InfectionEvent'}})
    assert mapped.SampleID.column=='SampleID' and mapped.InfectionID.column=='InfectionEvent'


def test_malformed_model_output_exhausts_repairs_without_graph_crash(ingestion_flow,monkeypatch):
    from langchain_core.exceptions import OutputParserException
    class Malformed:
        def invoke(self,prompt):
            raise OutputParserException('optional_fields.SampleID: choose one column or constant')
    flow=ingestion_flow
    monkeypatch.setattr(flow.mg,'table_llm',Malformed())
    result=flow.rm.run_screened(flow.root,'record.json')
    assert result['status']=='failed' and result['attempt']==3
    assert result['recovery_tasks'] and not result.get('application_plan')


def test_verifier_approval_with_errors_cannot_reach_human_approval(ingestion_flow,monkeypatch):
    from agent.models import VerificationResult
    flow=ingestion_flow
    monkeypatch.setattr(flow.mg,'verify_proposal',lambda **kw:
        VerificationResult(approved=True,summary='Contradictory review',errors=['Wrong specimen']))
    result=flow.rm.run_screened(flow.root,'record.json')
    assert result['status']=='failed' and not result.get('__interrupt__')
    assert 'Wrong specimen' in result['failure']
    assert any('approval with errors' in issue for issue in result['failure'])
