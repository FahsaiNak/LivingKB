import copy
import hashlib
import json
from pathlib import Path

import pytest

from agent.extraction import extract
from agent.ingestion_models import ExtractionPlan

PAPER = ('Study Test2026 measured Influenza in Ferret nasal swabs using RT-PCR. '
         'Viral load in copies/mL was sampled in hours since infection. '
         'Conversion: days = hours / 24. DOI 10.1234/test.')


@pytest.fixture
def extraction_case(tmp_path):
    raw = b'id,hours,load\na,0,12\na,24,15\nb,0,22\nb,24,25\n'
    path = tmp_path / 'data.csv'
    path.write_bytes(raw)
    artifact = {'path': path.name, 'sha256': hashlib.sha256(raw).hexdigest(), 'source': {
        'status': 'verified', 'scientific_relevance': 'relevant',
        'location': {'file': 'original.csv'},
        'columns': {'individual_id': 'id', 'time': 'hours', 'measurement': 'load'}}}
    constants = {'Pathogen': 'Influenza', 'IndivSpecies': 'Ferret', 'SampleSource': 'nasal',
                 'AssayType': 'RT-PCR', 'Biomarker': 'Viral load', 'Units': 'copies/mL'}
    fields = {k: {'value': v, 'quote': PAPER} for k, v in constants.items()}
    fields.update(IndivID={'column': 'id'}, TimeDays={'column': 'hours'},
                  BiomarkerQuantity={'column': 'load'})
    plan = {'artifact_sha256': artifact['sha256'], 'study_id': 'Test2026',
            'fields': fields, 'time_unit': 'hours', 'time_anchor': 'infection', 'time_quote': PAPER}
    record = {'record_id': 'scr-test', 'paper': {'doi': '10.1234/test'},
              'data_access': {'sources': [copy.deepcopy(artifact['source'])]}}
    return tmp_path, {'paper': {'sha256': hashlib.sha256(PAPER.encode()).hexdigest()},
                      'artifacts': [artifact]}, plan, record


def run(case, existing=None):
    root, bundle, plan, record = case
    return extract(ExtractionPlan.model_validate(plan), bundle, root, PAPER, record, existing or [])


def test_complete_long_table_and_cell_provenance(extraction_case):
    result = run(extraction_case)
    assert len(result['rows']) == 4
    assert [r['TimeDays'] for r in result['rows']] == ['0', '1', '0', '1']
    assert result['rows'][3]['GlobalIndivID'] == 'Test2026_b'
    assert result['rows'][3]['BiomarkerQuantity'] == '25'
    cell = result['provenance'][3]['BiomarkerQuantity']
    assert cell['source_row'] == 5 and cell['column'] == 'load' and cell['raw_value'] == '25'
    assert cell['artifact_sha256'] == extraction_case[2]['artifact_sha256']
    assert result['report']['source_rows'] == 4 and not result['report']['unresolved']


@pytest.mark.parametrize('change', ['missing_essential', 'invented_constant', 'bad_time', 'bad_number',
                                     'unverified', 'mapping_mismatch', 'malformed', 'namespace', 'missing_doi'])
def test_extraction_blocks_unsupported_or_ambiguous_data(extraction_case, change):
    root, bundle, plan, record = extraction_case
    existing = []
    if change == 'missing_essential': del plan['fields']['Units']
    elif change == 'invented_constant': plan['fields']['Pathogen']['value'] = 'Ebola'
    elif change == 'bad_time': plan['time_anchor'] = 'hospital discharge'
    elif change == 'bad_number': plan['fields']['BiomarkerQuantity'] = {'value': 'made up', 'quote': PAPER}
    elif change == 'missing_doi': record['paper']['doi'] = None
    elif change == 'unverified': bundle['artifacts'][0]['source']['status'] = 'unverified'
    elif change == 'mapping_mismatch': plan['fields']['BiomarkerQuantity']['column'] = 'hours'
    elif change in ('duplicate', 'malformed'):
        path = root / 'data.csv'
        path.write_bytes(path.read_bytes() + (b'a,0,99\n' if change == 'duplicate' else b'c,24\n'))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = digest
    else: existing = [{'StudyID': 'Test2026', 'DOI': '10.1234/other'}]
    with pytest.raises(ValueError): run(extraction_case, existing)


