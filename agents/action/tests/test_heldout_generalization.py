"""Regressions from the held-out generalization check (docs/evaluations/heldout-generalization-2026-11-21)."""
import copy

import pytest

from agent.extraction import extract
from agent.ingestion_models import ExtractionPlan
from test_extraction import extraction_case, PAPER
from test_source_understanding import replace_table


def run(case):
    root, bundle, values, record = case
    return extract(ExtractionPlan(**values), bundle, root, PAPER, record, [])


def use_id_column(case, column):
    root, bundle, values, record = case
    bundle['artifacts'][0]['source']['columns']['individual_id'] = column
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    values['fields']['IndivID']['column'] = column


# Fix 1: real tables often carry an unnamed index column or a blank spacer column.

def test_unnamed_index_column_does_not_block_extraction(extraction_case):
    replace_table(extraction_case, b',id,hours,load\n1,a,0,12\n2,a,24,15\n')
    result = run(extraction_case)
    assert len(result['rows']) == 2
    assert result['report']['unmapped_columns'] == ['(blank header, column 1)']


def test_blank_spacer_column_in_middle_does_not_block_extraction(extraction_case):
    replace_table(extraction_case, b'id,hours,load,,note\na,0,12,,x\na,24,15,,y\n')
    assert len(run(extraction_case)['rows']) == 2


def test_blank_header_column_cannot_be_mapped(extraction_case):
    replace_table(extraction_case, b'id,hours,load,\na,0,12,nasal\na,24,15,nasal\n')
    extraction_case[2]['fields']['SampleSource'] = {'column': '(blank header, column 4)'}
    with pytest.raises(ValueError, match='blank header'):
        run(extraction_case)


def test_duplicate_named_headers_remain_rejected(extraction_case):
    replace_table(extraction_case, b'id,hours,load,load\na,0,12,13\na,24,15,16\n')
    with pytest.raises(ValueError, match='unique'):
        run(extraction_case)


# Fix 2: constants must agree with metadata columns the selected table already has.

def test_species_constant_conflicts_with_varying_species_column(extraction_case):
    replace_table(extraction_case, b'id,hours,load,animal_species\na,0,12,rhesus macaque\nb,0,15,cynomolgus macaque\n')
    with pytest.raises(ValueError, match="IndivSpecies.*'animal_species'"):
        run(extraction_case)


def test_species_constant_contradicts_single_valued_species_column(extraction_case):
    replace_table(extraction_case, b'id,hours,load,species\na,0,12,rhesus macaque\na,24,15,rhesus macaque\n')
    with pytest.raises(ValueError, match="IndivSpecies.*contradicts.*'species'"):
        run(extraction_case)


def test_species_constant_agreeing_with_column_is_accepted(extraction_case):
    replace_table(extraction_case, b'id,hours,load,species\na,0,12,ferret\na,24,15,Ferret\n')
    assert len(run(extraction_case)['rows']) == 2


def test_units_constant_conflicts_with_matching_units_column(extraction_case):
    replace_table(extraction_case, b'id,hours,load,units_load\na,0,12,log10 RNA copies/mL\na,24,15,log10 GE/mL\n')
    with pytest.raises(ValueError, match="Units.*'units_load'"):
        run(extraction_case)


def test_units_column_for_another_measurement_is_ignored(extraction_case):
    replace_table(extraction_case, b'id,hours,load,units_sg\na,0,12,PFU/mL\na,24,15,TCID50/mL\n')
    assert len(run(extraction_case)['rows']) == 2


def test_specimen_constant_conflicts_with_categorical_sample_column(extraction_case):
    replace_table(extraction_case, b'id,hours,load,Sample\na,0,12,Saliva\na,0,15,Blood\n')
    with pytest.raises(ValueError, match="SampleSource.*'Sample'.*varies by row"):
        run(extraction_case)


def test_numeric_sample_column_is_an_identifier_not_a_specimen(extraction_case):
    replace_table(extraction_case, b'id,hours,load,Sample\na,0,12,101\na,24,15,102\n')
    assert len(run(extraction_case)['rows']) == 2


def test_bound_metadata_column_is_accepted(extraction_case):
    replace_table(extraction_case, b'id,hours,load,Sample\na,0,12,Saliva\na,0,15,Blood\n')
    extraction_case[2]['fields']['SampleSource'] = {'column': 'Sample'}
    assert {r['SampleSource'] for r in run(extraction_case)['rows']} == {'saliva', 'blood'}


def test_model_can_choose_the_columns_the_checks_ask_for(extraction_case):
    """Feedback must be actionable: the output schema offers each column the checker names."""
    from pydantic import TypeAdapter
    from agent import planning
    root, bundle, values, record = extraction_case
    replace_table(extraction_case, b'id,hours,load,animal_species,units_load,units_sg,Sample\n'
                                   b'a,0,12,rhesus macaque,log10 GE/mL,PFU/mL,Saliva\n')
    known = planning.build_context({'handoff': bundle, 'screening': record, 'paper_text': PAPER,
                                    'paper_path': str(root / 'record.json')})
    table = planning.decision_schema(known).model_fields['decision'].annotation.__args__[0]
    semantic = table.model_fields['semantic_fields'].annotation
    choose = lambda field, column: TypeAdapter(semantic.model_fields[field].annotation).validate_python(
        {'kind': 'column', 'column': column})
    assert choose('IndivSpecies', 'animal_species').column == 'animal_species'
    assert choose('Units', 'units_load').column == 'units_load'
    assert choose('SampleSource', 'Sample').column == 'Sample'
    with pytest.raises(Exception):
        choose('Units', 'units_sg')  # belongs to another measurement


