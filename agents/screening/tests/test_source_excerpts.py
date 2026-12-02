"""Paper text given to source interpretation: targeted, verbatim and bounded."""
from core.source_review import paper_excerpts

FILLER = 'Background sentence about epidemiology in general. ' * 40


def paper(**sections):
    return {'sections': sections}


def test_paragraph_naming_a_selected_column_is_included_even_deep_in_a_long_section():
    methods = '\n\n'.join([FILLER] * 6 + ['The CtT1 column holds RT-qPCR cycle threshold values from anterior nasal swabs.'])
    out = paper_excerpts(paper(Methods=methods), ['CtT1'], 4000)
    assert 'CtT1 column holds RT-qPCR' in out['Methods']


def test_excerpts_respect_the_budget_and_are_verbatim():
    methods = '\n\n'.join(f'Participant {i} gave saliva samples tested by RT-PCR each day.' for i in range(500))
    out = paper_excerpts(paper(Methods=methods, Results=FILLER), [], 3000)
    text = ''.join(out.values())
    assert len(text) <= 3000
    for part in out['Methods'].split('\n\n[…]\n\n'):
        assert part in methods


def test_back_matter_is_excluded_and_openings_fill_remaining_budget():
    out = paper_excerpts(paper(Methods='Viral load in copies/mL was measured by RT-qPCR.',
                               Results=FILLER, References='Smith J. RT-PCR detection of SARS-CoV-2. 2020.'), [], 20000)
    assert 'References' not in out
    assert out['Results'].startswith('Background sentence')      # opening of a result section fills the budget


def test_critic_review_is_short_and_applies_as_corrections():
    import json
    from core.source_review import CONTEXT_REVIEW_SCHEMA, apply_context_review
    from agents.common.interpretation import model_context_schema
    assert len(json.dumps(CONTEXT_REVIEW_SCHEMA)) < len(json.dumps(model_context_schema())) / 2
    proposed = {'time_anchor': 'symptom onset', 'time_quote': 'days since symptom onset',
                'bindings': {'Units': {'value': 'copies/mL', 'quote': 'q1', 'scope': 'current_cohort'},
                             'IndivID': {'column': 'id', 'quote': 'id', 'scope': 'selected_source'}}}
    same = apply_context_review(proposed, {'agrees': True, 'corrections': []})
    assert same == proposed and same is not proposed
    fixed = apply_context_review(proposed, {'agrees': False, 'corrections': [
        {'field': 'Units', 'value': 'Ct', 'quote': 'Cycle threshold values were recorded.'},
        {'field': 'time_anchor', 'value': 'first positive test', 'quote': 'days since the first positive test'}]})
    assert fixed['bindings']['Units'] == {'value': 'Ct', 'quote': 'Cycle threshold values were recorded.', 'scope': 'current_cohort'}
    assert fixed['time_anchor'] == 'first positive test' and fixed['time_quote'] == 'days since the first positive test'
    assert proposed['bindings']['Units']['value'] == 'copies/mL'      # Reader's interpretation is untouched
