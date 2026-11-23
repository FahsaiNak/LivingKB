"""A paraphrased or PDF-mangled quote is replaced by the paper's own sentence, never accepted as is."""
from core.paper import quote_in_paper, snap_quote
from core.steps import snap_evidence

PAPER = {'text': '# Pandemic influenza mitigation\n\n## Introduction\n'
                 'Here we use a large-scale epidemic simulation6 to examine intervention options should initial '
                 'containment6,7 of a novel influenza outbreak fail. Antivirals were stockpiled.\n'
                 '## Methods\nHealthy adults aged 18 to 30 years were recruited to this singlecenter, phase 1, '
                 'open- label, first- in- human study.\n**The aim of this study is to identify general properties '
                 'of emerging infectious agents that determine the likely success of control.**\n'}


def test_spliced_quote_snaps_to_the_sentence_it_starts():
    # Ferguson 2006: copied opening, reworded remainder.
    quote = ('Here we use a large-scale epidemic simulation6 to evaluate the potential impact of different '
             'combinations of these strategies on the spread of pandemic influenza.')
    real = snap_quote(quote, PAPER)
    assert real.startswith('Here we use a large-scale epidemic simulation6 to examine intervention options')
    assert real.endswith('outbreak fail.') and quote_in_paper(real, PAPER)


def test_pdf_hyphenation_and_bold_markup_still_match():
    quote = 'Healthy adults aged 18 to 30 years were recruited to this single-center, phase 1, open-label study.'
    assert snap_quote(quote, PAPER).startswith('Healthy adults aged 18 to 30 years were recruited to this singlecenter')
    bold = snap_quote('The aim of this study is to identify general properties of emerging infectious agents '
                      'that make an outbreak controllable.', PAPER)
    assert bold.startswith('The aim of this study') and '**' not in bold


def test_invented_summaries_and_short_openings_do_not_snap():
    assert snap_quote('The paper is a review and does not describe an empirical study of kinetics.', PAPER) is None
    assert snap_quote('Here we use a model.', PAPER) is None
    assert snap_quote('Antivirals were stockpiled for the whole population of the region.', PAPER) is None


def test_snap_evidence_only_rewrites_quotes_missing_from_the_paper():
    exact = {'quote': 'Antivirals were stockpiled.'}
    facts = {'empirical': {'value': 'model_only', 'evidence': [
                 {'quote': 'Here we use a large-scale epidemic simulation6 to evaluate the potential impact of '
                           'interventions.', 'section': 'Introduction'}]},
             'in_domain': {'value': 'yes', 'evidence': [exact, {'tool_call_id': 'reader-0-1'}]}}
    assert snap_evidence(facts, PAPER) == ['empirical']
    assert facts['empirical']['evidence'][0]['section'] == 'Introduction'
    assert quote_in_paper(facts['empirical']['evidence'][0]['quote'], PAPER)
    assert facts['in_domain']['evidence'] == [exact, {'tool_call_id': 'reader-0-1'}]
