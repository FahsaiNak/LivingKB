"""Regressions isolated from the Ke2022 evaluation; no inference or KB writes."""
import copy
import hashlib

import pytest

from agent import planning
from agent.extraction import extract
from agent.ingestion_models import ExtractionPlan, TableDecision
from test_extraction import extraction_case, PAPER


def decision(values):
    names = {'Pathogen', 'IndivSpecies', 'AssayType', 'Biomarker', 'Units'}
    return TableDecision.model_validate({'decision': {
        'action': 'recruit', 'source_index': 0, 'study_id': '10.1234/test',
        'semantic_fields': {k: {'kind': 'constant', **v} for k, v in values['fields'].items() if k in names},
        'time_unit': 'hours', 'time_anchor': 'infection', 'time_quote': PAPER,
        'reasoning_summary': 'New source observations', 'confidence': .9}})


def context(case):
    return planning.build_context({'handoff': case[1], 'screening': case[3], 'paper_text': PAPER})


def test_selected_mapping_survives_same_hash_different_measurements(extraction_case):
    root, bundle, values, record = extraction_case
    other = copy.deepcopy(bundle['artifacts'][0])
    other['source']['columns']['measurement'] = 'hours'
    bundle['artifacts'].append(other)
    record['data_access']['sources'].append(copy.deepcopy(other['source']))
    known = context(extraction_case)
    proposal = planning.assemble(decision(values), known)
    proposal, errors = planning.prefill(proposal, known)
    assert not errors
    assert proposal.extraction_plan.source_mapping_id == known['sources'][0]['source_mapping_id']
    result = extract(proposal.extraction_plan, bundle, root, PAPER, record, [])
    assert [r['BiomarkerQuantity'] for r in result['rows']] == ['12', '15', '22', '25']


def test_equivalent_urls_do_not_change_mapping_identity(extraction_case):
    duplicate = copy.deepcopy(extraction_case[1]['artifacts'][0])
    duplicate['source']['location']['url'] = 'https://publisher.example/another-link'
    duplicate['source']['location']['local_path'] = '/different/machine/data.csv'
    extraction_case[1]['artifacts'].append(duplicate)
    assert len(context(extraction_case)['sources']) == 1
    assert len(extract(ExtractionPlan(**extraction_case[2]), extraction_case[1], extraction_case[0], PAPER, extraction_case[3], [])['rows']) == 4


def test_invalid_model_namespace_is_replaced_with_stable_code_namespace(extraction_case):
    known = context(extraction_case)
    proposal = planning.assemble(decision(extraction_case[2]), known)
    assert proposal.study_id == known['metadata']['study_id']
    assert proposal.study_id.startswith('opkc_')
    assert proposal.extraction_plan.study_id == proposal.study_id


def test_namespace_and_semantic_evidence_errors_are_aggregated(extraction_case):
    values = copy.deepcopy(extraction_case[2])
    values['study_id'] = '10.1234/test'
    values['fields']['Units'] = {'value': 'Invented units', 'quote': PAPER}
    with pytest.raises(ValueError) as caught:
        extract(ExtractionPlan(**values), extraction_case[1], extraction_case[0], PAPER, extraction_case[3], [])
    assert 'StudyID' in str(caught.value) and 'fields.Units' in str(caught.value)


@pytest.mark.parametrize('field', ['Pathogen', 'IndivSpecies', 'AssayType', 'Biomarker', 'Units', 'SampleSource'])
def test_numeric_measurements_cannot_be_semantic_metadata(extraction_case, field):
    values = copy.deepcopy(extraction_case[2])
    values['fields'][field] = {'column': 'load'}
    with pytest.raises(ValueError, match=field):
        extract(ExtractionPlan(**values), extraction_case[1], extraction_case[0], PAPER, extraction_case[3], [])


