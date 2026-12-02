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


def test_model_schema_names_fields_and_requires_paper_interpretations():
    from jsonschema import Draft202012Validator
    from agents.common.interpretation import CONTEXT_SCHEMA, VALUE_FIELDS, model_context_schema
    strict = Draft202012Validator(model_context_schema())
    good = context()
    good['bindings'].update(IndivID={'column': 'id', 'quote': 'id', 'scope': 'selected_source'},
                            BiomarkerQuantity={'column': 'load', 'quote': 'load', 'scope': 'selected_source'})
    assert not list(strict.iter_errors(good))
    assert not list(Draft202012Validator(CONTEXT_SCHEMA).iter_errors(good))   # still a valid stored context
    roles = context(); roles['bindings']['measurement'] = {'column': 'load', 'quote': 'load', 'scope': 'selected_source'}
    assert list(strict.iter_errors(roles))                                     # column roles are not KB fields
    missing = context(); del missing['bindings']['Units']
    assert list(strict.iter_errors(missing))
    header_as_value = context(); header_as_value['bindings']['BiomarkerQuantity'] = {'value': 'CtT1', 'quote': 'CtT1', 'scope': 'selected_source'}
    assert list(strict.iter_errors(header_as_value))
    both = context(); both['bindings']['Units'] = {'value': 'Ct', 'column': 'Ct', 'quote': PAPER, 'scope': 'current_cohort'}
    assert list(strict.iter_errors(both))
    assert set(model_context_schema()['properties']['bindings']['required']) == set(VALUE_FIELDS)


def test_wide_tables_may_omit_column_bindings():
    from jsonschema import Draft202012Validator
    from agents.common.interpretation import model_context_schema
    assert not list(Draft202012Validator(model_context_schema()).iter_errors(context()))


def test_ready_requires_each_value_stated_in_its_own_quote_and_anchor_in_time_quote():
    c = context()
    c['bindings']['IndivSpecies']['quote'] = 'This cohort measured Influenza in nasal samples with RT-PCR.'   # no species
    c['time_anchor'] = 'symptom onset'                                                                     # not in time_quote
    issues = assess(c, {}, PAPER + ' This cohort measured Influenza in nasal samples with RT-PCR.')['issues']
    assert 'fields.IndivSpecies: quote does not state the value' in issues
    assert 'time_anchor: reference event is not stated in the time quote' in issues


def test_values_are_canonicalized_to_the_kb_vocabulary():
    from agents.common.interpretation import canonicalize_values
    from agents.common.vocabulary import canonical_value, supporting_term
    assert canonical_value('Units', 'Ct (cycle threshold)') == 'Ct'
    assert canonical_value('Units', 'cycle threshold') == 'Ct'
    assert canonical_value('Biomarker', 'Viral load') == 'pathogen load'
    assert canonical_value('Pathogen', 'Something new') == 'Something new'
    assert supporting_term('Units', 'Ct', 'Cycle threshold values were recorded') == 'Cycle threshold'
    c = context(); c['bindings']['Units']['value'] = 'Ct (cycle threshold)'
    assert canonicalize_values(c)['bindings']['Units']['value'] == 'Ct'
    assert c['bindings']['Units']['value'] == 'Ct (cycle threshold)'   # input not mutated


def test_generic_people_words_state_human_unless_animals_are_described():
    from agents.common.vocabulary import supporting_term
    assert supporting_term('IndivSpecies', 'Human', 'Participants provided daily anterior nasal swabs.') == 'Participants'
    assert supporting_term('IndivSpecies', 'Human', 'Patients were sampled every other day.') == 'Patients'
    assert supporting_term('IndivSpecies', 'Human', 'Each cow (patient) was sampled daily.') is None
    assert supporting_term('IndivSpecies', 'Human', 'Patients were sampled daily.', context_text='Dairy herd in Texas') is None
    assert supporting_term('IndivSpecies', 'Human', 'Healthy human volunteers were inoculated.') == 'human'


def test_slash_alternatives_canonicalize_but_unit_ratios_do_not():
    from agents.common.vocabulary import canonical_value
    assert canonical_value('Units', 'Ct/Cq') == 'Ct'
    assert canonical_value('Units', 'copies/mL') == 'copies/mL'          # a ratio unit is already canonical


