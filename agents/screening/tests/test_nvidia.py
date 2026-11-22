"""Hybrid screening uses NVIDIA only for Reader and validates final JSON."""
import json
from dataclasses import asdict
from types import SimpleNamespace

import httpx
import openai
import pytest

from config import Config
from core import llm as backends


SCHEMA = {'type':'object', 'properties':{'ok':{'type':'boolean'}}, 'required':['ok']}


def response(content='{"ok":true}', finish='stop'):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content),
                                                    finish_reason=finish)],
                           usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20))


def function_response(content='{"ok":true}', name='submit_screening_response'):
    result = response(None, 'tool_calls')
    result.choices[0].message.tool_calls = [SimpleNamespace(
        type='function', function=SimpleNamespace(name=name, arguments=content))]
    return result


def deepseek_config():
    cfg = Config(backend='hybrid')
    for roles in cfg.models.values():
        roles['critic'] = 'deepseek-ai/deepseek-v4.1-flash'
    return cfg


def install_client(monkeypatch, replies):
    calls, settings = [], {}
    def create(**kwargs):
        calls.append(kwargs)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply
    def client(**kwargs):
        settings.update(kwargs)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setenv('NVIDIA_API_KEY', 'test-secret')
    monkeypatch.setattr(openai, 'OpenAI', client)
    monkeypatch.setattr(backends.time, 'sleep', lambda _:None)
    return calls, settings


def test_hybrid_config_preserves_local_roles_and_critic_independence():
    local, hybrid = Config(), Config(backend='hybrid')
    for tier in ('small', 'large'):
        assert hybrid.model_for('reader.step', tier) == 'z-ai/glm-5.3-flash'
        assert hybrid.model_for('critic.final', tier) == 'gpt-oss:20b'
        for role in ('router', 'planner', 'librarian', 'locator'):
            assert hybrid.model_for(role, tier) == local.model_for(role, tier)
    assert 'test-secret' not in json.dumps(asdict(hybrid))


def test_nvidia_request_validates_final_content_and_records_usage(monkeypatch):
    calls, settings = install_client(monkeypatch, iter([function_response()]))
    backend = backends.NvidiaLLM(deepseek_config())
    assert backend.complete('critic.final', 'p1', 'system', 'user', SCHEMA, want_probs=True) == {'ok':True}
    assert settings['base_url'] == 'https://integrate.api.nvidia.com/v1'
    assert settings['api_key'] == 'test-secret'
    assert calls[0]['model'] == 'deepseek-ai/deepseek-v4.1-flash'
    assert 'response_format' not in calls[0]
    assert calls[0]['tools'][0]['function']['parameters'] == SCHEMA
    assert calls[0]['tool_choice'] == {'type':'function', 'function':{'name':'submit_screening_response'}}
    assert calls[0]['temperature'] == 1.0
    assert calls[0]['top_p'] == 0.95
    assert calls[0]['timeout'] == 600.0
    assert json.dumps(SCHEMA) in calls[0]['messages'][0]['content']
    assert 'logprobs' not in calls[0]
    assert backend.usage['calls'] == 1
    assert backend.usage['prompt_tokens'] == 10
    assert backend.usage['output_tokens'] == 20
    assert 'test-secret' not in json.dumps(backend.usage)


def test_glm_requests_constrained_output_for_the_supplied_schema(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([response()]))
    backend = backends.NvidiaLLM(Config(backend='hybrid'))
    backend.complete('reader.sources', 'p1', 's', 'u', SCHEMA)
    assert calls[0]['response_format'] == {
        'type':'json_schema', 'json_schema':{'name':'screening_response', 'schema':SCHEMA}}
    assert calls[0]['reasoning_effort'] == 'low'


@pytest.mark.parametrize('fence', ['```json', '```'])
def test_nvidia_accepts_a_single_markdown_fence_around_valid_json(monkeypatch, fence):
    calls, _ = install_client(monkeypatch, iter([response(f'{fence}\n{{"ok":true}}\n```')] * 3))
    backend = backends.NvidiaLLM(Config(backend='hybrid'))
    assert backend.complete('reader.final', 'p1', 's', 'u', SCHEMA) == {'ok':True}
    assert len(calls) == 1


@pytest.mark.parametrize('bad', ['not json', '{"ok":"wrong type"}', '[]'])
def test_nvidia_retries_invalid_json_or_schema(monkeypatch, bad):
    calls, _ = install_client(monkeypatch, iter([response(bad), response()]))
    backend = backends.NvidiaLLM(Config(backend='hybrid'))
    assert backend.complete('reader', 'p1', 's', 'u', SCHEMA) == {'ok':True}
    assert len(calls) == 2
    assert backend.usage['calls'] == 2