def test_shared_aliases_require_real_evidence_and_keep_provenance(extraction_case):
    root, bundle, values, record = extraction_case
    paper = PAPER + ' Humans were tested by RT–qPCR for viral genome loads.'
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    values['fields'].update(IndivSpecies={'value': 'Human', 'quote': paper},
                            AssayType={'value': 'RT-qPCR', 'quote': paper},
                            Biomarker={'value': 'pathogen load', 'quote': paper})
    result = extract(ExtractionPlan(**values), bundle, root, paper, record, [])
    assert result['rows'][0]['AssayType'] == 'RT-qPCR'
    assert result['provenance'][0]['AssayType']['normalization']['source_term'] == 'RT–qPCR'


def test_evidence_pack_is_bounded_and_retains_time_axis_context():
    from agent.evidence import source_view
    paper = ('Unrelated reference text. ' * 10000 + '\n\n'
             'Saliva Ct was measured using RT–qPCR.\n\n'
             'Days since predicted lowest nasal CN value.\n\n' + 'Unrelated references. ' * 10000)
    view = source_view(paper)
    assert len(view) < 24000
    assert 'Days since predicted lowest nasal CN value.' in view
    assert 'Saliva Ct was measured using RT–qPCR.' in view


def test_annotation_cleanup_is_explicit_evidenced_and_reversible(extraction_case):
    root, bundle, values, record = extraction_case
    paper = PAPER + ' Asterisks denote a lineage annotation on individual identifiers.'
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    raw = b'id,hours,load\na *,0,12\na *,24,15\n'
    (root/'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = values['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    values['identifier_cleanup'] = 'strip_asterisk_annotation'
    values['identifier_quote'] = 'Asterisks denote a lineage annotation on individual identifiers.'
    result = extract(ExtractionPlan(**values), bundle, root, paper, record, [])
    assert result['rows'][0]['IndivID'] == 'a'
    assert result['provenance'][0]['IndivID']['raw_value'] == 'a *'
    assert result['provenance'][0]['IndivID']['normalization']['rule'] == values['identifier_cleanup']


def test_report_declares_unselected_mapping_and_unmapped_columns(extraction_case):
    known = context(extraction_case)
    assert 'coverage' in known
    assert known['coverage']['scope'] == 'selected measurement only'


def test_evidence_choice_copies_original_quote_and_rejects_wrong_index(extraction_case):
    known = context(extraction_case)
    draft = decision(extraction_case[2]).model_dump()
    draft['decision']['semantic_fields']['Biomarker'] = {'kind': 'evidence', 'evidence_index': 0}
    proposal = planning.assemble(TableDecision.model_validate(draft), known)
    binding = proposal.extraction_plan.fields['Biomarker']
    assert binding.value == 'pathogen load'
    assert binding.quote == known['semantic_evidence_options']['Biomarker'][0]['quote']
    draft['decision']['semantic_fields']['Biomarker']['evidence_index'] = 999
    with pytest.raises(ValueError, match='Biomarker.evidence_index'):
        planning.assemble(TableDecision.model_validate(draft), known)


def test_time_options_preserve_observed_axis_over_model_and_clinical_intervals():
    from agent.evidence import time_options
    paper = ('0 4 8 12Days since lowest nasal CN valueNasal PCR results\n'
             'Days since predicted lowest nasal CN valuec 28 28\n'
             'days after their last exposure to an infected person.')
    options = time_options(paper)
    assert len(options) == 1
    assert options[0]['time_anchor'] == 'lowest nasal CN'
    assert options[0]['time_quote'] in paper


def test_time_option_selection_uses_original_source_not_model_paraphrase(extraction_case):
    known = context(extraction_case)
    draft = decision(extraction_case[2]).model_dump()
    draft['decision'].update(time_evidence_index=0, time_quote='Unsupported paraphrase', time_anchor='wrong')
    result = planning.assemble(TableDecision.model_validate(draft), known)
    assert result.extraction_plan.time_quote == known['time_evidence_options'][0]['time_quote']


def test_existing_doi_reuses_target_namespace(extraction_case, monkeypatch):
    import pandas as pd
    monkeypatch.setattr(planning, 'load_kb', lambda: pd.DataFrame([
        {'StudyID': 'Existing2026', 'DOI': 'https://doi.org/10.1234/TEST'}]))
    known = context(extraction_case)
    assert known['metadata']['study_id'] == 'Existing2026'
    assert planning.assemble(decision(extraction_case[2]), known).study_id == 'Existing2026'


def test_generated_namespace_collision_is_not_silently_reused(extraction_case, monkeypatch):
    import pandas as pd
    namespace = context(extraction_case)['metadata']['study_id']
    monkeypatch.setattr(planning, 'load_kb', lambda: pd.DataFrame([
        {'StudyID': namespace, 'DOI': '10.1234/other'}]))
    with pytest.raises(ValueError, match='another DOI'):
        planning.assemble(decision(extraction_case[2]), context(extraction_case))


def test_unknown_mapping_id_cannot_fall_back_to_first_artifact(extraction_case):
    values = {**extraction_case[2], 'source_mapping_id': 'unknown'}
    with pytest.raises(ValueError, match='hash|handoff'):
        extract(ExtractionPlan(**values), extraction_case[1], extraction_case[0], PAPER, extraction_case[3], [])


def test_identifier_cleanup_rejects_colliding_raw_ids(extraction_case):
    root, bundle, values, record = extraction_case
    paper = PAPER + ' Asterisks denote lineage annotations on individual identifiers.'
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    raw = b'id,hours,load\na *,0,12\na,24,15\n'
    (root/'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = values['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    values.update(identifier_cleanup='strip_asterisk_annotation', identifier_quote=paper)
    with pytest.raises(ValueError, match='alias'):
        extract(ExtractionPlan(**values), bundle, root, paper, record, [])


def test_identical_selected_observations_keep_all_source_rows(extraction_case):
    root, bundle, values, record = extraction_case
    raw = b'id,hours,load\na,0,12\na,0,12\na,24,15\n'
    (root/'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = values['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    result = extract(ExtractionPlan(**values), bundle, root, PAPER, record, [])
    assert len(result['rows']) == 2
    assert result['report']['duplicate_observations'] == 1
    assert result['provenance'][0]['BiomarkerQuantity']['duplicate_source_rows'] == [3]


def test_conflicting_repeated_measurements_still_block(extraction_case):
    root, bundle, values, record = extraction_case
    raw = b'id,hours,load\na,0,12\na,0,99\n'
    (root/'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = values['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match='Duplicate|conflict'):
        extract(ExtractionPlan(**values), bundle, root, PAPER, record, [])


def test_bound_schema_prevents_rewritten_quotes_and_invalid_evidence_indices(extraction_case):
    from pydantic import ValidationError
    known = context(extraction_case)
    schema = planning.decision_schema(known)
    draft = decision(extraction_case[2]).model_dump()
    with pytest.raises(ValidationError):
        schema.model_validate(draft)
    for name in known['semantic_evidence_options']:
        draft['decision']['semantic_fields'][name] = {'kind': 'evidence', 'evidence_index': 0}
    draft['decision']['time_evidence_index'] = 0
    assert schema.model_validate(draft)
    draft['decision']['time_evidence_index'] = 999
    with pytest.raises(ValidationError):
        schema.model_validate(draft)


def test_duration_column_cannot_be_misrepresented_as_viral_load(extraction_case):
    root, bundle, values, record = extraction_case
    raw = b'id,hours,duration_days\na,0,4\na,24,5\n'
    (root/'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = values['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    bundle['artifacts'][0]['source']['columns']['measurement'] = 'duration_days'
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['BiomarkerQuantity']['column'] = 'duration_days'
    with pytest.raises(ValueError, match='declared raw unit|duration'):
        extract(ExtractionPlan(**values), bundle, root, PAPER, record, [])
