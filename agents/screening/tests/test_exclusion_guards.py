"""Exclusions must rest on this study's evidence, and 'no data' needs a finished inspection."""
from core.data_access import WIDE, verify_table
from core.steps import exclusion_issue

PAPER = {'text': '# Dengue viremia kinetics\n\n## Abstract\nWe pooled 2340 patients with daily viremia measurements.\n'
                 '### eLife assessment\nThis important study uses a single measurement per patient.\n'
                 '## Introduction\nHowever, all analyses were based on a single viremia value per individual.\n'
                 '## Methods\nPatients returned each day for 7 days.\n'}


def test_exclusion_quoted_only_from_introduction_or_review_text_is_rejected():
    for quote in ('However, all analyses were based on a single viremia value per individual.',
                  'This important study uses a single measurement per patient.'):
        issue = exclusion_issue('granularity', 'individual_single_timepoint', [{'quote': quote}], PAPER, {})
        assert issue and 'background or other work' in issue


def test_exclusion_from_this_studys_sections_and_non_exclusions_pass():
    methods = [{'quote': 'Patients returned each day for 7 days.'}]
    assert exclusion_issue('granularity', 'aggregate', methods, PAPER, {}) is None   # 'day' sampling wording
    intro = [{'quote': 'However, all analyses were based on a single viremia value per individual.'}]
    assert exclusion_issue('granularity', 'individual_longitudinal', intro, PAPER, {}) is None


def test_granularity_exclusion_conflicts_with_any_verified_source():
    # Source review never runs for excluded papers, so verification alone is the conflict.
    state = {'tool_log': [{'id': 'locator-0-4', 'tool': 'verify_data_access', 'result': {'status': 'verified'}}]}
    issue = exclusion_issue('granularity', 'aggregate', [{'quote': 'Patients returned each day for 7 days.'}], PAPER, state)
    assert 'locator-0-4' in issue


STATEMENT = {'text': PAPER['text'] + '## Data availability\nIndividual-level data are not available.\n'}


def test_no_data_requires_an_explicit_statement_and_a_finished_inspection():
    done = {'inspection': {'status': 'complete', 'previews': [{'url': 'u', 'file': 'f.csv'}]}}
    # Failed searches or rejected figures (tool evidence only) never establish absence.
    assert 'explicit statement' in exclusion_issue('data_exists', 'no', [{'tool_call_id': 'x'}], PAPER, done)
    stated = [{'quote': 'Individual-level data are not available.'}]
    assert exclusion_issue('data_exists', 'no', stated, STATEMENT, done) is None
    budget = {'inspection': {'status': 'budget_limited', 'previews': []}}
    assert 'budget_limited' in exclusion_issue('data_exists', 'no', stated, STATEMENT, budget)
    unseen = {'inspection': {'status': 'complete', 'previews': [
        {'url': 'u', 'file': 'f.xlsx', 'sheet': 'Fig_2a', 'sheets': ['Fig_2a', 'Fig_4b', 'Fig_4c']}]}}
    assert '2 workbook sheets' in exclusion_issue('data_exists', 'no', stated, STATEMENT, unseen)


def test_granularity_exclusion_needs_a_quote_about_sampling():
    paper = {'text': PAPER['text'] + '## Methods\nNo statistical methods were used to predetermine sample size.\n'
                                     'Each patient contributed one sample at admission.\n'}
    vague = [{'quote': 'No statistical methods were used to predetermine sample size.'}]
    assert 'how often' in exclusion_issue('granularity', 'individual_single_timepoint', vague, paper, {})
    clear = [{'quote': 'Each patient contributed one sample at admission.'}]
    assert exclusion_issue('granularity', 'individual_single_timepoint', clear, paper, {}) is None


WIDE_SHEET = [[None, 'Viral RT-qPCR (TCID50 equivalent/ml)', None, None],
              ['DAY', 'Cow #4 HL', 'Cow #4 FL', 'Cow #11 HL'],
              ['1', '1.2E+05', '0', '3.4E+04'], ['2', '5.6E+06', '2.0E+03', '7.1E+05'], ['3', '4.4E+06', 'ND', '1.0E+06']]


def test_wide_table_with_title_row_verifies_individual_columns():
    result = verify_table(WIDE_SHEET, {'file': 'source.xlsx', 'sheet': 'Fig_4b'},
                          {'individual_id': WIDE, 'time': 'DAY', 'measurement': WIDE}, 'read_spreadsheet')
    assert result['status'] == 'verified' and result['layout'] == 'wide'
    assert 'Cow #4 HL' in result['columns']['individual_id']
    assert result['columns']['measurement'] == 'Viral RT-qPCR (TCID50 equivalent/ml)'


