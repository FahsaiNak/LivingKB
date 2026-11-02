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

    update = owner_step(init_state('p2'), SimpleNamespace(llm=LLM(), cfg=Config()), 'librarian')
    assert update['facts']['kb_relation']['evidence'][0]['tool_call_id'] == update['tool_log'][0]['id']


def test_owner_final_excludes_failed_tool_ids():
    class LLM:
        steps = 0

        def complete(self, role, paper_id, system, user, schema, **kwargs):
            if role.endswith('.step'):
                self.steps += 1
                if self.steps < 3:
                    args = {} if self.steps == 1 else {'query': '10.0000/synthetic.p3'}
                    return {'action': 'kb_lookup', 'args': args}
                return {'action': 'finish', 'args': {}}
            result = {'facts': {'kb_relation': {'value': 'new',
                      'evidence': [{'tool_call_id': 'librarian-0-1'}]}}}
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(result, schema)
            result['facts']['kb_relation']['evidence'][0]['tool_call_id'] = 'librarian-0-2'
            jsonschema.validate(result, schema)
            return result

    owner_step(init_state('p3'), SimpleNamespace(llm=LLM(), cfg=Config()), 'librarian')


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
            assert self.calls <= 2
            assert kwargs['options']['num_predict'] == 2048
            return SimpleNamespace(message=SimpleNamespace(content=''),
                                   done_reason='stop', prompt_eval_count=10, eval_count=25)

    monkeypatch.setattr('ollama.Client', Client)
    llm = OllamaLLM(Config())
    with pytest.raises(LLMError, match='done_reason=stop, output_tokens=25, content_chars=0'):
        llm.complete('critic', 'p5', 'system', 'user', {'type': 'object'})
    assert llm.usage['calls'] == 2
