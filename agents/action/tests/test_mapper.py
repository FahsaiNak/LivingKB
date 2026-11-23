"""Mapper: amend one source's interpretation; candidates are offered, never auto-selected."""
import copy

from agent.mapper import candidate_quotes, map_source

PAPER = ('Ferret infection cohort. Each ferret was inoculated intranasally with influenza virus. Nasal washes were collected daily. '
         'This work was approved as research not involving human subjects. '
         'Viral RNA was quantified by RT-PCR and reported in copies/mL. '
         'Samples were taken in hours since infection for each ferret.')


def context(**changes):
    c = {'cohort': 'Ferret infection cohort', 'cohort_quote': 'Ferret infection cohort. Each ferret was inoculated intranasally',
         'origin': 'primary', 'source_doi': '10.1234/test', 'raw_scale': 'linear', 'raw_units': 'copies/mL',
         'time_unit': 'hours', 'time_anchor': 'infection', 'time_quote': 'Samples were taken in hours since infection for each ferret.',
         'issues': [], 'bindings': {
             'Pathogen': {'value': 'Influenza', 'quote': 'Each ferret was inoculated intranasally with influenza virus.', 'scope': 'current_cohort'},
             'IndivSpecies': {'value': 'Ferret', 'quote': 'Each ferret was inoculated intranasally with influenza virus.', 'scope': 'current_cohort'},
             'AssayType': {'value': 'RT-PCR', 'quote': 'Viral RNA was quantified by RT-PCR and reported in copies/mL.', 'scope': 'current_cohort'},
             'Biomarker': {'value': 'Viral RNA', 'quote': 'Viral RNA was quantified by RT-PCR and reported in copies/mL.', 'scope': 'current_cohort'},
             'Units': {'value': 'copies/mL', 'quote': 'Viral RNA was quantified by RT-PCR and reported in copies/mL.', 'scope': 'current_cohort'},
             'SampleSource': {'value': 'nasal', 'quote': 'Nasal washes were collected daily.', 'scope': 'current_cohort'}}}
    c.update(changes)
    return c


SOURCE = {'columns': {'individual_id': 'ferret', 'time': 'hours', 'measurement': 'load'}}


def test_negated_sentences_are_not_candidates():
    quotes = [c['quote'] for c in candidate_quotes(PAPER).get('IndivSpecies', [])]
    assert not any('not involving human' in q for q in quotes)


def test_without_a_model_nothing_is_changed_or_guessed():
    bad = context(); bad['bindings']['Pathogen']['quote'] = 'Nasal washes were collected daily.'
    out = map_source(bad, SOURCE, PAPER)
    assert out['status'] == 'needs_mapping' and out['method'] == 'unchanged' and not out['changes']


def test_model_amendment_is_kept_only_when_the_shared_check_improves():
    bad = context(); bad['bindings']['Units']['quote'] = 'Nasal washes were collected daily.'
    fixed = context()
    calls = []
    def complete(system, user, schema):
        calls.append(schema['properties']['bindings']['required'])
        return copy.deepcopy(fixed)
    out = map_source(bad, SOURCE, PAPER, complete=complete)
    assert out['status'] == 'ready' and out['method'] == 'model' and len(calls) == 1
    assert out['changes'][0]['before']['bindings']['Units']['quote'] == 'Nasal washes were collected daily.'
    worse = map_source(bad, SOURCE, PAPER, complete=lambda *a: {'bindings': {}})
    assert worse['status'] == 'needs_mapping' and worse['method'] == 'unchanged'
