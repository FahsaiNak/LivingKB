"""Access policy regressions: public extraction is DE, uncertainty is reviewed."""
from types import SimpleNamespace

import pytest

from config import Config
from core.rules import derive_label
from core.steps import gate, init_state
from core.tools import ToolBox
from core.paper import load_paper

from core.schema import NECESSARY_FIELDS

FIELDS = {k: 'present' for k in NECESSARY_FIELDS}

BASE = dict(in_domain='yes', empirical='new_data', granularity='individual_longitudinal',
            data_exists='yes', access='public', kb_relation='new')


@pytest.mark.parametrize('changes,fields,label', [
    ({}, FIELDS, 'DE'),
    ({'access': 'on_request'}, FIELDS, 'DE-NEA'),
    ({'access': 'unknown'}, FIELDS, 'DE-NEA'),
    ({'data_exists': 'maybe', 'access': 'unknown'}, FIELDS, 'DME'),
    ({'granularity': 'unknown'}, FIELDS, 'DME'),
    ({}, {**FIELDS, 'Units': 'missing'}, 'DME'),
    ({'granularity': 'individual_single_timepoint'}, FIELDS, 'NA'),
    ({'granularity': 'aggregate'}, FIELDS, 'NA'),
    ({'empirical': 'model_only'}, FIELDS, 'MO'),
    ({'empirical': 'reuses_others'}, FIELDS, 'DME'),
    ({'empirical': 'reuses_others', 'access': 'on_request'}, FIELDS, 'DME'),
    ({'empirical': 'reuses_others', 'access': 'unknown'}, FIELDS, 'DME'),
    ({'kb_relation': 'same_cohort'}, FIELDS, 'DME'),
])
def test_access_policy(changes, fields, label):
    assert derive_label({**BASE, **changes}, fields)[0] == label


def test_dme_always_requests_curator():
    state = init_state('p1')
    state.update(label='DME', rule='uncertain', critic_agreed=True)
    assert gate(state, SimpleNamespace(cfg=Config()))['escalate_reasons']


def test_public_table_verification_reads_values_and_records_handoff():
    box = ToolBox(load_paper('p1'), 'locator', 0)
    result = box.call('verify_data_access', dict(url='https://github.com/example-lab/ferret-shedding',
        file='shedding_per_animal.csv', id_column='animal_id', time_column='day',
        value_column='log10_copies_per_mL'))['result']
    assert result['status'] == 'verified'
    assert result['access'] == 'public'
    assert result['method_status'] == 'preview_verified'
    assert result['extraction_method'] == 'read_csv'
    assert result['location']['file'] == 'shedding_per_animal.csv'


def test_pool_table_does_not_verify_individual_kinetics():
    box = ToolBox(load_paper('p5'), 'locator', 0)
    result = box.call('verify_data_access', dict(url='https://github.com/example-lab/wnv-pools',
        file='pools_by_week.csv', id_column='mosquito_id', time_column='epi_week',
        value_column='ct'))['result']
    assert result.get('status') != 'verified'


def test_filename_listing_cannot_verify_public_access():
    from core.data_access import assess_access
    calls = [{'id': 'locator-0-1', 'tool': 'list_repo_files', 'result': {'files': ['data.xlsx']}}]
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'public',
             'evidence': [{'tool_call_id': 'locator-0-1'}]}}
    result = assess_access(facts, calls)
    assert result['issues']
    assert result['status'] != 'verified'


def test_on_request_conflicting_with_verified_public_table_is_rejected():
    from core.data_access import assess_access
    box = ToolBox(load_paper('p1'), 'locator', 0)
    call = box.call('verify_data_access', dict(url='https://github.com/example-lab/ferret-shedding',
        file='shedding_per_animal.csv', id_column='animal_id', time_column='day',
        value_column='log10_copies_per_mL'))
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'on_request',
             'evidence': [{'tool_call_id': call['id']}]}}
    assert assess_access(facts, box.calls)['issues']


def test_public_declaration_cannot_be_called_on_request():
    from core.data_access import assess_access
    calls = [{'id': 'locator-0-1', 'tool': 'read_section',
              'result': 'All data are included in the source data file.'}]
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'on_request',
             'evidence': [{'tool_call_id': 'locator-0-1'}]}}
    assert assess_access(facts, calls)['issues']


