"""Working memory and repeat protection for recovery attempts.

v8 runs (2026-12-01): in the 21 undecided papers that stopped on `no_new_evidence`, 60 of
98 retry calls repeated a first-pass call exactly, because each attempt started with an
empty transcript. Retries now see their earlier calls, and a repeat is answered from the
stored result without running the tool or spending a step.
"""
from types import SimpleNamespace

from config import Config
from core import working_memory
from core.paper import load_paper
from core.steps import FREE_SERVED_REPEATS, _react, init_state, owner_step
from core.tools import ToolBox


def _scripted(actions):
    actions = iter(actions)
    seen = []

    class LLM:
        def complete(self, role, pid, system, user, schema, **kwargs):
            seen.append((role, user))
            if role.endswith('.step'):
                return next(actions, {'action': 'finish', 'args': {}})
            return {'facts': {}, 'necessary': {}}
    return LLM(), seen


def _earlier(tool, args, result, attempt=0, n=1, agent='reader'):
    return {'id': f'{agent}-{attempt}-{n}', 'agent': agent, 'tool': tool, 'args': args, 'result': result}


def test_repeat_of_an_earlier_attempt_is_served_without_running_or_spending_a_step():
    paper = load_paper('p1')
    old = _earlier('read_section', {'name': 'Methods'}, 'Swabs were collected daily.')
    llm, seen = _scripted([{'action': 'read_section', 'args': {'name': 'Methods'}},
                           {'action': 'list_sections', 'args': {}},
                           {'action': 'search_paper', 'args': {'query': 'ferret'}}])
    box = ToolBox(paper, 'reader', 1)
    transcript = _react(SimpleNamespace(llm=llm), paper, 'reader', 'reader', 'system', 'task', box, 2, 'small',
                        prior=working_memory.prior_calls([old], 'reader'))
    assert [c['tool'] for c in box.calls] == ['list_sections', 'search_paper']   # both new calls still ran
    assert box.served == ['reader-0-1']
    assert 'already made as [reader-0-1]' in transcript[0] and 'collected daily' in transcript[0]
    outcomes = [s['outcome'] for s in box.trajectory['steps']]
    assert outcomes == ['repeat_served', 'call', 'call']


def test_non_consecutive_repeat_within_one_loop_is_served():
    paper = load_paper('p1')
    llm, _ = _scripted([{'action': 'list_sections', 'args': {}},
                        {'action': 'search_paper', 'args': {'query': 'ferret'}},
                        {'action': 'list_sections', 'args': {}}])
    box = ToolBox(paper, 'reader', 0)
    _react(SimpleNamespace(llm=llm), paper, 'reader', 'reader', 'system', 'task', box, 5, 'small')
    assert [c['tool'] for c in box.calls] == ['list_sections', 'search_paper']
    assert box.trajectory['steps'][2]['outcome'] == 'repeat_served'
    assert box.served == []   # served from this loop's own call, which is already citable


def test_served_repeats_beyond_the_free_allowance_spend_steps():
    paper = load_paper('p1')
    prior = {}
    for n, name in enumerate(['Methods', 'Results', 'Abstract', 'Discussion'], 1):
        entry = _earlier('read_section', {'name': name}, 'text', n=n)
        prior[working_memory.call_key(entry['tool'], entry['args'])] = entry
    llm, _ = _scripted([{'action': 'read_section', 'args': {'name': n}}
                        for n in ['Methods', 'Results', 'Abstract', 'Discussion']] * 3)
    box = ToolBox(paper, 'reader', 1)
    _react(SimpleNamespace(llm=llm), paper, 'reader', 'reader', 'system', 'task', box, 2, 'small', prior=prior)
    assert box.calls == []
    assert len(box.trajectory['steps']) == FREE_SERVED_REPEATS + 2   # loop still ends at its step cap


def test_prior_calls_are_the_owners_react_calls_and_prefer_a_success():
    log = [_earlier('read_section', {'name': 'X'}, {'error': 'no section X'}, n=1),
           _earlier('read_section', {'name': 'X'}, 'found', attempt=1, n=2),
           _earlier('peek_table', {'url': 'u', 'file': 'f'}, {}, agent='locator'),
           {'id': 'locator-inspect-1', 'agent': 'locator', 'tool': 'peek_table', 'args': {}, 'result': {}}]
    prior = working_memory.prior_calls(log, 'reader')
    assert [e['id'] for e in prior.values()] == ['reader-1-2']
    assert list(working_memory.prior_calls(log, 'locator').values())[0]['id'] == 'locator-0-1'


