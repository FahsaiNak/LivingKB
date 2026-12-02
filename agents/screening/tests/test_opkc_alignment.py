"""OPKC field compatibility is separate from eligibility and access."""
import pytest
from core.schema import NECESSARY_FIELDS
from core.rules import derive_label

ESSENTIAL = {'Pathogen', 'TimeDays', 'Biomarker', 'BiomarkerQuantity', 'AssayType',
             'Units', 'DOI', 'IndivID', 'IndivSpecies'}
VALUES = dict(in_domain='yes', empirical='new_data', granularity='individual_longitudinal',
              data_exists='yes', access='public', kb_relation='new')


def test_essential_fields_use_opkc_columns_and_do_not_require_study_id():
    assert set(NECESSARY_FIELDS) == ESSENTIAL


@pytest.mark.parametrize('field', ['Biomarker', 'BiomarkerQuantity', 'DOI', 'IndivSpecies'])
def test_each_missing_essential_field_remains_dme(field):
    fields = {k: 'present' for k in ESSENTIAL}
    fields[field] = 'missing'
    assert derive_label(VALUES, fields)[0] == 'DME'


def test_assignable_individual_id_is_not_missing_but_species_cannot_be_assigned():
    from core.rules import assess_compatibility
    fields = {k: 'present' for k in ESSENTIAL}
    fields['IndivID'] = 'assignable'
    assert assess_compatibility(fields)['status'] == 'ready'
    assert assess_compatibility(fields)['assignable_fields'] == ['IndivID']
    assert derive_label(VALUES, fields)[0] == 'DE'
    fields['IndivSpecies'] = 'assignable'
    assert assess_compatibility(fields)['status'] == 'incomplete'


def test_compatibility_is_independent_of_scientific_exclusion_and_access():
    from core.rules import assess_eligibility, assess_compatibility
    fields = {k: 'present' for k in ESSENTIAL}
    assert assess_compatibility(fields)['status'] == 'ready'
    assert assess_eligibility({**VALUES, 'empirical': 'model_only'})['status'] == 'ineligible'
    assert derive_label({**VALUES, 'empirical': 'model_only'}, fields)[0] == 'MO'
    assert assess_eligibility(VALUES)['status'] == 'eligible'
    assert derive_label({**VALUES, 'access': 'on_request'}, fields)[0] == 'DE-NEA'


def test_literal_tool_quote_with_newline_and_quotes_is_valid():
    from core.inspection import field_evidence_ok
    quote = 'Measurements\nreported as "Ct" values'
    log = [{'id': 'reader-context-1', 'tool': 'read_required_context', 'result': {'quote': quote}}]
    assert field_evidence_ok([{'quote': quote, 'tool_call_id': 'reader-context-1'}], {'text': ''}, log)