def test_pathogen_lineage_column_is_not_an_individual_id(extraction_case):
    replace_table(extraction_case, b'Lineage,hours,load,PersonID\nB.1.427,0,12,460\nB.1.427,24,15,460\n')
    use_id_column(extraction_case, 'Lineage')
    with pytest.raises(ValueError, match="IndivID.*'Lineage'.*PersonID"):
        run(extraction_case)


# Ct at the assay ceiling (e.g. 40) means "not detected"; record it as BelowLOD only with evidence.

CEILING = 'Negative tests were recorded as Ct = 40, the limit of detection.'


def ct_case(case, table, paper_extra=CEILING):
    import hashlib
    root, bundle, values, record = case
    replace_table(case, table)
    paper = PAPER + ' Viral load was reported as Ct values. ' + paper_extra
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    values['fields']['Units'] = {'value': 'Ct', 'quote': 'Viral load was reported as Ct values.'}
    return paper


CT_TABLE = b'id,hours,load\na,0,40\na,24,22.5\nb,0,40\nb,24,40\n'


def test_evidenced_ct_ceiling_sets_below_lod(extraction_case):
    root, bundle, values, record = extraction_case
    paper = ct_case(extraction_case, CT_TABLE)
    values.update(detection_ceiling='40', detection_ceiling_quote=CEILING)
    result = extract(ExtractionPlan(**values), bundle, root, paper, record, [])
    rows = {(r['IndivID'], r['TimeDays']): r for r in result['rows']}
    assert rows[('a', '0')]['BelowLOD'] == 'true' and rows[('a', '0')]['BiomarkerQuantity'] == '40'
    assert rows[('a', '1')]['BelowLOD'] == ''  # detected values stay unknown, not asserted false
    assert {r['LOD_max'] for r in result['rows']} == {'40'}
    cell = result['provenance'][0]['BelowLOD']
    assert cell['rule'] == 'detection_ceiling' and cell['quote'] == CEILING
    assert not result['report']['warnings']


def test_ceiling_quote_must_state_non_detection(extraction_case):
    root, bundle, values, record = extraction_case
    paper = ct_case(extraction_case, CT_TABLE, 'Samples were run for 40 cycles.')
    values.update(detection_ceiling='40', detection_ceiling_quote='Samples were run for 40 cycles.')
    with pytest.raises(ValueError, match='detection_ceiling'):
        extract(ExtractionPlan(**values), bundle, root, paper, record, [])


def test_ceiling_requires_cycle_threshold_units(extraction_case):
    root, bundle, values, record = extraction_case
    paper = ct_case(extraction_case, CT_TABLE)
    values['fields']['Units'] = {'value': 'copies/mL', 'quote': PAPER}
    values.update(detection_ceiling='40', detection_ceiling_quote=CEILING)
    with pytest.raises(ValueError, match='detection_ceiling'):
        extract(ExtractionPlan(**values), bundle, root, paper, record, [])


def test_unevidenced_ct_ceiling_extracts_with_review_warning(extraction_case):
    root, bundle, values, record = extraction_case
    paper = ct_case(extraction_case, CT_TABLE, '')
    result = extract(ExtractionPlan(**values), bundle, root, paper, record, [])
    assert {r['BelowLOD'] for r in result['rows']} == {''}
    assert any('Ct 40' in w and '3 of 4' in w for w in result['report']['warnings'])


def test_profile_finds_ceiling_and_its_evidence(extraction_case):
    from agent import planning
    root, bundle, values, record = extraction_case
    paper = ct_case(extraction_case, CT_TABLE)
    known = planning.build_context({'handoff': bundle, 'screening': record, 'paper_text': paper,
                                    'paper_path': str(root / 'record.json')})
    ceiling = known['sources'][0]['table_profile']['detection_ceiling']
    assert ceiling['value'] == '40' and ceiling['rows'] == 3 and ceiling['evidence'] == [CEILING]


# Precise curator tasks when the workflow must hold.

def test_conflicting_duplicates_name_every_source_row(extraction_case):
    replace_table(extraction_case, b'id,hours,load\na,0,12\na,0,15\nb,24,30\nb,24,31\nb,48,9\n')
    with pytest.raises(ValueError) as caught:
        run(extraction_case)
    message = str(caught.value)
    assert message.startswith('Duplicate or conflicting measurement identity')
    assert '2 conflicting keys' in message
    assert 'rows [2, 3]' in message and "['12', '15']" in message and 'rows [4, 5]' in message


def test_table_pooling_several_publications_needs_lineage_review(extraction_case):
    replace_table(extraction_case, b'id,hours,load,article\na,0,12,Baum et al. 2020\nb,0,15,Munster et al. 2020\n')
    with pytest.raises(ValueError, match="pools 2 source publications.*'article'"):
        run(extraction_case)


def test_single_publication_column_is_not_pooled(extraction_case):
    replace_table(extraction_case, b'id,hours,load,study\na,0,12,Test2026\na,24,15,Test2026\n')
    assert len(run(extraction_case)['rows']) == 2


@pytest.mark.parametrize('error, kind', [
    ('Duplicate or conflicting measurement identity; 1 conflicting keys', 'resolve_duplicate_observations'),
    ("source_context: table pools 24 source publications in 'article'", 'lineage_review'),
    ("fields.IndivID: screening selected 'Lineage', which names a pathogen classification", 'rescreen_source_mapping'),
    ('fields.Units: something else', 'resolve_source_mapping'),
])
def test_failure_maps_to_specific_recovery_task(error, kind):
    from maintain_graph import recovery_kind
    assert recovery_kind([error]) == kind
