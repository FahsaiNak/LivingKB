"""Papers stuck at DME because an excluding fact could not be supported (2026-11-24 creation runs).

1a: a verified individual-level source settles granularity instead of re-planning the Reader.
1b/1c: re-plans offer exact paper sentences (sampling design; model/review design) as candidate quotes.
"""
from types import SimpleNamespace

from config import Config
from core.steps import exclusion_candidates, granularity_from_verified_source, verifier
from test_exclusion_guards import _excluding_state

VERIFIED = {'id': 'locator-inspect-7', 'tool': 'verify_data_access', 'args': {}, 'result': {'status': 'verified'}}


def test_verified_source_corrects_an_excluding_granularity():
    facts = {'granularity': {'value': 'individual_single_timepoint', 'owner': 'reader', 'evidence': [{'quote': 'x'}]}}
    corrected = granularity_from_verified_source(facts, [VERIFIED])
    assert corrected['granularity']['value'] == 'individual_longitudinal'
    assert corrected['granularity']['evidence'] == [{'tool_call_id': 'locator-inspect-7'}]
    caption_only = {**VERIFIED, 'result': {'status': 'source_verified'}}   # figure caption, no visual check
    assert granularity_from_verified_source(facts, [caption_only]) == {}
    longitudinal = {'granularity': {**facts['granularity'], 'value': 'individual_longitudinal'}}
    assert granularity_from_verified_source(longitudinal, [VERIFIED]) == {}


def test_verifier_applies_the_correction_instead_of_failing_granularity():
    state = _excluding_state({
        'in_domain': ('yes', None), 'empirical': ('new_data', None),
        'granularity': ('individual_single_timepoint', None),
        'data_exists': ('maybe', None), 'access': ('unknown', None), 'kb_relation': ('new', None)})
    state['tool_log'] = state['tool_log'] + [VERIFIED]
    update = verifier(state, SimpleNamespace(cfg=Config()))
    assert update['facts']['granularity']['value'] == 'individual_longitudinal'
    assert 'granularity' not in {u['fact'] for u in update['unsupported']}
    assert 'from verified source locator-inspect-7 (reader said individual_single_timepoint)' in update['trace'][0]


SECTIONS = {
    'Introduction': 'Earlier studies collected nasal swabs daily from every patient.',
    'Methods': ('We enrolled 40 patients with confirmed infection. A single serum sample was obtained at admission '
                'for RT-PCR. Nasopharyngeal swabs were collected daily for 14 days after symptom onset. '
                'We developed a within-host model of viral dynamics and fitted it to published data.'),
    'Results': 'The attack rate was 75% (12/16) among residents.',
}
PAPER = {'sections': SECTIONS, 'text': '\n'.join(f'## {k}\n{v}' for k, v in SECTIONS.items())}


def test_sampling_candidates_are_this_studys_sampling_sentences_serial_first():
    quotes = [c['quote'] for c in exclusion_candidates('granularity', PAPER)]
    assert quotes == ['Nasopharyngeal swabs were collected daily for 14 days after symptom onset.',
                      'A single serum sample was obtained at admission for RT-PCR.']
    assert all(c['section'] == 'Methods' for c in exclusion_candidates('granularity', PAPER))


def test_design_candidates_give_model_only_a_real_sentence():
    assert [c['quote'] for c in exclusion_candidates('empirical', PAPER)] == [
        'We developed a within-host model of viral dynamics and fitted it to published data.']
    assert exclusion_candidates('in_domain', PAPER) == []
    assert exclusion_candidates('access', PAPER) == []


def test_reader_recovery_task_carries_candidate_quotes(monkeypatch):
    import core.steps as steps
    from core.steps import init_state, owner_step
    offered = [{'section': 'Methods', 'quote': 'Nasopharyngeal swabs were collected daily for 14 days.'}]
    monkeypatch.setattr(steps, 'exclusion_candidates', lambda fact, paper: offered if fact == 'granularity' else [])
    request = {'kind': 'fact', 'target': 'granularity', 'owner': 'reader', 'reason': 'no sampling quote', 'tools': []}
    state = init_state('p3')
    state['recovery'] = {'attempts': [{'cycle': 1, 'requests': [request]}]}
    seen = []

    class LLM:
        def complete(self, role, pid, system, user, schema, **kwargs):
            seen.append(user)
            if role.endswith('.step'):
                return {'action': 'finish', 'args': {}}
            return {'facts': {}, 'necessary': {}}
    owner_step(state, SimpleNamespace(cfg=Config(), llm=LLM()), 'reader')
    assert '"candidate_quotes"' in seen[0] and 'collected daily for 14 days' in seen[0]
    assert 'candidate_quotes are exact sentences of this paper' in seen[0]
    assert 'candidate_quotes' not in request   # the state's request is not mutated


def test_evidence_rule_forbids_summaries_as_quotes():
    from core import prompts
    assert 'never your summary or conclusion' in prompts.EVIDENCE_RULE
    assert 'never your summary or conclusion' in prompts.OWNER_FINAL


def test_sampling_candidates_skip_lab_processing_and_serial_intervals():
    sections = {'Methods': ('Nasal washes were performed daily on days 0 through 12 and on day 28 after challenge. '
                            'The plates were evaluated for cytopathic effect daily. '
                            'Serial-interval estimates were derived from the onset dates of household cases with swab-confirmed infection.')}
    paper = {'sections': sections, 'text': '## Methods\n' + sections['Methods']}
    assert [c['quote'] for c in exclusion_candidates('granularity', paper)] == [
        'Nasal washes were performed daily on days 0 through 12 and on day 28 after challenge.']