def test_schema_retry_identifies_failed_constraint_without_echoing_response(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([function_response('{"ok":"test-secret"}'), function_response()]))
    backend = backends.NvidiaLLM(deepseek_config())
    assert backend.complete('critic.sources', 'p1', 's', 'u', SCHEMA) == {'ok':True}
    feedback = calls[1]['messages'][-1]['content']
    assert '$.ok' in feedback and 'type' in feedback
    assert 'test-secret' not in feedback


def test_deepseek_rejects_an_unexpected_function_and_preserves_explicit_temperature(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([function_response(name='unexpected'), function_response()]))
    backend = backends.NvidiaLLM(deepseek_config())
    assert backend.complete('critic.sources', 'p1', 's', 'u', SCHEMA, temperature=0.0) == {'ok':True}
    assert len(calls) == 2
    assert calls[0]['temperature'] == 0.0


def test_deepseek_requires_the_requested_function_instead_of_reading_reasoning_or_plain_text(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([response()] * 3))
    backend = backends.NvidiaLLM(deepseek_config())
    with pytest.raises(backends.LLMError):
        backend.complete('critic.sources', 'p1', 's', 'u', SCHEMA)
    assert len(calls) == 3


def test_truncated_json_increases_bounded_output_budget(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([response('{', 'length'), response()]))
    backend = backends.NvidiaLLM(Config(backend='hybrid'))
    backend.complete('reader', 'p1', 's', 'u', SCHEMA)
    assert calls[1]['max_tokens'] == calls[0]['max_tokens'] * 2


def test_nvidia_requires_key_without_exposing_it(monkeypatch):
    monkeypatch.delenv('NVIDIA_API_KEY', raising=False)
    with pytest.raises(backends.LLMBackendError, match='NVIDIA_API_KEY'):
        backends.NvidiaLLM(Config(backend='hybrid'))


@pytest.mark.parametrize('status,expected_calls', [(None,3), (401,1), (429,3), (503,3)])
def test_api_failures_are_bounded_and_redacted(monkeypatch, status, expected_calls):
    request = httpx.Request('POST', 'https://example.test')
    error = (openai.APITimeoutError(request=request) if status is None else
        openai.APIStatusError('test-secret response body',
            response=httpx.Response(status, request=request), body={'secret':'test-secret'}))
    calls, _ = install_client(monkeypatch, iter([error] * 3))
    backend = backends.NvidiaLLM(Config(backend='hybrid'))
    with pytest.raises(backends.LLMBackendError) as exc:
        backend.complete('reader', 'p1', 's', 'u', SCHEMA)
    assert len(calls) == expected_calls
    assert 'test-secret' not in str(exc.value)
    assert backend.usage['calls'] == expected_calls


def test_hybrid_routes_subroles_and_combines_usage(monkeypatch):
    install_client(monkeypatch, iter([response()]))
    local_calls = []
    class Local:
        usage = {'calls':1, 'by_model':{'local':1}, 'prompt_tokens':3, 'output_tokens':4, 'seconds':1.0}
        def __init__(self, cfg):pass
        def complete(self, role, *args, **kwargs):
            local_calls.append(role)
            return {'local':True}
    monkeypatch.setattr(backends, 'OllamaLLM', Local)
    backend = backends.HybridLLM(Config(backend='hybrid'))
    assert backend.complete('locator.step', 'p1', 's', 'u', SCHEMA) == {'local':True}
    assert backend.complete('reader.reconcile', 'p1', 's', 'u', SCHEMA) == {'ok':True}
    assert backend.complete('critic.sources', 'p1', 's', 'u', SCHEMA) == {'local':True}
    assert backend.complete('critic.final', 'p1', 's', 'u', SCHEMA) == {'local':True}
    assert local_calls == ['locator.step', 'critic.sources', 'critic.final']
    assert backend.usage['calls'] == 2
    assert backend.usage['prompt_tokens'] == 13
    assert backend.usage['by_model'] == {'local':1, 'z-ai/glm-5.3-flash':1}