def test_contact_fallback_does_not_invent_author_promise():
    from core.data_access import assess_access
    calls = [{'id': 'locator-0-1', 'tool': 'find_data_links',
              'result': {'links': [], 'data_availability_statement': None}}]
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'unknown',
             'evidence': [{'tool_call_id': 'locator-0-1'}]}}
    result = assess_access(facts, calls)
    assert result['access'] == 'on_request'
    assert result['contact_basis'] == 'no_public_route_established'
    assert not result['issues']


def test_missing_required_fields_are_uncertain_even_if_dictionary_is_partial():
    assert derive_label(BASE, {'Pathogen': 'present'})[0] == 'DME'


def test_figure_location_does_not_claim_visual_method_verification():
    from core.data_access import assess_access
    quote = 'Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.'
    box = ToolBox(load_paper('p1'), 'locator', 0)
    call = box.call('verify_data_access', dict(section='Results', figure='Figure 2', relevance_quote=quote))
    assert call['result']['status'] == 'source_verified'
    assert call['result']['method_status'] == 'suggested'
    result = assess_access({'data_exists': {'value': 'yes'}, 'access': {'value': 'public',
        'evidence': [{'tool_call_id': call['id']}]}}, box.calls,
        {call['id']: {'status': 'relevant', 'representative_call_id': call['id']}})
    assert result['status'] == 'source_verified' and not result['issues']


def test_table_preview_must_belong_to_the_named_table():
    paper = {'id': 'test', 'sections': {'Results': '''Table 1. One measurement per individual.
| subject | day | load |
| --- | --- | --- |
| A | 1 | 5 |
Table 2. Individual longitudinal values.
| subject | day | load |
| --- | --- | --- |
| A | 2 | 4 |
'''}}
    box = ToolBox(paper, 'locator', 0)
    result = box.call('verify_data_access', dict(section='Results', table='Table 1',
        relevance_quote='Table 1. One measurement per individual.', id_column='subject', time_column='day', value_column='load'))['result']
    assert result.get('status') != 'verified'


def test_unresolved_exclusion_becomes_dme_for_curator():
    state = init_state('p1')
    state.update(label='NA', rule='R7: no usable data', critic_agreed=False)
    update = gate(state, SimpleNamespace(cfg=Config()))
    assert update['label'] == 'DME'
    assert update['escalate_reasons']


def test_known_supplement_link_must_be_inspected_before_contact_fallback():
    from core.data_access import assess_access
    calls = [{'id': 'locator-0-1', 'tool': 'find_data_links', 'result': {
        'links': [{'section': 'Data availability', 'url': 'https://example.org/data.csv'}],
        'data_availability_statement': None}}]
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'unknown',
             'evidence': [{'tool_call_id': 'locator-0-1'}]}}
    assert assess_access(facts, calls)['issues']


def test_public_measurements_do_not_validate_a_single_timepoint_preview():
    from core.data_access import verify_table
    result = verify_table([['id', 'day', 'load'], ['A', 1, 10], ['B', 1, 20]],
                          {'file': 'data.csv'},
                          {'individual_id': 'id', 'time': 'day', 'measurement': 'load'}, 'read_csv')
    assert result['status'] == 'unverified'


def test_unsupported_eligibility_cannot_produce_de():
    from core.steps import verifier
    from core.schema import FACT_OWNER
    quote = 'Nasal washes were collected daily from day 1 to day 14 after inoculation.'
    box = ToolBox(load_paper('p1'), 'locator', 0)
    call = box.call('verify_data_access', dict(url='https://github.com/example-lab/ferret-shedding',
        file='shedding_per_animal.csv', id_column='animal_id', time_column='day',
        value_column='log10_copies_per_mL'))
    state = init_state('p1')
    state.update(necessary=FIELDS, tool_log=box.calls)
    state['facts'] = {k: {'value': v, 'owner': FACT_OWNER[k],
                         'evidence': [{'quote': quote}]} for k, v in BASE.items()}
    for fact in ('access', 'data_exists'):
        state['facts'][fact]['evidence'] = [{'tool_call_id': call['id']}]
    state['facts']['empirical']['evidence'] = [{'quote': 'This sentence was never present in this paper.'}]
    update = verifier(state, SimpleNamespace(cfg=Config()))
    assert update['label'] == 'DME'


@pytest.mark.parametrize('answer', ['DME*', {'label': 'DME*'}])
def test_retired_label_cannot_be_reintroduced_by_curator(answer):
    from core.steps import parse_curator_answer
    with pytest.raises(ValueError, match='DME'):
        parse_curator_answer(answer, 'DME')