def test_wide_table_with_text_categories_or_wrong_time_column_stays_unverified():
    text = [['DAY', 'Cow #4', 'Cow #6'], ['-1', 'LH- RH-', 'negative'], ['0', 'ND', 'ND']]
    assert verify_table(text, {}, {'individual_id': WIDE, 'time': 'DAY', 'measurement': WIDE}, 'x')['status'] == 'unverified'
    assert verify_table(WIDE_SHEET, {}, {'individual_id': WIDE, 'time': 'Day', 'measurement': WIDE}, 'x')['status'] == 'unverified'


def test_long_table_below_a_title_row_still_verifies():
    head = [['Supplementary Table 2'], ['id', 'day', 'copies/mL'], ['A', 0, 100], ['A', 1, 10]]
    result = verify_table(head, {}, {'individual_id': 'id', 'time': 'day', 'measurement': 'copies/mL'}, 'read_csv')
    assert result['status'] == 'verified'


def test_wide_layout_rejects_variable_headers_and_sentence_fragments():
    long_as_wide = [['Study', 'Code', 'Age', 'Sex', 'Viremia'], ['A', 'P1', '12', 'M', '5.1'],
                    ['A', 'P1', '12', 'M', '4.2'], ['A', 'P2', '30', 'F', '6.0']]
    mapping = {'individual_id': WIDE, 'time': 'Study', 'measurement': WIDE}
    result = verify_table(long_as_wide, {}, mapping, 'read_csv')
    assert result['status'] == 'unverified' and 'look like variables' in result['reason']
    fragments = [['Day', 'A negative sample for each analyte tested, will be displayed as half', 'IL-6'],
                 ['1', '2', '3'], ['2', '4', '5']]
    assert verify_table(fragments, {}, {'individual_id': WIDE, 'time': 'Day', 'measurement': WIDE}, 'x')['status'] == 'unverified'


def test_study_design_sentences_describe_aggregate_data():
    paper = {'text': '## Results\nThe studies we included in the meta-analysis had a moderate risk of bias.\n'}
    quote = [{'quote': 'The studies we included in the meta-analysis had a moderate risk of bias.'}]
    assert exclusion_issue('granularity', 'aggregate', quote, paper, {}) is None


def _excluding_state(facts):
    from core.schema import FACT_OWNER
    from core.steps import init_state
    from core.tools import ToolBox
    from core.paper import load_paper
    box = ToolBox(load_paper('p3'), 'locator', 0)
    call = box.call('read_section', {'name': 'Data availability'})
    state = init_state('p3')
    state.update(tool_log=box.calls, inspection={'status': 'complete', 'previews': []},
                 necessary={}, unresolved=[])
    state['facts'] = {k: {'value': v, 'owner': FACT_OWNER[k],
                          'evidence': [{'tool_call_id': call['id']}] if q is None else [{'quote': q}]}
                      for k, (v, q) in facts.items()}
    return state


def test_unstated_data_absence_does_not_block_an_exclusion_it_does_not_decide():
    # Holmdahl 2021: in_domain=no decides R1; data_exists=no (no explicit statement) used to force
    # re-plans until the gate turned the exclusion into DME without the Critic ever reviewing it.
    from types import SimpleNamespace
    from config import Config
    from core.steps import after_verifier, verifier
    state = _excluding_state({
        'in_domain': ('no', 'We develop a target-cell-limited model of influenza infection and estimate the viral clearance rate.'),
        'empirical': ('model_only', 'No new samples were collected for this work.'),
        'granularity': ('unknown', 'Parameters were estimated with a hierarchical Bayesian approach.'),
        'data_exists': ('no', None), 'access': ('unknown', None), 'kb_relation': ('new', None)})
    update = verifier(state, SimpleNamespace(cfg=Config()))
    assert update['label'] == 'NA' and update['rule'].startswith('R1')
    assert update['unsupported'] == []
    assert 'not deciding this exclusion: data_exists' in update['trace'][0]
    assert after_verifier({**state, **update}, Config()) == 'critic'


def test_an_unsupported_deciding_fact_still_blocks_the_exclusion():
    from types import SimpleNamespace
    from config import Config
    from core.steps import verifier
    state = _excluding_state({
        'in_domain': ('no', 'A sentence that this paper never contains.'),
        'empirical': ('model_only', 'No new samples were collected for this work.'),
        'granularity': ('unknown', 'Parameters were estimated with a hierarchical Bayesian approach.'),
        'data_exists': ('no', None), 'access': ('unknown', None), 'kb_relation': ('new', None)})
    update = verifier(state, SimpleNamespace(cfg=Config()))
    assert update['label'] == 'DME'
    assert [u['fact'] for u in update['unsupported']] == ['in_domain']