@pytest.mark.parametrize('with_plan,expected', [(True, 'assignable'), (False, 'missing')])
def test_assignable_identity_requires_evidenced_plan(with_plan, expected):
    from types import SimpleNamespace
    from config import Config
    from core.inspection import reconcile_fields
    from core.steps import init_state
    quote = 'Each animal was identified by a unique ear tag (F01 to F12).'
    evidence = [{'quote': quote, 'section': 'Methods'}]
    class LLM:
        def complete(self, *args, **kwargs):
            return {'facts': {}, 'necessary': {k: 'assignable' if k == 'IndivID' else 'missing' for k in ESSENTIAL},
                    'necessary_evidence': {'IndivID': [{'evidence_id':'IndivID:0'}]},
                    'identifier_assignments': {'IndivID': {'basis': 'Map each distinct ear tag to a stable anonymized individual ID.',
                                                          'evidence': evidence}} if with_plan else {}}
    result = reconcile_fields(init_state('p1'), SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['necessary']['IndivID'] == expected


def test_field_compatibility_requires_biomarker_identity_as_well_as_quantity():
    from core.schema import owner_schema
    fields = owner_schema('reader')['properties']['necessary']['properties']
    assert 'Biomarker' in fields and 'BiomarkerQuantity' in fields
    assert 'assignable' in fields['IndivID']['enum']
    assert 'assignable' not in fields['IndivSpecies']['enum']
    assert 'StudyID' not in fields


def test_new_records_have_separate_checks_and_strict_opkc_fields(tmp_path):
    import copy
    import json
    from pathlib import Path
    import jsonschema
    from harness import run
    record = run('mock', ['p1'], quiet=True, out_dir=tmp_path)[0]
    schema = json.loads((Path(__file__).resolve().parents[2] / 'schemas/screening_record.schema.json').read_text())
    from core.vocabulary import VOCABULARY
    assert record['schema_version'] == record['schema_vocabulary']['version'] == VOCABULARY['version']
    assert set(record['necessary_fields']) == ESSENTIAL
    assert set(record['check_results']) == {'opkc_compatibility', 'screening_eligibility', 'database_coverage', 'access_policy'}
    assert record['check_results']['opkc_compatibility']['status'] == 'ready'
    assert record['check_results']['screening_eligibility']['status'] == 'eligible'
    assert record['check_results']['access_policy']['status'] == 'verified'
    jsonschema.validate(record, schema)
    for field in ('Biomarker', 'DOI', 'IndivID', 'IndivSpecies'):
        bad = copy.deepcopy(record);del bad['necessary_fields'][field]
        with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad, schema)
    for field in ('source_reviews','schema_vocabulary','review_status','inspection'):
        bad=copy.deepcopy(record);del bad[field]
        with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad,schema)
    bad=copy.deepcopy(record);bad['schema_vocabulary']['version']='0.0.0'
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad,schema)
    bad=copy.deepcopy(record)
    next(iter(bad['field_mappings'].values()))['vocabulary_version']='0.0.0'
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad,schema)
    for version in [f'1.{minor}' for minor in range(8)]:
        historical=copy.deepcopy(record);historical['schema_version']=version
        jsonschema.validate(historical,schema)
    bad = copy.deepcopy(record);bad['necessary_fields']['individual_id_and_species'] = 'present'
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad, schema)
    bad = copy.deepcopy(record);bad['necessary_fields']['IndivID'] = 'assignable'
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate(bad, schema)
    bad['identifier_assignments']['IndivID'] = {'basis': 'Use distinct ear tags.', 'evidence': [{'quote': 'Each animal was identified by a unique ear tag (F01 to F12).'}]}
    jsonschema.validate(bad, schema)


def test_verifier_does_not_accept_an_unsupported_assignment_plan():
    from types import SimpleNamespace
    from core.steps import init_state, verifier
    state = init_state('p1')
    state['necessary'] = {k: 'present' for k in ESSENTIAL}
    state['necessary']['IndivID'] = 'assignable'
    state['identifier_assignments'] = {'IndivID': {'basis': 'Invent IDs from row order.',
        'evidence': [{'quote': 'An invented statement not in this paper.'}]}}
    result = verifier(state, SimpleNamespace())
    assert result['check_results']['opkc_compatibility']['status'] == 'incomplete'
    assert 'IndivID' in result['check_results']['opkc_compatibility']['missing_fields']
    assert result['identifier_assignments'] == {}


def test_eligibility_check_reports_unsupported_scientific_facts_as_uncertain():
    from types import SimpleNamespace
    from core.schema import FACT_OWNER
    from core.steps import init_state, verifier
    state = init_state('p1')
    state['necessary'] = {k: 'present' for k in ESSENTIAL}
    state['facts'] = {k: {'value': v, 'owner': FACT_OWNER[k],
                         'evidence': [{'quote': 'Invented evidence absent from the paper.'}]} for k, v in VALUES.items()}
    result = verifier(state, SimpleNamespace())
    assert result['check_results']['screening_eligibility']['status'] == 'uncertain'
