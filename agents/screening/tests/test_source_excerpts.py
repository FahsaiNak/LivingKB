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
