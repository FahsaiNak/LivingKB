"""Runtime guards for real-model structured responses."""
import json
from types import SimpleNamespace

import jsonschema
import pytest

from config import Config
from core.llm import OllamaLLM
from core.schema import ROUTER_SCHEMA, facts_of, owner_schema
from core.steps import _react, init_state, owner_step
from core.tools import ToolBox


@pytest.mark.parametrize('schema', [ROUTER_SCHEMA, owner_schema('reader')])
def test_llm_fact_schemas_do_not_request_tags(schema):
    assert 'tags' not in schema['properties']
    assert 'tags' not in schema['required']


def test_ollama_completion_sends_bounded_schema_grounded_request(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            assert 0 < kwargs['options'].get('num_predict', 0) <= 4096
            assert json.dumps(kwargs['format']) in kwargs['messages'][0]['content']
            return SimpleNamespace(message=SimpleNamespace(content='{}'),
                                   prompt_eval_count=1, eval_count=1)

    monkeypatch.setattr('ollama.Client', Client)
    result = OllamaLLM(Config()).complete('planner', 'p1', 'system', 'user', {'type': 'object'})
    assert result == {}


def test_unbounded_strings_get_a_length_cap_and_enums_or_set_caps_are_kept():
    from core.llm import bounded, STRING_CAP
    schema = {'type': 'object', 'properties': {
        'reason': {'type': 'string'}, 'quote': {'type': 'string', 'maxLength': 240},
        'label': {'type': 'string', 'enum': ['a', 'b']}, 'maybe': {'type': ['string', 'null']},
        'items': {'type': 'array', 'items': {'type': 'string'}}}}
    out = bounded(schema)
    props = out['properties']
    assert props['reason']['maxLength'] == STRING_CAP and props['quote']['maxLength'] == 240
    assert 'maxLength' not in props['label'] and props['maybe']['maxLength'] == STRING_CAP
    assert props['items']['items']['maxLength'] == STRING_CAP
    assert 'maxLength' not in schema['properties']['reason']                       # the caller's schema is untouched


def test_a_length_truncated_answer_is_retried_with_varied_sampling_and_a_shortening_request(monkeypatch):
    calls = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            calls.append({'temperature': kwargs['options']['temperature'], 'system': kwargs['messages'][0]['content'],
                          'format': kwargs['format']})
            if len(calls) == 1:
                return SimpleNamespace(message=SimpleNamespace(content='{"reason": "aaaa'), done_reason='length',
                                       prompt_eval_count=1, eval_count=4096)
            return SimpleNamespace(message=SimpleNamespace(content='{"reason": "short"}'), done_reason='stop',
                                   prompt_eval_count=1, eval_count=5)

    monkeypatch.setattr('ollama.Client', Client)
    out = OllamaLLM(Config()).complete('reader.step', 'p1', 'system', 'user',
                                       {'type': 'object', 'properties': {'reason': {'type': 'string'}}})
    assert out == {'reason': 'short'} and len(calls) == 2
    assert calls[0]['temperature'] == 0.0 and calls[1]['temperature'] > 0
    assert 'ran past the length limit' in calls[1]['system'] and 'ran past' not in calls[0]['system']
    assert calls[0]['format']['properties']['reason']['maxLength'] > 0


def test_react_documents_exact_tool_argument_names():
    from core.paper import load_paper

    class LLM:
        def complete(self, role, paper_id, system, *args, **kwargs):
            assert 'read_section(name)' in system
            assert 'find_data_links()' in system
            assert 'list_repo_files(url)' in system
            assert 'peek_table(url, file, sheet=None, row_offset=0)' in system
            return {'action': 'finish', 'args': {}}

    paper = load_paper('p1')
    _react(SimpleNamespace(llm=LLM()), paper, 'locator', 'locator', 'system', 'task',
           ToolBox(paper, 'locator', 0), 1, 'small')


@pytest.mark.parametrize('owner', ['locator', 'librarian'])
def test_tool_agents_require_tool_evidence(owner):
    values = {'kb_relation': 'new', 'data_exists': 'yes', 'access': 'open_machine_readable'}
    response = {'facts': {fact: {'value': values[fact],
                'evidence': [{'quote': 'A filename or lookup result is not a paper quote.'}]}
                for fact in facts_of(owner)}}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(response, owner_schema(owner))


def test_owner_final_can_only_cite_observed_tool_ids():
    class LLM:
        steps = 0

        def complete(self, role, paper_id, system, user, schema, **kwargs):
            if role.endswith('.step'):
                self.steps += 1
                return ({'action': 'kb_lookup', 'args': {'query': '10.0000/synthetic.p2'}}
                        if self.steps == 1 else {'action': 'finish', 'args': {}})
            result = {'facts': {'kb_relation': {'value': 'new',
                      'evidence': [{'tool_call_id': 'kb_lookup_1'}]}}}
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(result, schema)
            result['facts']['kb_relation']['evidence'][0]['tool_call_id'] = 'librarian-0-1'
            jsonschema.validate(result, schema)
            return result

    update = owner_step(init_state('p2'), SimpleNamespace(kb_enabled=True,llm=LLM(), cfg=Config()), 'librarian')
    assert update['facts']['kb_relation']['evidence'][0]['tool_call_id'] == update['tool_log'][0]['id']


def test_owner_final_excludes_failed_tool_ids():
    class LLM:
        steps = 0

        def complete(self, role, paper_id, system, user, schema, **kwargs):
            if role.endswith('.step'):
                self.steps += 1
                if self.steps == 1:
                    # schema_vocabulary is a legal librarian action (ROLE_TOOLS), but
                    # valid_tool_ref never treats it as grounding evidence, so
                    # librarian-0-1 stays an invalid ref. Unlike the old empty-args
                    # kb_lookup, the DOI-default fix does not touch this call.
                    return {'action': 'schema_vocabulary', 'args': {}}
                if self.steps == 2:
                    return {'action': 'kb_lookup', 'args': {'query': '10.0000/synthetic.p3'}}
                return {'action': 'finish', 'args': {}}
            result = {'facts': {'kb_relation': {'value': 'new',
                      'evidence': [{'tool_call_id': 'librarian-0-1'}]}}}
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(result, schema)
            result['facts']['kb_relation']['evidence'][0]['tool_call_id'] = 'librarian-0-2'
            jsonschema.validate(result, schema)
            return result

    owner_step(init_state('p3'), SimpleNamespace(kb_enabled=True,llm=LLM(), cfg=Config()), 'librarian')


def test_gpt_oss_requests_low_thinking(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            assert kwargs['model'] == 'gpt-oss:20b'
            assert kwargs['think'] == 'low'
            return SimpleNamespace(message=SimpleNamespace(content='{}'),
                                   prompt_eval_count=1, eval_count=1)

    monkeypatch.setattr('ollama.Client', Client)
    result = OllamaLLM(Config()).complete('critic', 'p5', 'system', 'user',
                                        {'type': 'object'}, tier='large')
    assert result == {}


def test_truncated_json_retry_gets_more_output_tokens(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            self.calls = 0

        def chat(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                assert kwargs['options']['num_predict'] == 2048
                return SimpleNamespace(message=SimpleNamespace(content=''),
                                       done_reason='length', prompt_eval_count=10, eval_count=2048)
            assert kwargs['options']['num_predict'] == 4096
            return SimpleNamespace(message=SimpleNamespace(content='{}'),
                                   done_reason='stop', prompt_eval_count=10, eval_count=100)

    monkeypatch.setattr('ollama.Client', Client)
    llm = OllamaLLM(Config())
    assert llm.complete('critic', 'p5', 'system', 'user', {'type': 'object'}) == {}
    assert llm.usage['calls'] == 2
    assert llm.usage['output_tokens'] == 2148


def test_malformed_json_retry_stays_bounded_and_reports_diagnostics(monkeypatch):
    from core.llm import LLMError

    class Client:
        def __init__(self, **kwargs):
            self.calls = 0

        def chat(self, **kwargs):
            self.calls += 1
            assert self.calls <= 3
            # Empty answers after hidden reasoning: retries vary sampling and give the answer more room.
            seen.append((kwargs['options']['num_predict'], kwargs['options']['temperature']))
            return SimpleNamespace(message=SimpleNamespace(content=''),
                                   done_reason='stop', prompt_eval_count=10, eval_count=25)

    seen = []
    monkeypatch.setattr('ollama.Client', Client)
    llm = OllamaLLM(Config())
    with pytest.raises(LLMError, match='done_reason=stop, output_tokens=25, content_chars=0'):
        llm.complete('critic', 'p5', 'system', 'user', {'type': 'object'})
    assert llm.usage['calls'] == 3
    assert seen[0][0] == 2048 and seen[1][0] == 4096 and seen[1][1] > seen[0][1] and seen[2][1] > seen[1][1]


def test_empty_answer_retry_can_recover(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            self.calls = 0

        def chat(self, **kwargs):
            self.calls += 1
            content = '' if self.calls == 1 else '{"ok": true}'
            return SimpleNamespace(message=SimpleNamespace(content=content),
                                   done_reason='stop', prompt_eval_count=10, eval_count=25)

    monkeypatch.setattr('ollama.Client', Client)
    assert OllamaLLM(Config()).complete('critic', 'p5', 'system', 'user', {'type': 'object'}) == {'ok': True}


def test_empty_backend_response_unloads_before_bounded_recovery(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            self.calls = 0
            self.recovered = False

        def chat(self, **kwargs):
            assert kwargs['keep_alive'] == 0
            self.calls += 1
            if self.calls == 1:
                return SimpleNamespace(message=SimpleNamespace(content=''), done_reason=None,
                                       prompt_eval_count=None, eval_count=None)
            assert self.recovered
            return SimpleNamespace(message=SimpleNamespace(content='{}'), done_reason='stop',
                                   prompt_eval_count=1, eval_count=1)

        def generate(self, **kwargs):
            assert kwargs == {'model': Config().model_for('reader.step', 'small'), 'keep_alive': 0}
            self.recovered = True

    monkeypatch.setattr('ollama.Client', Client)
    llm = OllamaLLM(Config())
    assert llm.complete('reader.step', 'p1', 'system', 'user', {'type': 'object'}) == {}
    assert llm.client.calls == 2


def test_repeated_backend_failure_quarantines_client(monkeypatch):
    from core.llm import LLMBackendError

    class Client:
        def __init__(self, **kwargs):
            self.calls = 0
            self.unloads = 0

        def chat(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(message=SimpleNamespace(content=''), done_reason=None,
                                   prompt_eval_count=None, eval_count=None)

        def generate(self, **kwargs):
            self.unloads += 1

    monkeypatch.setattr('ollama.Client', Client)
    llm = OllamaLLM(Config())
    for role in ['reader.step', 'locator.step']:
        with pytest.raises(LLMBackendError, match='empty backend response'):
            llm.complete(role, 'p1', 'system', 'user', {'type': 'object'})
    assert llm.client.calls == 2 and llm.client.unloads == 1


def test_compute_error_does_not_use_thinking_fallback(monkeypatch):
    import ollama
    from core.llm import LLMBackendError

    class Client:
        def __init__(self, **kwargs):
            self.calls = 0

        def chat(self, **kwargs):
            assert 'think' in kwargs
            self.calls += 1
            raise ollama.ResponseError('Compute error.', status_code=500)

        def generate(self, **kwargs):
            pass

    monkeypatch.setattr('ollama.Client', Client)
    llm = OllamaLLM(Config())
    with pytest.raises(LLMBackendError, match='Compute error'):
        llm.complete('reader.step', 'p1', 'system', 'user', {'type': 'object'})
    assert llm.client.calls == 2


def test_unsupported_thinking_option_still_falls_back(monkeypatch):
    import ollama

    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            if 'think' in kwargs:
                raise ollama.ResponseError('model does not support thinking', status_code=400)
            return SimpleNamespace(message=SimpleNamespace(content='{}'),
                                   prompt_eval_count=1, eval_count=1)

    monkeypatch.setattr('ollama.Client', Client)
    assert OllamaLLM(Config()).complete('planner', 'p1', 'system', 'user', {'type': 'object'}) == {}


def test_model_calls_are_serialized_across_clients(monkeypatch):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    active = 0
    peak = 0
    guard = threading.Lock()

    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            nonlocal active, peak
            assert kwargs['keep_alive'] == 0
            with guard:
                active += 1
                peak = max(peak, active)
            time.sleep(0.02)
            with guard:
                active -= 1
            return SimpleNamespace(message=SimpleNamespace(content='{}'),
                                   prompt_eval_count=1, eval_count=1)

    monkeypatch.setattr('ollama.Client', Client)
    clients = [OllamaLLM(Config()), OllamaLLM(Config())]
    start = threading.Barrier(2)
    def run(client):
        start.wait()
        return client.complete('planner', 'p1', 'system', 'user', {'type': 'object'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(run, clients)) == [{}, {}]
    assert peak == 1


@pytest.mark.parametrize('role', ['critic', 'critic.sources', 'critic.final', 'locator.step'])
def test_local_critic_has_room_for_full_paper(monkeypatch, role):
    requests = []
    class Client:
        def __init__(self, **kwargs):pass
        def chat(self, **kwargs):
            requests.append(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content='{}'),
                                   prompt_eval_count=1, eval_count=1)
    monkeypatch.setattr('ollama.Client', Client)
    cfg = Config()
    OllamaLLM(cfg).complete(role, 'p1', 'system', 'user', {'type':'object'})
    assert requests[0]['options']['num_ctx'] == (65536 if role.startswith('critic') else 16384)


def test_screening_config_supports_ollama_and_openai():
    # openai is now an accepted backend; an unknown backend is still rejected.
    assert Config(backend='ollama').backend == 'ollama'
    assert Config(backend='openai').backend == 'openai'
    with pytest.raises(ValueError, match="'ollama' or 'openai'"):
        Config(backend='hybrid')


def test_screening_factory_uses_local_backend(monkeypatch):
    from core import llm
    cfg=Config()
    local=object()
    monkeypatch.setattr(llm,'OllamaLLM',lambda actual:local if actual is cfg else None)
    assert llm.create_llm(cfg) is local


def test_screening_factory_builds_openai_backend(monkeypatch):
    from core import llm
    cfg=Config(backend='openai')
    built=object()
    monkeypatch.setattr(llm,'OpenAILLM',lambda actual:built if actual is cfg else None)
    assert llm.create_llm(cfg) is built


def test_react_records_trajectory_with_blocked_repeats():
    from core.paper import load_paper

    actions = iter([{'action': 'list_sections', 'args': {}}] * 3)

    class LLM:
        def complete(self, *args, **kwargs):
            return next(actions)

    paper = load_paper('p1')
    box = ToolBox(paper, 'reader', 0)
    _react(SimpleNamespace(llm=LLM()), paper, 'reader', 'reader', 'system', 'task', box, 5, 'small')
    traj = box.trajectory
    assert traj['stop'] == 'repeat_guard'
    assert [s['outcome'] for s in traj['steps']] == ['call', 'repeat_blocked', 'repeat_blocked']
    assert traj['steps'][0]['call_id'] == box.calls[0]['id'] and len(box.calls) == 1