REPAIR_PAPER = ('We followed 60 participants with daily swabs. The presence of SARS-CoV-2 was confirmed through '
                'RTqPCR as described previously. Samples were not tested by culture in humans. '
                'Viral genome load was measured in nasal swabs.')


def repair_context(**changes):
    c = {'cohort': 'cohort', 'cohort_quote': REPAIR_PAPER, 'origin': 'primary', 'source_doi': '', 'raw_scale': 'cycle_threshold',
         'raw_units': 'Ct', 'time_unit': 'days', 'time_anchor': 'Time relative to the lowest observed values',
         'time_quote': 'We followed 60 participants with daily swabs.', 'issues': [], 'bindings': {
             'AssayType': {'value': 'RT-qPCR', 'quote': 'We followed 60 participants with daily swabs.', 'scope': 'current_cohort'},
             'Biomarker': {'value': 'Nasal_Ct', 'quote': 'Nasal_Ct', 'scope': 'selected_source'}}}
    c.update(changes)
    return c


def test_repair_snaps_quotes_to_sentences_that_state_the_value():
    from agents.common.interpretation import repair_quotes
    fixed, items = repair_quotes(repair_context(), REPAIR_PAPER, {'measurement': 'Nasal_Ct', 'time': 'Time'})
    assert fixed['bindings']['AssayType']['value'] == 'RT-qPCR'                    # value unchanged
    assert 'RTqPCR' in fixed['bindings']['AssayType']['quote']                     # hyphen optional
    assert fixed['bindings']['Biomarker']['value'] == 'pathogen load'              # column name is not a biomarker
    assert 'Viral genome load' in fixed['bindings']['Biomarker']['quote']
    assert fixed['time_anchor'] == 'unstated' and fixed['time_quote'] == 'Time' and fixed['time_quote_source'] == 'table_header'
    assert 'AssayType quote' in items and 'Biomarker value' in items and 'time basis' in items


def test_repair_never_uses_a_negated_sentence():
    from agents.common.interpretation import snap_binding_quotes
    c = repair_context(); c['bindings'] = {'IndivSpecies': {'value': 'Human', 'quote': 'x' * 20, 'scope': 'current_cohort'}}
    fixed, _ = snap_binding_quotes(c, REPAIR_PAPER)
    assert 'not tested' not in fixed['bindings']['IndivSpecies']['quote']


def test_snapping_prefers_a_sentence_over_a_heading():
    from agents.common.interpretation import snap_binding_quotes
    paper = 'Viral genome load calibration - saliva samples\n\nViral genome load in saliva was measured daily for each participant.'
    c = repair_context(); c['bindings'] = {'Biomarker': {'value': 'pathogen load', 'quote': 'x' * 20, 'scope': 'current_cohort'}}
    fixed, _ = snap_binding_quotes(c, paper)
    assert fixed['bindings']['Biomarker']['quote'].startswith('Viral genome load in saliva was measured')


def test_snapping_never_quotes_the_reference_list():
    from agents.common.interpretation import snap_binding_quotes
    paper = ('Saliva samples were collected daily from each participant.\n\n## References\n\n'
             'SavelaES SARS-CoV-2 is detectable using sensitive RNA saliva testing days before viral load reaches detection.')
    c = repair_context(); c['bindings'] = {'Biomarker': {'value': 'pathogen load', 'quote': 'x' * 20, 'scope': 'current_cohort'}}
    fixed, snapped = snap_binding_quotes(c, paper)
    assert 'SavelaES' not in fixed['bindings']['Biomarker']['quote'] and snapped == []


def test_figure_alignment_is_not_a_time_anchor():
    from agents.common.interpretation import assess, repair_quotes
    paper = PAPER + " For each person, the points were shifted horizontally so that the peak sits at day 0."
    c = context(); c.update(time_anchor='day 0', time_quote='For each person, the points were shifted horizontally so that the peak sits at day 0.')
    assert any('figure was aligned' in i for i in assess(c, {}, paper)['issues'])
    fixed, items = repair_quotes(c, paper, {'time': 'TestDateIndex'})
    assert fixed['time_anchor'] == 'unstated' and fixed['time_quote'] == 'TestDateIndex' and 'time basis' in items