def test_raw_data_explicitly_on_request_are_not_a_public_declaration():
    from core.data_access import assess_access
    calls = [{'id': 'locator-0-1', 'tool': 'read_section',
              'result': 'The raw data are available from the authors upon reasonable request.'}]
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'on_request',
             'evidence': [{'tool_call_id': 'locator-0-1'}]}}
    result = assess_access(facts, calls)
    assert not result['issues']
    assert result['contact_basis'] == 'explicit_author_statement'


def test_reused_empirical_data_with_unassessed_coverage_still_requires_review():
    from core.schema import FACT_OWNER
    label, rule, deciding = derive_label({**BASE, 'empirical': 'reuses_others'}, FIELDS)
    assert (label, rule) == ('DME', 'R0: source-data coverage not assessed')
    state = init_state('p1')
    state.update(label=label, rule=rule, deciding=deciding, critic_agreed=True,
                 facts={k: {'value': v, 'evidence': [], 'owner': FACT_OWNER[k]}
                        for k, v in {**BASE, 'empirical': 'reuses_others'}.items()})
    update = gate(state, SimpleNamespace(cfg=Config()))
    assert update['label'] == 'DME'
    assert 'uncertain eligibility, data or access; decision remains pending' in update['escalate_reasons']


@pytest.mark.parametrize('statement,matches', [
    ('Detailed transmission pairs data in this study are provided in the Supplementary Information and viral '
     'shedding data will be available upon request and approval by a data access committee.', True),   # He 2020
    ('An anonymised, de-identified version of the dataset can be made available upon request to allow all '
     'results to be reproduced.', True),                                                                 # Singanayagam 2021
    ('All relevant data are available from the authors upon request. Source data are provided with this paper.', True),
    ('For more information on the study and data sharing, qualified researchers may contact the corresponding '
     'author, Dr A. Author.', True),                                                                     # Berger 2025
    ('Model code is available upon request.', False),
    ('Individual-level data are not available upon request.', False),
])
def test_on_request_statement_patterns(statement, matches):
    from core.steps import on_request_statement
    log = [{'id': 'locator-0-1', 'tool': 'read_section', 'result': statement}]
    assert bool(on_request_statement(log)) is matches


def _on_request_state(extra_calls=(), **changes):
    from core.schema import FACT_OWNER
    box = ToolBox(load_paper('p2'), 'locator', 0)
    call = box.call('read_section', {'name': 'Data availability'})
    quote = 'Household contacts self-collected anterior nasal swabs every day for 21 days.'
    values = {**BASE, 'data_exists': 'maybe', 'access': 'unknown', **changes}
    state = init_state('p2')
    state.update(necessary=FIELDS, tool_log=box.calls + list(extra_calls))
    state['facts'] = {k: {'value': v, 'owner': FACT_OWNER[k],
                          'evidence': [{'tool_call_id': call['id']}] if k in ('data_exists', 'access', 'kb_relation')
                          else [{'quote': quote}]} for k, v in values.items()}
    return state, call


def test_explicit_on_request_statement_makes_eligible_data_de_nea():
    from core.steps import verifier
    state, call = _on_request_state()
    update = verifier(state, SimpleNamespace(cfg=Config()))
    assert (update['label'], update['rule'][:2]) == ('DE-NEA', 'R5')
    assert update['facts']['data_exists'] == {**state['facts']['data_exists'], 'value': 'yes',
                                              'evidence': [{'tool_call_id': call['id']}]}
    assert update['facts']['access']['value'] == 'on_request'
    assert update['data_access']['contact_basis'] == 'explicit_author_statement'


@pytest.mark.parametrize('changes,extra', [
    ({'granularity': 'unknown'}, ()),                                       # eligibility not established
    ({'data_exists': 'no'}, ()),                                            # only uncertain existence is promoted
    ({}, ({'id': 'locator-0-9', 'tool': 'verify_data_access', 'result': {'status': 'verified'}},)),
])
def test_on_request_statement_is_not_applied_without_its_preconditions(changes, extra):
    from core.steps import verifier
    state, _ = _on_request_state(extra, **changes)
    update = verifier(state, SimpleNamespace(cfg=Config()))
    assert 'facts' not in update and update['label'] != 'DE-NEA'