def test_summary_lists_calls_unopened_sources_and_accepted_facts():
    state = init_state('p1')
    state['tool_log'] = [
        _earlier('list_data_sources', {}, {'sources': [{'url': 'https://r', 'file': 'MOESM2.xlsx'},
                                                       {'url': 'https://r', 'file': 'MOESM4.xlsx'}]}, agent='locator'),
        _earlier('peek_table', {'url': 'https://r', 'file': 'MOESM2.xlsx'},
                 {'head': [['Patient', 'Day', 'Ct']]}, n=2, agent='locator')]
    state['inspection'] = {'previews': [{'url': 'https://r', 'file': 'MOESM2.xlsx', 'sheet': 'S1',
                                         'sheets': ['S1', 'S2']}]}
    state['facts'] = {'access': {'value': 'public', 'evidence': [{'tool_call_id': 'locator-0-2'}]},
                      'data_exists': {'value': 'yes', 'evidence': [{'tool_call_id': 'locator-0-2'}]}}
    state['unsupported'] = [{'fact': 'data_exists', 'reason': 'x'}]
    note = working_memory.summary(state, 'locator')
    assert '[locator-0-2] peek_table' in note and "columns ['Patient', 'Day', 'Ct']" in note
    assert 'MOESM4.xlsx (https://r)' in note and "MOESM2.xlsx sheet 'S2'" in note
    assert 'MOESM2.xlsx (https://r)' not in note           # already previewed
    assert 'access=public' in note and 'data_exists' not in note.split('accepted')[-1]


def test_first_attempt_has_no_working_memory_and_retry_gets_it():
    state = init_state('p1')
    llm, seen = _scripted([])
    owner_step(state, SimpleNamespace(cfg=Config(), llm=llm), 'reader')
    assert 'WORKING MEMORY' not in seen[0][1]

    state = init_state('p1')
    state['tool_log'] = [_earlier('read_section', {'name': 'Methods'}, 'Swabs were collected daily.')]
    state['recovery'] = {'attempts': [{'cycle': 1, 'requests': []}]}
    state['replans'] = 1
    llm, seen = _scripted([{'action': 'read_section', 'args': {'name': 'Methods'}}])
    out = owner_step(state, SimpleNamespace(cfg=Config(), llm=llm), 'reader')
    assert 'WORKING MEMORY' in seen[0][1] and '[reader-0-1] read_section' in seen[0][1]
    assert out['tool_log'] == []   # the repeat was served, not run again
    assert out['trajectories'][0]['steps'][0]['outcome'] == 'repeat_served'


def test_working_memory_off_restores_the_behaviour_before_it():
    state = init_state('p1')
    state['tool_log'] = [_earlier('read_section', {'name': 'Methods'}, 'Swabs were collected daily.')]
    state['recovery'] = {'attempts': [{'cycle': 1, 'requests': []}]}
    state['replans'] = 1
    llm, seen = _scripted([{'action': 'read_section', 'args': {'name': 'Methods'}},
                           {'action': 'list_sections', 'args': {}},
                           {'action': 'read_section', 'args': {'name': 'Methods'}},
                           {'action': 'read_section', 'args': {'name': 'Methods'}}])
    out = owner_step(state, SimpleNamespace(cfg=Config(working_memory=False), llm=llm), 'reader')
    assert 'WORKING MEMORY' not in seen[0][1]
    # the earlier attempt's call and the non-consecutive repeat both run again; only the
    # immediate repeat is blocked, as before working memory
    assert [c['tool'] for c in out['tool_log']] == ['read_section', 'list_sections', 'read_section']
    assert [s['outcome'] for s in out['trajectories'][0]['steps']][:4] == ['call', 'call', 'call', 'repeat_blocked']


def test_working_memory_defaults_on_when_a_saved_configuration_lacks_it(monkeypatch):
    import config as config_module
    loaded = config_module.runtime.load()
    screening = {k: v for k, v in loaded['screening'].items() if k != 'working_memory'}
    monkeypatch.setattr(config_module.runtime, 'load', lambda *a, **k: {**loaded, 'screening': screening})
    assert Config().working_memory is True