def test_biomarker_outside_vocabulary_takes_the_value_its_quote_states():
    from agents.common.interpretation import biomarker_from_quote
    quote = 'a peak Ct value 0.75 higher than baseline individuals, corresponding to a lower peak viral load.'
    for wrong in ('SARS-CoV-2', 'cycle threshold (Ct)'):
        ctx = {'bindings': {'Biomarker': {'value': wrong, 'quote': quote}}}
        assert biomarker_from_quote(ctx)['bindings']['Biomarker']['value'] == 'pathogen load'
    unrelated = {'bindings': {'Biomarker': {'value': 'SARS-CoV-2', 'quote': 'Swabs were tested by RT-PCR.'}}}
    assert biomarker_from_quote(unrelated) == unrelated


def test_time_anchor_stops_at_a_covariate_list():
    from agents.common.interpretation import snap_time_quote
    paper = 'Models adjusted for days since symptom onset, study site, age, sex, and number of vaccine doses received.'
    ctx = {'time_unit': 'days', 'time_anchor': 'days since symptom onset', 'time_quote': 'reported interval since symptom onset'}
    out, snapped = snap_time_quote(ctx, paper)
    assert snapped and out['time_anchor'] == 'symptom onset'
    assert out['time_quote'] == 'days since symptom onset' and out['time_quote'] in paper


def test_biomarker_value_containing_one_kb_term_is_canonical():
    from agents.common.vocabulary import canonical_value
    assert canonical_value('Biomarker', 'SARS-CoV-2 viral load') == 'pathogen load'
    assert canonical_value('Biomarker', 'IgG titer') == 'IgG titer'
    assert canonical_value('AssayType', 'RT-PCR and culture') == 'RT-PCR and culture'   # only Biomarker


def test_a_quote_that_denies_the_value_is_not_evidence():
    from agents.common.vocabulary import supporting_term
    denied = 'This work was approved as "research not involving human subjects" by the Institutional Review Board'
    assert supporting_term('IndivSpecies', 'Human', denied) is None
    assert supporting_term('IndivSpecies', 'Human', 'Samples from non-human primates were tested.') is None
    assert supporting_term('IndivSpecies', 'Human', 'No symptoms were reported in human participants.') == 'human'
    assert supporting_term('IndivSpecies', 'Human', 'Human participants were enrolled.') == 'Human'


def test_date_time_column_gives_way_to_a_since_offset_column():
    from agents.common.interpretation import header_time_basis, offset_time_column
    assert header_time_basis('t_since_first_pos') == ('days', 'first pos')
    header = ['id', 'swab_date', 'ct_value', 't_since_first_pos', 't_since_last_dose']
    rows = [['1', '2022-02-10', '40', '-7', '46'], ['1', '2022-02-17', '25', '0', '46'],
            ['2', '2022-03-01', '30', '0', '10'], ['2', '2022-03-04', '20', '3', '10']]
    assert offset_time_column({'time': 'swab_date'}, header, rows, 'id') == ('t_since_first_pos', 'days', 'first pos')
    assert offset_time_column({'time': 't_since_first_pos'}, header, rows, 'id') is None   # already numeric


def test_header_declared_time_basis_is_ready():
    from agents.common.interpretation import snap_time_quote
    ctx = {'time_unit': 'days', 'time_anchor': 'unstated', 'time_quote': 'swab', 'time_quote_source': 'paper'}
    out, _ = snap_time_quote({**ctx, 'time_anchor': 'exposure', 'time_quote': 'tested'}, 'No time phrase here.', 't_since_first_pos')
    assert (out['time_anchor'], out['time_quote'], out['time_quote_source']) == ('first pos', 't_since_first_pos', 'table_header')
    kept, changed = snap_time_quote({'time_unit': 'days', 'time_anchor': 'first pos',
                                     'time_quote': 't_since_first_pos', 'time_quote_source': 'table_header'}, '', 't_since_first_pos')
    assert not changed


