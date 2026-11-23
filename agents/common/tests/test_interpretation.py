from agents.common.interpretation import assess

PAPER = ('This cohort measured Influenza in Ferret nasal samples with RT-PCR. '
         'Viral load in copies/mL was sampled in hours since infection.')


def context():
    return {'cohort':'Ferret infection cohort','cohort_quote':PAPER,'origin':'primary',
            'source_doi':'10.1234/test','raw_scale':'linear','raw_units':'copies/mL','time_unit':'hours',
            'time_anchor':'infection','time_quote':PAPER,'issues':[],
            'bindings':{k:{'value':v,'quote':PAPER,'scope':'current_cohort'} for k,v in {
                'Pathogen':'Influenza','IndivSpecies':'Ferret','AssayType':'RT-PCR',
                'Biomarker':'Viral load','Units':'copies/mL','SampleSource':'nasal'}.items()}}


def test_readiness_is_separate_from_source_eligibility():
    source={'columns':{'individual_id':'id','time':'hours','measurement':'load'}}
    assert assess(context(),source,PAPER)['status']=='ready'
    assert assess({},source,PAPER)['status']=='needs_mapping'


def test_background_scope_cannot_make_a_contract_ready():
    c=context();c['bindings']['SampleSource']['scope']='background'
    assert assess(c,{},PAPER)['status']=='needs_mapping'


def test_verified_figure_still_needs_digitization():
    assert assess(context(),{'extraction_method':'digitize_figure'},PAPER)['status']=='needs_digitization'


def test_reused_cohort_needs_underlying_publication():
    c=context();c['origin']='reused';c['source_doi']=''
    assert assess(c,{},PAPER)['status']=='needs_mapping'


def test_emitted_record_schema_uses_the_shared_interpretation_contract():
    import json
    from pathlib import Path
    from agents.common.interpretation import CONTEXT_SCHEMA
    root=Path(__file__).resolve().parents[3]
    schema=json.loads((root/'agents/schemas/screening_record.schema.json').read_text())
    assert schema['$defs']['source_extraction_context']['anyOf'][0]==CONTEXT_SCHEMA


def test_value_echoing_its_column_is_a_column_binding():
    from agents.common.interpretation import normalize_bindings
    c=context();c['bindings']['IndivID']={'value':'PersonID','column':'PersonID','quote':'PersonID','scope':'selected_source'}
    issues=assess(c,{},PAPER)['issues']
    assert not any('is valid under each of' in i for i in issues)
    assert normalize_bindings(c)['bindings']['IndivID']=={'column':'PersonID','quote':'PersonID','scope':'selected_source'}
    assert 'value' in c['bindings']['IndivID']   # the caller's context is not mutated


def test_value_differing_from_its_column_stays_ambiguous():
    c=context();c['bindings']['IndivID']={'value':'P01','column':'PersonID','quote':'PersonID','scope':'selected_source'}
    result=assess(c,{},PAPER)
    assert result['status']=='needs_mapping'
    assert any('is valid under each of' in i for i in result['issues'])