def test_demo_hybrid_mode_runs_full_graph_with_routed_fixture_models(tmp_path, monkeypatch):
    import harness as run_demo
    routed = {'nvidia':[], 'ollama':[]}
    def fixture_backend(provider):
        class Fixture(backends.MockLLM):
            def complete(self, role, *args, **kwargs):
                routed[provider].append(role)
                return super().complete(role, *args, **kwargs)
        return Fixture
    monkeypatch.setattr(backends, 'NvidiaLLM', fixture_backend('nvidia'))
    monkeypatch.setattr(backends, 'OllamaLLM', fixture_backend('ollama'))
    monkeypatch.setattr(run_demo, 'OllamaLLM', lambda cfg:pytest.fail('Hybrid must use provider routing.'), raising=False)
    monkeypatch.setattr(run_demo, 'check_ollama', lambda cfg:None)
    record, = run_demo.run('hybrid', ['p1'], out_dir=tmp_path, quiet=True)
    assert record['label']['derived'] == 'DE'
    assert any(role.startswith('reader') for role in routed['nvidia'])
    assert any(role.startswith('critic') for role in routed['ollama'])
    assert all(role.split('.')[0] == 'reader' for role in routed['nvidia'])
    assert all(role.split('.')[0] != 'reader' for role in routed['ollama'])
    assert 'z-ai/glm-5.3-flash' in record['usage']['by_model']
    assert 'gpt-oss:20b' in record['usage']['by_model']
    assert 'deepseek-ai/deepseek-v4.1-flash' not in record['usage']['by_model']


def test_hybrid_preflight_checks_only_local_models(monkeypatch):
    import ollama
    from harness import check_ollama
    cfg = Config(backend='hybrid')
    names = {cfg.model_for(role,tier) for role in ('router','planner','librarian','locator','critic','figure_inspector')
             for tier in cfg.models}
    monkeypatch.setattr(ollama, 'list', lambda:SimpleNamespace(models=[SimpleNamespace(model=m) for m in names]))
    check_ollama(cfg)



def test_hybrid_preflight_requires_local_critic(monkeypatch):
    import ollama
    from harness import check_ollama
    cfg = Config(backend='hybrid')
    names = {cfg.model_for(role,tier) for role in ('router','planner','librarian','locator')
             for tier in cfg.models}
    monkeypatch.setattr(ollama, 'list', lambda:SimpleNamespace(models=[SimpleNamespace(model=m) for m in names]))
    with pytest.raises(SystemExit, match='ollama pull gpt-oss:20b'):
        check_ollama(cfg)


def test_nvidia_spacing_is_shared_across_backend_instances(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([response(), function_response()]))
    now = [100.0]
    def sleep(seconds):
        now[0] += seconds
    monkeypatch.setattr(backends.time, 'monotonic', lambda:now[0])
    monkeypatch.setattr(backends.time, 'sleep', sleep)
    monkeypatch.setattr(backends, '_nvidia_last_request', 0.0)
    cfg = deepseek_config()
    backends.NvidiaLLM(cfg).complete('reader', 'p1', 's', 'u', SCHEMA)
    assert now[0] == 100.0
    backends.NvidiaLLM(cfg).complete('critic', 'p2', 's', 'u', SCHEMA)
    assert now[0] == 102.0
    assert len(calls) == 2


def test_schema_failures_stop_after_three_attempts_without_saving_response(monkeypatch):
    calls, _ = install_client(monkeypatch, iter([response('test-secret')] * 3))
    backend = backends.NvidiaLLM(Config(backend='hybrid'))
    with pytest.raises(backends.LLMError) as exc:
        backend.complete('reader', 'p1', 's', 'u', SCHEMA)
    assert len(calls) == 3
    assert 'test-secret' not in str(exc.value)


def test_desk_prepare_only_saves_hybrid_config_without_loading_clients(tmp_path, monkeypatch):
    import run_desk
    import sys
    desk = tmp_path/'desk.json'
    desk.write_text('[]')
    monkeypatch.delenv('NVIDIA_API_KEY', raising=False)
    monkeypatch.setattr(run_desk, 'create_llm', lambda cfg:pytest.fail('Preparation must not start inference.'))
    monkeypatch.setattr(sys, 'argv', ['run_desk.py', '--mode', 'hybrid', '--prepare-only',
        '--desk', str(desk), '--inbox', str(tmp_path/'inbox'), '--output', str(tmp_path/'run')])
    run_desk.main()
    saved = json.loads((tmp_path/'run/reports/run_configuration.json').read_text())
    assert saved['screening']['backend'] == 'hybrid'
    assert saved['screening']['models']['small']['critic'] == 'gpt-oss:20b'
    assert 'NVIDIA_API_KEY' not in json.dumps(saved)