def test_qpcr_states_rt_qpcr_only_for_an_rna_virus():
    from agents.common.vocabulary import supporting_term
    quote = 'Viral densities were measured by quantitative PCR [qPCR] in daily duplicate oropharyngeal swab eluates.'
    assert supporting_term('AssayType', 'RT-qPCR', quote) is None                      # no pathogen known
    assert supporting_term('AssayType', 'RT-qPCR', quote, bound={'Pathogen': 'SARS-CoV-2'})
    assert supporting_term('AssayType', 'RT-qPCR', quote, bound={'Pathogen': 'Mpox'}) is None   # DNA virus


def test_log10_genomes_per_ml_is_log10_copies():
    from agents.common.vocabulary import canonical_value, supporting_term
    assert canonical_value('Units', 'log10 genomes/mL') == 'log10(copies/mL)'
    assert supporting_term('Units', 'log10(copies/mL)', 'transform the observed Ct values into log10 genomes per mL')


def test_plural_forms_state_the_value():
    from agents.common.vocabulary import supporting_term
    assert supporting_term('SampleSource', 'nasopharyngeal swab', 'Samples were nasopharyngeal swabs.')


def test_value_the_paper_never_states_takes_the_one_its_quote_states():
    from agents.common.interpretation import correct_contradicted_values
    paper = 'Viral RNA load was quantified daily by RT-PCR. Swabs were taken daily.'
    ctx = {'bindings': {'AssayType': {'value': 'RT-qPCR', 'quote': 'Viral RNA load was quantified daily by RT-PCR.'}}}
    out, fixed = correct_contradicted_values(ctx, paper)
    assert fixed == ['AssayType'] and out['bindings']['AssayType']['value'] == 'RT-PCR'
    # the paper states the original value somewhere: leave it for review
    out, fixed = correct_contradicted_values(ctx, paper + ' Some samples used RT-qPCR.')
    assert not fixed


def test_screening_records_the_header_row_below_a_title():
    import sys
    sys.path.insert(0, 'agents/screening')
    from core.data_access import verify_table
    head = [[None, 'Viral RT-qPCR (TCID50 equivalent/ml)', None], ['DAY', 'Cow 1', 'Cow 2'],
            ['1', '10', '20'], ['2', '30', '40']]
    result = verify_table(head, {'file': 'x.xlsx'}, {'individual_id': '(each column is an individual)',
                                                      'time': 'DAY', 'measurement': '(each column is an individual)'}, 'read_spreadsheet')
    assert result['location']['row_offset'] == 1


def test_exact_quote_ignores_letter_case_only():
    from agents.common.interpretation import exact
    paper = 'Viral loads in samples of seven participants who became SARS-CoV-2 positive during study participation.'
    assert exact('Seven participants who became SARS-CoV-2 positive during study participation', paper)
    assert not exact('Eight participants who became SARS-CoV-2 positive during study participation', paper)


def test_value_the_paper_never_states_takes_the_papers_only_value():
    from agents.common.interpretation import correct_contradicted_values
    paper = ('Viral RNA was extracted from nasopharyngeal swabs and analysed by RT-PCR, returning Ct values. '
             'The model generated Ct values. Older people had more prior antigen exposures to vaccination.')
    ctx = {'bindings': {'AssayType': {'value': 'RT-qPCR', 'quote': 'The model generated Ct values.'}}}
    out, fixed = correct_contradicted_values(ctx, paper)
    assert fixed == ['AssayType'] and out['bindings']['AssayType']['value'] == 'RT-PCR'
    two = paper + ' Antigen testing gave Ct values too.'
    assert not correct_contradicted_values(ctx, two)[1]   # two other values: leave it for review


def test_structural_evidence_header_units_and_load_convention():
    from agents.common.interpretation import evidence_by_structure, biomarker_from_units
    columns = {'measurement': 'ct_pcr'}
    units = {'value': 'Ct', 'quote': 'ct_pcr'}
    assert evidence_by_structure('Units', units, {}, columns)
    assert not evidence_by_structure('Units', {'value': 'copies/mL', 'quote': 'ct_pcr'}, {}, columns)
    assert evidence_by_structure('Biomarker', {'value': 'pathogen load', 'quote': 'x'}, {'Units': units}, columns)
    assert not evidence_by_structure('Biomarker', {'value': 'pathogen load', 'quote': 'x'}, {'Units': {'value': 'PFU/mL'}}, columns)
    ctx, changed = biomarker_from_units({'bindings': {'Biomarker': {'value': 'viral RNA', 'quote': 'q'}, 'Units': units}})
    assert changed and ctx['bindings']['Biomarker']['value'] == 'pathogen load'