def test_duplicate_existing_observation_is_blocked(extraction_case):
    rows = run(extraction_case)['rows']
    with pytest.raises(ValueError, match='Duplicate'):
        run(extraction_case, rows)


def test_wide_table_extracts_all_individual_cells(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'hours,a,b\n0,12,22\n24,15,25\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    bundle['artifacts'][0]['source']['columns'].update(individual_id='(each column is an individual)', measurement='(numeric cells)')
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    del plan['fields']['IndivID']
    del plan['fields']['BiomarkerQuantity']
    plan['individual_columns'] = {'a': 'a', 'b': 'b'}
    result = run(extraction_case)
    assert len(result['rows']) == 4
    assert {r['GlobalIndivID'] for r in result['rows']} == {'Test2026_a', 'Test2026_b'}
    assert result['provenance'][1]['IndivID']['column_header'] == 'b'


def test_missing_measurements_are_counted_not_invented(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load\na,0,12\na,24,NA\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    result = run(extraction_case)
    assert len(result['rows']) == 1 and result['report']['missing_measurements'] == 1


def test_censoring_requires_explicit_source_mapping(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,censor\na,0,12,Detected\na,24,15,Unspecified\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    plan['fields']['BelowLOD'] = {'column': 'censor'}
    with pytest.raises(ValueError, match='boolean|BelowLOD'): run(extraction_case)
    plan['fields']['BelowLOD']['value_map'] = {'Detected': 'false', 'Unspecified': ''}
    plan['fields']['BelowLOD']['quote'] = PAPER + ' Detected means false; Unspecified is unknown.'
    with pytest.raises(ValueError, match='quote|evidence'): run(extraction_case)


def test_named_xlsx_sheet_and_physical_row_provenance(extraction_case):
    import openpyxl
    root, bundle, plan, record = extraction_case
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = 'observations'
    for row in [('id','hours','load'),('a',0,12),('a',24,15)]: sheet.append(row)
    book.save(root / 'data.xlsx')
    bundle['artifacts'][0]['path'] = 'data.xlsx'
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256((root/'data.xlsx').read_bytes()).hexdigest()
    plan['sheet'] = 'observations'
    result = run(extraction_case)
    assert len(result['rows']) == 2
    assert result['provenance'][1]['BiomarkerQuantity']['sheet'] == 'observations'


def test_global_identity_cannot_alias_another_study(extraction_case):
    existing = [{'StudyID': 'Test', 'DOI': '10.1234/other', 'IndivID': '2026_a',
                 'GlobalIndivID': 'Test2026_a', 'TimeDays': '10'}]
    with pytest.raises(ValueError, match='identity|identifier'):
        run(extraction_case, existing)


def test_formula_values_are_not_silently_treated_as_source_ids(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load\n=RAND(),0,12\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match='Formula'):
        run(extraction_case)


def test_bundle_cannot_invent_a_verified_source_absent_from_screening(extraction_case):
    extraction_case[3]['data_access']['sources'] = []
    with pytest.raises(ValueError, match='screening'):
        run(extraction_case)


def test_wide_mapping_cannot_silently_omit_an_individual(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'hours,a,b\n0,12,22\n24,15,25\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    bundle['artifacts'][0]['source']['columns'].update(individual_id='(each column is an individual): a, b', measurement='cell values')
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    del plan['fields']['IndivID']
    del plan['fields']['BiomarkerQuantity']
    plan['individual_columns'] = {'a': 'a'}
    with pytest.raises(ValueError, match='every individual'):
        run(extraction_case)
    plan['individual_columns']['b'] = 'b'
    assert len(run(extraction_case)['rows']) == 4


@pytest.mark.parametrize('field,source_key,value', [('IndivID','individual_id','Ferret'), ('TimeDays','time','24')])
def test_missing_verified_column_cannot_be_replaced_by_a_constant(extraction_case, field, source_key, value):
    root, bundle, plan, record = extraction_case
    del bundle['artifacts'][0]['source']['columns'][source_key]
    record['data_access']['sources'][0] = copy.deepcopy(bundle['artifacts'][0]['source'])
    plan['fields'][field] = {'value': value, 'quote': PAPER}
    with pytest.raises(ValueError, match='mapping'):
        run(extraction_case)


def test_repeated_inspections_do_not_make_the_same_mapping_ambiguous(extraction_case):
    duplicate = copy.deepcopy(extraction_case[1]['artifacts'][0])
    duplicate['source']['evidence_tool_call_id'] = 'another-inspection'
    extraction_case[1]['artifacts'].append(duplicate)
    assert len(run(extraction_case)['rows']) == 4


def test_sample_and_infection_ids_follow_source_and_existing_counters(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,infection,sample\na,0,12,new,s1\na,24,15,new,s2\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    plan['fields'].update(InfectionID={'column':'infection'}, SampleID={'column':'sample'})
    existing = [{'StudyID':'Test2026', 'DOI':'10.1234/test', 'IndivID':'a', 'GlobalIndivID':'Test2026_a',
                 'TimeDays':'-10', 'InfectionID':'old', 'GlobalInfectionID':'5'}]
    result = run(extraction_case, existing)
    assert [r['GlobalInfectionID'] for r in result['rows']] == ['6', '6']
    assert [r['GlobalSampleID'] for r in result['rows']] == ['Test2026_s1', 'Test2026_s2']


def test_sample_id_cannot_alias_two_individuals(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,sample\na,0,12,s1\nb,0,22,s1\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    plan['fields']['SampleID'] = {'column':'sample'}
    with pytest.raises(ValueError, match='Sample identifier'):
        run(extraction_case)


@pytest.mark.parametrize('suffix,raw', [('.csv', b'id,hours,load\na,0,"12\n'), ('.xlsx', b'not a workbook')])
def test_malformed_source_files_become_actionable_extraction_errors(extraction_case, suffix, raw):
    root, bundle, plan, record = extraction_case
    path = root / ('broken' + suffix)
    path.write_bytes(raw)
    bundle['artifacts'][0]['path'] = path.name
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match='Malformed'):
        run(extraction_case)


def test_changing_study_namespace_cannot_recruit_the_same_paper_again(extraction_case):
    existing = run(extraction_case)['rows']
    for row in existing:
        row['StudyID'] = 'OtherNamespace'
        row['GlobalIndivID'] = 'OtherNamespace_' + row['IndivID']
    with pytest.raises(ValueError, match='lineage|namespace'):
        run(extraction_case, existing)


def test_sample_time_identity_compares_numeric_days(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,sample\na,0,12,s1\na,24,15,s2\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    plan['fields']['SampleID'] = {'column':'sample'}
    existing = run(extraction_case)['rows']
    existing[0]['TimeDays'] = '0.0'
    result = extract(ExtractionPlan.model_validate(plan), bundle, root, PAPER, record, existing, allow_existing=True)
    assert len(result['rows']) == 2


def test_rds_data_frame_extracts_like_a_csv(extraction_case, tmp_path):
    import pandas as pd
    pyreadr = pytest.importorskip('pyreadr')
    root, bundle, plan, record = extraction_case
    path = root / 'data.rds'
    pyreadr.write_rds(str(path), pd.DataFrame({'id': ['a', 'a', 'b', 'b'], 'hours': [0, 24, 0, 24],
                                               'load': [12, 15, 22, 25]}))
    raw = path.read_bytes()
    bundle['artifacts'][0].update(path=path.name, sha256=hashlib.sha256(raw).hexdigest())
    plan['artifact_sha256'] = bundle['artifacts'][0]['sha256']
    result = run((root, bundle, plan, record))
    assert [r['BiomarkerQuantity'] for r in result['rows']] == ['12', '15', '22', '25']
    assert [r['TimeDays'] for r in result['rows']] == ['0', '1', '0', '1']



def _rewrite(case, raw):
    root, bundle, plan, record = case
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    return case


def test_same_time_repeat_tests_are_kept_with_sequence_sample_ids(extraction_case):
    case = _rewrite(extraction_case, b'id,hours,load\na,0,12\na,0,13\na,24,15\nb,0,22\nb,24,25\nb,48,26\n')
    result = run(case)
    a0 = [r for r in result['rows'] if r['IndivID'] == 'a' and r['TimeDays'] == '0']
    assert [r['BiomarkerQuantity'] for r in a0] == ['12', '13'] and [r['SampleID'] for r in a0] == ['a_0_0_1', 'a_0_0_2']
    assert a0[1]['GlobalSampleID'] == 'Test2026_a_0_0_2'
    assert all(r['SampleID'] == '' for r in result['rows'] if r not in a0)
    assert any('repeated same-time tests' in w for w in result['report'].get('warnings', []))


def test_mostly_repeated_keys_still_block_as_a_likely_mapping_error(extraction_case):
    case = _rewrite(extraction_case, b'id,hours,load\na,0,12\na,0,13\na,0,14\nb,0,22\nb,0,25\n')
    with pytest.raises(ValueError, match='too many same-time repeats'):
        run(case)


def test_conflict_error_names_a_per_row_sample_id_candidate(extraction_case):
    """When same-time rows conflict and an unmapped per-row id column (csu_id) would make each row a
    distinct sample, the error names it as the fix instead of an unqualified 'wrong column'. WNV
    mosquito-pool regression (662782): trap_id+week collapse distinct pools identified by csu_id."""
    case = _rewrite(extraction_case,
                    b'id,hours,load,csu_id\na,0,12,S1\na,0,13,S2\na,0,14,S3\nb,0,22,S4\nb,0,25,S5\n')
    with pytest.raises(ValueError) as exc:
        run(case)
    message = str(exc.value)
    assert "'csu_id'" in message and 'map it as SampleID' in message


def test_unmapped_label_column_rescues_same_time_repeats(extraction_case):
    """Same individual+time repeats whose values are told apart by an unmapped, un-named label column
    (udder quarter / gene target / pool) are kept as distinct observations, not blocked. This is the
    cows/mosquito case where the model bound the distinguishing field as a paper-wide constant."""
    case = _rewrite(extraction_case,
                    b'id,hours,load,quarter\na,0,12,HL\na,0,13,FL\na,0,14,HR\nb,0,22,HL\nb,0,25,FL\n')
    result = run(case)
    assert len(result['rows']) == 5          # every row kept, none dropped
    warnings = ' '.join(result['report'].get('warnings', []))
    assert 'repeated same-time tests' in warnings and "'quarter'" in warnings



def test_days_from_a_date_index_header_is_accepted_with_review_warnings(extraction_case):
    root, bundle, plan, record = _rewrite(extraction_case, b'id,TestDateIndex,load\na,0,12\na,1,15\nb,0,22\nb,2,25\n')
    record['data_access']['sources'][0]['columns'] = bundle['artifacts'][0]['source']['columns'] = \
        {'individual_id': 'id', 'time': 'TestDateIndex', 'measurement': 'load'}
    plan['fields']['TimeDays'] = {'column': 'TestDateIndex'}
    plan.update(time_unit='days', time_anchor='unstated', time_quote='TestDateIndex', time_quote_source='table_header')
    result = run((root, bundle, plan, record))
    assert [r['TimeDays'] for r in result['rows']] == ['0', '1', '0', '2']
    warnings = ' '.join(result['report']['warnings'])
    assert "inferred from the time column header 'TestDateIndex'" in warnings and 'reference event not stated' in warnings



def test_exact_copy_of_a_numbered_repeat_collapses_into_it(extraction_case):
    case = _rewrite(extraction_case, b'id,hours,load\na,0,40\na,0,39\na,0,40\na,24,15\nb,0,22\nb,24,25\nb,48,26\n')
    result = run(case)
    a0 = [r for r in result['rows'] if r['IndivID'] == 'a' and r['TimeDays'] == '0']
    assert [(r['SampleID'], r['BiomarkerQuantity']) for r in a0] == [('a_0_0_1', '40'), ('a_0_0_2', '39')]
    first = result['rows'].index(a0[0])
    assert result['provenance'][first]['BiomarkerQuantity'].get('duplicate_source_rows') == [4]


def test_all_rows_dropped_for_time_blames_the_time_column_not_the_measurement(extraction_case):
    """When every row is dropped because the time column holds labels that cannot become a day number
    (not because the measurement is missing), the error names the TIME column and says the measurement
    column is fine -- so a retry fixes the time origin instead of swapping the measurement mapping.
    Regression for the H5N1 dairy-cow table (s41467-025-61553-z), whose real Ct values were dropped
    for a calendar-date time column and misreported as a wrong measurement column."""
    root, bundle, plan, record = _rewrite(
        extraction_case, b'id,sample_date,load\na,Pre-challenge,12\na,Baseline,15\nb,Screening,22\nb,Enrollment,25\n')
    record['data_access']['sources'][0]['columns'] = bundle['artifacts'][0]['source']['columns'] = \
        {'individual_id': 'id', 'time': 'sample_date', 'measurement': 'load'}
    plan['fields']['TimeDays'] = {'column': 'sample_date'}
    plan.update(time_unit='days', time_anchor='unstated', time_quote='sample_date', time_quote_source='table_header')
    with pytest.raises(ValueError) as exc:
        run((root, bundle, plan, record))
    message = str(exc.value)
    assert 'could not be read as a day number' in message
    assert "measurement column 'load' is fine" in message


def test_calendar_date_time_column_is_aligned_to_each_individuals_first_sample(extraction_case):
    """A time column of real calendar dates with no wired alignment is auto-aligned to each
    individual's earliest sample (table-relative epoch) instead of dropping every row. This recovers
    the H5N1 dairy-cow table (s41467-025-61553-z): real Ct values with a 'sample_date' date column."""
    root, bundle, plan, record = _rewrite(
        extraction_case,
        b'id,sample_date,load\na,2024-03-29,9.67\na,2024-03-31,14.4\nb,2024-03-28,17.4\nb,2024-04-02,21.3\n')
    record['data_access']['sources'][0]['columns'] = bundle['artifacts'][0]['source']['columns'] = \
        {'individual_id': 'id', 'time': 'sample_date', 'measurement': 'load'}
    plan['fields']['TimeDays'] = {'column': 'sample_date'}
    plan.update(time_unit='days', time_anchor='unstated', time_quote='sample_date', time_quote_source='table_header')
    result = run((root, bundle, plan, record))
    assert len(result['rows']) == 4                       # no row dropped
    by_id = {(r['IndivID'], r['TimeDays']) for r in result['rows']}
    assert ('a', '0') in by_id and ('a', '2') in by_id    # a: first sample day 0, next +2 days
    assert ('b', '0') in by_id and ('b', '5') in by_id    # b: first sample day 0, next +5 days
    assert any('earliest sample' in w for w in result['report'].get('warnings', []))


def test_day_offset_values_justify_days_for_a_plain_time_header(extraction_case):
    root, bundle, plan, record = _rewrite(extraction_case, b'id,t,load\na,-7,40\na,0,25\na,5,19\nb,-2,40\nb,3,22\nb,9,30\n')
    record['data_access']['sources'][0]['columns'] = bundle['artifacts'][0]['source']['columns'] = \
        {'individual_id': 'id', 'time': 't', 'measurement': 'load'}
    plan['fields']['TimeDays'] = {'column': 't'}
    plan.update(time_unit='days', time_anchor='unstated', time_quote='t', time_quote_source='table_header')
    result = run((root, bundle, plan, record))
    assert [r['TimeDays'] for r in result['rows']] == ['-7', '0', '5', '-2', '3', '9']
    assert "inferred from day-offset values in 't'" in ' '.join(result['report']['warnings'])


def test_calendar_date_first_sample_alignment_computes_day_offsets(extraction_case):
    # The extraction engine aligns calendar dates (non-ISO M/D/Y accepted) to each individual's own
    # earliest sample when the plan declares a first_sample origin with supporting evidence.
    import hashlib
    root, bundle, plan, record = _rewrite(
        extraction_case, b'id,swab_date,load\na,6/6/2022,12\na,6/13/2022,15\nb,6/6/2022,22\nb,6/20/2022,25\n')
    record['data_access']['sources'][0]['columns'] = bundle['artifacts'][0]['source']['columns'] = \
        {'individual_id': 'id', 'time': 'swab_date', 'measurement': 'load'}
    anchor_quote = 'Samples are reported as days from the first sample for each participant.'
    paper = PAPER + ' ' + anchor_quote
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    for binding in plan['fields'].values():
        if binding.get('quote') == PAPER:
            binding['quote'] = paper
    plan['fields']['TimeDays'] = {'column': 'swab_date'}
    plan.update(time_unit='days', time_anchor='first sample', time_quote=anchor_quote,
                time_quote_source='paper', time_origin_fallback='first_sample')
    result = extract(ExtractionPlan.model_validate(plan), bundle, root, paper, record, [])
    assert [r['TimeDays'] for r in result['rows']] == ['0', '7', '0', '14']
    assert result['provenance'][1]['TimeDays']['reference_basis'] == 'first_sample'


def test_day_offsets_accept_whole_and_fractional_days_in_range():
    from agent.extraction import looks_like_day_offsets
    header = ['id', 't']
    assert looks_like_day_offsets(header, [['a', '-15'], ['a', '0'], ['a', '32']], 't')               # whole days
    # Fractional days from intensive longitudinal sampling (PLATCOV's 'time' column) ARE day offsets.
    assert looks_like_day_offsets(header, [['a', '0.5'], ['a', '1.25'], ['a', '2.75']], 't')
    assert looks_like_day_offsets(header, [['a', '0'], ['a', '0.5'], ['a', '1'], ['a', '3.2']], 't')
    assert not looks_like_day_offsets(header, [['a', '0'], ['a', '600'], ['a', '1200']], 't')         # hours-like range
    assert not looks_like_day_offsets(header, [['a', '0.5'], ['a', '450'], ['a', '900']], 't')        # out of day range
    assert not looks_like_day_offsets(header, [['a', '1'], ['a', '1'], ['a', '2']], 't')              # too few distinct


def test_constant_sample_source_is_rejected_when_the_table_has_a_specimen_column(extraction_case):
    """A per-row specimen column (Blood/Saliva/...) must bind SampleSource, not a paper constant.
    Regression for dairy-cattle (s41586-024-08166-6) / abi5273, where a constant mislabelled rows."""
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,specimen\na,0,12,Blood\na,24,15,Saliva\nb,0,22,Blood\nb,24,25,Saliva\n'
    _rewrite((root, bundle, plan, record), raw)
    # SampleSource stays the paper-level constant from the fixture ('nasal').
    with pytest.raises(ValueError, match="SampleSource.*varies by row|varies by row.*specimen"):
        run((root, bundle, plan, record))


def test_sample_source_column_binding_is_accepted(extraction_case):
    """Binding SampleSource to the specimen column satisfies the check and keeps each row's value
    (canonicalised to lowercase)."""
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,specimen\na,0,12,Blood\na,24,15,Saliva\nb,0,22,Blood\nb,24,25,Saliva\n'
    _rewrite((root, bundle, plan, record), raw)
    plan['fields']['SampleSource'] = {'column': 'specimen'}
    result = run((root, bundle, plan, record))
    assert [r['SampleSource'] for r in result['rows']] == ['blood', 'saliva', 'blood', 'saliva']


def test_single_value_specimen_column_does_not_force_a_binding(extraction_case):
    """A specimen column with one value (every row the same) does not force a column binding; a
    paper constant remains acceptable, so ordinary single-specimen tables are unaffected."""
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,specimen\na,0,12,nasal\na,24,15,nasal\nb,0,22,nasal\nb,24,25,nasal\n'
    _rewrite((root, bundle, plan, record), raw)
    result = run((root, bundle, plan, record))     # the constant 'nasal' agrees with the single value
    assert len(result['rows']) == 4


def test_sample_source_bound_to_a_code_column_is_rejected(extraction_case):
    """A SampleSource column holding identifier-like site/trial codes ('th001', 'br001') is not a
    specimen column; binding it writes codes into a categorical field. Regression for PLATCOV
    (s1473-3099), where SampleSource was bound to the 'Site' column of trial-site codes."""
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,Site\na,0,12,th001\na,24,15,th001\nb,0,22,br001\nb,24,25,br001\n'
    _rewrite((root, bundle, plan, record), raw)
    plan['fields']['SampleSource'] = {'column': 'Site'}
    with pytest.raises(ValueError, match="identifier-like codes|not SampleSource terms"):
        run((root, bundle, plan, record))


def test_sample_source_bound_to_a_real_specimen_column_is_accepted(extraction_case):
    """The code-column guard must not reject a genuine specimen column whose values are specimen
    words (Wongnak-style 'Left_tonsil_1' / Blood / Saliva)."""
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load,specimen\na,0,12,Saliva\na,24,15,Blood\nb,0,22,Saliva\nb,24,25,Blood\n'
    _rewrite((root, bundle, plan, record), raw)
    plan['fields']['SampleSource'] = {'column': 'specimen'}
    result = run((root, bundle, plan, record))
    assert {r['SampleSource'] for r in result['rows']} == {'saliva', 'blood'}


def test_unchanged_column_drops_an_unrelated_quote():
    from agent.ingestion_models import FieldBinding
    shifted = 'For each person, the points were shifted horizontally so that the peak sits at day 0.'
    assert FieldBinding(column='TestDateIndex', quote=shifted).quote == ''
    assert FieldBinding(column='PersonID', quote='PersonID').quote == 'PersonID'
    # a conversion keeps its evidence quote
    assert FieldBinding(column='Time', quote=shifted, scale='24').quote == shifted


def test_labelled_replicates_may_be_most_rows(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = (b'id,hours,load,replicate\n'
           b'a,0,12,Right_1\na,0,13,Left_1\na,24,9,Right_1\na,24,8,Left_1\n'
           b'b,0,22,Right_1\nb,0,21,Left_1\n')
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    result = run(extraction_case)
    assert len(result['rows']) == 6
    assert any("'replicate'" in w for w in result['report'].get('warnings', []))


def test_gene_target_and_swab_method_columns_separate_rows(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = (b'id,hours,load,ct_type,swab_type\n'
           b'a,0,30,ct_value,Dry\na,0,31,ct_n_gene,Dry\na,0,29,ct_value,VTM\na,24,25,ct_value,Dry\n')
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    plan['fields']['AssayTargets'] = {'column': 'ct_type'}
    plan['fields']['SampleMethod'] = {'column': 'swab_type'}
    rows = run(extraction_case)['rows']
    assert len(rows) == 4 and not any(r.get('SampleID') for r in rows)
    assert {r['AssayTargets'] for r in rows} == {'ct_value', 'ct_n_gene'} and {r['SampleMethod'] for r in rows} == {'Dry', 'VTM'}


def _with_paper(case, extra):
    root, bundle, plan, record = case
    paper = PAPER + ' ' + extra
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    for binding in plan['fields'].values():
        if binding.get('quote') == PAPER:
            binding['quote'] = paper
    plan['time_quote'] = paper
    return paper


def _table(case, raw):
    root, bundle, plan, record = case
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()


def test_not_detected_is_below_lod_at_the_papers_stated_lod(extraction_case):
    root, bundle, plan, record = extraction_case
    paper = _with_paper(extraction_case, 'High-sensitivity tests have LOD values of ~100 to 1000 copies/mL. '
                                         'The assay workflow LOD of 1,000 copies/mL was established.')
    _table(extraction_case, b'id,hours,load\na,0,Not Detected\na,24,15000\nb,0,Indeterminate\nb,24,25000\n')
    result = extract(ExtractionPlan.model_validate(plan), bundle, root, paper, record, [])
    rows = {(r['IndivID'], r['TimeDays']): r for r in result['rows']}
    nd = next(r for r in result['rows'] if r['BelowLOD'] == 'true')
    assert (nd['BiomarkerQuantity'], nd['LOD_max']) == ('1000', '1000')
    assert len(result['rows']) == 3   # the indeterminate cell is skipped
    assert any('not detected' in w for w in result['report']['warnings'])
    assert any("'Indeterminate'" in w and 'skipped' in w for w in result['report']['warnings'])


def test_not_detected_without_a_stated_lod_is_an_error(extraction_case):
    _table(extraction_case, b'id,hours,load\na,0,Not Detected\na,24,15000\nb,0,22\nb,24,25\n')
    with pytest.raises(ValueError, match='states no single detection limit'):
        run(extraction_case)


def test_time_header_states_the_unit():
    from agent.extraction import header_names_unit
    assert header_names_unit('day', 'days') and header_names_unit('Days Post-Enrollment', 'days')
    assert header_names_unit('hpi', 'hours') and not header_names_unit('day', 'hours')
    assert not header_names_unit('TestDateIndex', 'days')   # handled, with a warning, by unit_from_date_header


def test_serotype_or_variant_column_states_the_pathogen_subtype():
    from agent.extraction import metadata_columns
    assert metadata_columns('PathogenSubtype', ['Study', 'Code', 'Serotype', 'vir']) == ['Serotype']
    assert metadata_columns('PathogenSubtype', ['ID', 'Variant', 'Variant_Imputed']) == ['Variant']


def test_paper_calibration_per_cycle_variable():
    from agent.extraction import cycle_variable, stated_calibration
    paper = ('This leads to the following formula for the relationship between CN values and viral genome load: '
             'log10V=11.35−0.25CN where V and CN denote the load. Similarly for saliva: log10V=14.24−0.28Ct here.')
    assert cycle_variable('Nasal_CN') == 'CN' and cycle_variable('Saliva_Ct') == 'CT'
    intercept, slope, quote = stated_calibration(paper, 'CN')
    assert (intercept, slope) == ('11.35', '-0.25') and 'CN values' in quote
    assert stated_calibration(paper, 'CT')[:2] == ('14.24', '-0.28')
    assert stated_calibration(paper, 'CQ') is None


def test_cn_is_a_ct_unit():
    from agent.extraction import canonical_value
    assert canonical_value('Units', 'CN') == 'Ct'


def test_table_header_quote_that_is_a_paper_sentence_is_accepted_as_paper_evidence(extraction_case):
    # The mapper tagged a paper-stated anchor ('days from clinical diagnosis') as table_header even
    # though it is not the raw header. Because the quote is a verbatim paper sentence, it is accepted
    # as paper evidence instead of blocking (s41467-025-61553 cow-H5N1 failure).
    import hashlib
    root, bundle, plan, record = _rewrite(
        extraction_case, b'id,Day,load\na,0,12\na,2,15\nb,0,22\nb,3,25\n')
    record['data_access']['sources'][0]['columns'] = bundle['artifacts'][0]['source']['columns'] = \
        {'individual_id': 'id', 'time': 'Day', 'measurement': 'load'}
    anchor = 'Viral loads are reported as days from clinical diagnosis for each cow.'
    paper = PAPER + ' ' + anchor
    bundle['paper']['sha256'] = hashlib.sha256(paper.encode()).hexdigest()
    for binding in plan['fields'].values():
        if binding.get('quote') == PAPER:
            binding['quote'] = paper
    plan['fields']['TimeDays'] = {'column': 'Day'}
    plan.update(time_unit='days', time_anchor='clinical diagnosis',
                time_quote='days from clinical diagnosis', time_quote_source='table_header')
    result = extract(ExtractionPlan.model_validate(plan), bundle, root, paper, record, [])
    assert [r['TimeDays'] for r in result['rows']] == ['0', '2', '0', '3']


def test_repeat_ids_differ_for_different_per_row_sources(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = (b'id,hours,load,site\n'
           b'a,0,12,left\na,0,13,left\na,0,14,right\na,0,15,right\nb,0,20,left\nb,24,21,left\n'
           b'b,48,22,left\nb,72,23,left\nc,0,30,left\nc,24,31,left\nc,48,32,left\nc,72,33,left\n')
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    plan['fields']['SampleSource'] = {'column': 'site'}
    rows = run(extraction_case)['rows']
    ids = [r['SampleID'] for r in rows if r['SampleID']]
    assert len(ids) == len(set(ids)) == 4 and any('_left_' in i for i in ids) and any('_right_' in i for i in ids)


def test_time_labels():
    from agent.extraction import time_label
    assert time_label('1 DPI', 'days') == '1' and time_label('Day 3', 'days') == '3'
    assert time_label('D-2', 'days') == '-2' and time_label('12 hpi', 'hours') == '12'
    assert time_label('Pre-challenge', 'days') is None and time_label('12 hpi', 'days') is None


def test_labelled_times_are_read_and_unparsable_ones_listed(extraction_case):
    root, bundle, plan, record = extraction_case
    raw = b'id,hours,load\na,0 hpi,12\na,24 hpi,15\nb,Pre-challenge,20\nb,0 hpi,22\nb,24 hpi,25\n'
    (root / 'data.csv').write_bytes(raw)
    bundle['artifacts'][0]['sha256'] = plan['artifact_sha256'] = hashlib.sha256(raw).hexdigest()
    result = run(extraction_case)
    assert len(result['rows']) == 4
    warnings = result['report'].get('warnings', [])
    assert any('time labels read as hours' in w for w in warnings) and any("'Pre-challenge'" in w for w in warnings)
