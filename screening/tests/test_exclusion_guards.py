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
    assert exclusion_issue('granularity', 'aggregate', methods, PAPER, {}) is None
    intro = [{'quote': 'However, all analyses were based on a single viremia value per individual.'}]
    assert exclusion_issue('granularity', 'individual_longitudinal', intro, PAPER, {}) is None


def test_granularity_exclusion_conflicting_with_a_verified_relevant_source():
    state = {'tool_log': [{'id': 'locator-0-4', 'tool': 'verify_data_access', 'result': {'status': 'verified'}}],
             'source_reviews': {'locator-0-4': {'status': 'relevant'}}}
    issue = exclusion_issue('granularity', 'aggregate', [{'quote': 'Patients returned each day for 7 days.'}], PAPER, state)
    assert 'locator-0-4' in issue


def test_no_data_requires_a_finished_inspection():
    budget = {'inspection': {'status': 'budget_limited', 'previews': []}}
    assert 'budget_limited' in exclusion_issue('data_exists', 'no', [{'tool_call_id': 'locator-0-1'}], PAPER, budget)
    unseen = {'inspection': {'status': 'complete', 'previews': [
        {'url': 'u', 'file': 'f.xlsx', 'sheet': 'Fig_2a', 'sheets': ['Fig_2a', 'Fig_4b', 'Fig_4c']}]}}
    assert '2 workbook sheets' in exclusion_issue('data_exists', 'no', [{'tool_call_id': 'x'}], PAPER, unseen)
    done = {'inspection': {'status': 'complete', 'previews': [{'url': 'u', 'file': 'f.csv'}]}}
    assert exclusion_issue('data_exists', 'no', [{'tool_call_id': 'x'}], PAPER, done) is None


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