def test_a_sentence_listing_several_values_is_not_evidence_for_one():
    from agents.common.interpretation import states_several
    assert states_several('SampleSource', 'Milk, nasal swab, blood, urine, and fecal samples were collected.')
    assert not states_several('SampleSource', 'Daily nasal swabs were collected.')


def test_genome_equivalents_are_genome_copies():
    from agents.common.vocabulary import canonical_value
    assert canonical_value('Units', 'genome equivalents (GE) per ml') == 'copies/mL'
    assert canonical_value('Units', 'log10(GE per ml)') == 'log10(copies/mL)'


def test_a_list_of_serotypes_is_the_pathogen():
    from agents.common.vocabulary import canonical_value
    assert canonical_value('Pathogen', 'DENV-1, DENV-2, DENV-3, DENV-4') == 'Dengue'
    assert canonical_value('Pathogen', 'SARS-CoV-2 and influenza') == 'SARS-CoV-2 and influenza'   # two pathogens: unchanged


def test_pathogen_reference_drives_vocabulary_and_rules():
    from agents.common import pathogens
    from agents.common.vocabulary import canonical_value, supporting_term
    assert canonical_value('Pathogen', 'WNV') == 'West Nile virus'
    q = 'Viral loads were measured by quantitative PCR [qPCR].'
    assert supporting_term('AssayType', 'RT-qPCR', q, bound={'Pathogen': 'SARS-CoV-2'})        # RNA virus
    assert supporting_term('AssayType', 'RT-qPCR', q, bound={'Pathogen': 'Mpox'}) is None      # DNA virus
    assert pathogens.has_vectors('West Nile virus') and not pathogens.has_vectors('SARS-CoV-2')
    assert pathogens.host_warning('Influenza', 'Cattle') is None
    assert 'not among the reference hosts' in pathogens.host_warning('SARS-CoV-2', 'Cattle')
    assert 'Culex' in pathogens.context(['WNV'])


def test_mentioned_pathogens_scope_prompt_background():
    from agents.common import pathogens
    assert pathogens.mentioned('SARS‐CoV‐2 viral dynamic modeling') == ['SARS-CoV-2']   # Unicode hyphens
    assert pathogens.mentioned('Comparing influenza and RSV viral dynamics') == ['Influenza', 'RSV']
    assert pathogens.mentioned('Viral kinetics of H5N1 infections in dairy cattle') == ['Influenza']
    assert pathogens.mentioned('a model of superspreading') == []
    assert pathogens.mentioned('the rsv and hiv folders') == []          # short aliases are case-sensitive
    assert pathogens.mentioned('HIV-1 viral load') == ['HIV']


def test_pathogen_context_names_the_pathogen_type():
    from agents.common import pathogens
    assert ': RNA virus (Flaviviridae)' in pathogens.context(['WNV'])
    staph = pathogens.context(['Staphylococcus aureus'])
    assert 'bacterium (Staphylococcaceae)' in staph and 'virus' not in staph.split('\n', 1)[1]
    assert 'parasite (Plasmodiidae)' in pathogens.context(['Plasmodium'])
    untyped = {'Example': {'genome': 'DNA', 'family': 'Examplidae', 'aliases': []}}
    original = pathogens.reference
    try:
        pathogens.reference = lambda path=None: untyped
        assert 'DNA pathogen (Examplidae)' in pathogens.context()
    finally:
        pathogens.reference = original


def test_unit_spelling_variants():
    from agents.common.vocabulary import canonical_value
    assert canonical_value('Units', 'log-10 copies/ml') == 'log10(copies/mL)'
    assert canonical_value('Units', 'copies per mL') == 'copies/mL'
