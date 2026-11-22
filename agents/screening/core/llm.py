"""LLM backends for the screening workflow.

- OllamaLLM: local models via Ollama, JSON-schema-constrained output, optional
  token log-probabilities (used by the Router's confidence routing).
- MockLLM: scripted answers (fixtures/mock_responses.json) so the whole flow,
  every branch can be tested without a GPU.
- HybridLLM: NVIDIA-hosted Reader with local Ollama for other roles.

Every call names its `role` (e.g. "reader.step", "critic.final") and the
paper's model `tier`; Config.model_for() maps them to a model.
All backends expose a `usage` tally used for the cost comparison.
"""
import json
import math
import os
import threading
import time
from pathlib import Path

from .paper import offline_fixtures


class LLMError(RuntimeError):
    pass


class LLMBackendError(LLMError):
    """Inference service remains unhealthy after bounded recovery."""


_inference_lock = threading.Lock()
_nvidia_lock = threading.Lock()
_nvidia_last_request = 0.0


def _new_usage():
    return {"calls": 0, "by_model": {}, "prompt_tokens": 0, "output_tokens": 0, "seconds": 0.0}


def value_probs(logprobs, parsed):
    """Probability of each fact's chosen value, from token log-probs.

    Rebuilds the generated text from the tokens, finds each fact's
    "value": "<v>" span, and sums the log-probs of the tokens covering it.
    """
    spans, text = [], ""
    for lp in logprobs:
        start = len(text)
        text += lp["token"] if isinstance(lp, dict) else lp.token
        spans.append((start, len(text), lp["logprob"] if isinstance(lp, dict) else lp.logprob))
    probs = {}
    for fact, d in (parsed.get("facts") or {}).items():
        i = text.find(f'"{fact}"')
        j = text.find('"value"', i) if i >= 0 else -1
        k = text.find('"', text.find(":", j) + 1) if j >= 0 else -1
        if k < 0:
            continue
        start, end = k + 1, k + 1 + len(str(d.get("value", "")))
        lp_sum = sum(l for s, e, l in spans if s < end and e > start)
        probs[fact] = round(math.exp(lp_sum), 4)
    return probs


class OllamaLLM:
    def __init__(self, cfg, host=None):
        import ollama  # imported lazily so mock runs need no Ollama install

        self.client = ollama.Client(host=host) if host else ollama.Client()
        self.cfg = cfg
        self.ResponseError = ollama.ResponseError
        self.usage = _new_usage()
        self.lock = threading.Lock()
        self.backend_error = None

    def complete(self, role, paper_id, system, user, schema, temperature=0.0,
                 tier="small", want_probs=False, images=None):
        # Owner agents may run concurrently; model residency must not.
        with _inference_lock:
            if self.backend_error:
                raise LLMBackendError(self.backend_error)
            try:
                return self._complete(role, paper_id, system, user, schema,
                                      temperature, tier, want_probs, images)
            except LLMBackendError as exc:
                self.backend_error = str(exc)
                raise

    def _complete(self, role, paper_id, system, user, schema, temperature,
                  tier, want_probs, images=None):
        model = self.cfg.model_for(role, tier)
        system += "\n\nReturn one complete JSON object matching this schema:\n" + json.dumps(schema)
        message = {"role": "user", "content": user, **({"images": list(images)} if images else {})}
        kwargs = dict(model=model, format=schema, keep_alive=0,
                      messages=[{"role": "system", "content": system}, message],
                      options={"temperature": temperature,
                               "num_ctx": self.cfg.critic_num_ctx if role.split(".")[0] == "critic" else self.cfg.num_ctx,
                               "num_predict": self.cfg.num_predict})
        if want_probs:
            kwargs["logprobs"] = True
        last = None
        thinking = "low" if model.split(":")[0] == "gpt-oss" else False
        for attempt in range(2):  # one retry on malformed or truncated JSON
            t0 = time.time()
            try:
                try:
                    resp = self.client.chat(think=thinking, **kwargs)
                except self.ResponseError as exc:
                    message = str(exc).lower()
                    if 'think' not in message or not any(s in message for s in ('does not support', 'not supported', 'unsupported')):
                        raise
                    resp = self.client.chat(**kwargs)
                self._tally(model, resp, time.time() - t0)
                if getattr(resp, 'error', None):
                    raise LLMBackendError(str(resp.error))
                if not resp.message.content and not getattr(resp, 'done_reason', None) and resp.eval_count is None:
                    raise LLMBackendError('empty backend response (no completion metadata)')
            except (self.ResponseError, ConnectionError, LLMBackendError) as exc:
                if attempt:
                    raise LLMBackendError(f'{role}: model {model} backend failed after recovery: {exc}') from exc
                try:
                    self.client.generate(model=model, keep_alive=0)
                except Exception as recovery_error:
                    raise LLMBackendError(f'{role}: model {model} recovery failed: {recovery_error}; original: {exc}') from recovery_error
                continue
            try:
                out = json.loads(resp.message.content)
            except json.JSONDecodeError as e:
                last = e
                if attempt == 0 and getattr(resp, "done_reason", None) == "length":
                    kwargs["options"]["num_predict"] = self.cfg.num_predict * 2
                continue
            if want_probs and resp.logprobs:
                out["_value_probs"] = value_probs(resp.logprobs, out)
            return out
        raise LLMError(f"{role}: model {model} returned invalid JSON twice: {last}; "
                       f"done_reason={getattr(resp, 'done_reason', None)}, "
                       f"output_tokens={resp.eval_count}, "
                       f"content_chars={len(resp.message.content or '')}, "
                       f"num_predict={kwargs['options']['num_predict']}")

    def _tally(self, model, resp, seconds):
        with self.lock:
            u = self.usage
            u["calls"] += 1
            u["by_model"][model] = u["by_model"].get(model, 0) + 1
            u["prompt_tokens"] += resp.prompt_eval_count or 0
            u["output_tokens"] += resp.eval_count or 0
            u["seconds"] += seconds


class NvidiaLLM:
    """Schema-validated JSON actions; tools still execute in the local harness."""

    def __init__(self, cfg):
        import openai

        key = os.environ.get('NVIDIA_API_KEY', '').strip()
        if not key:
            raise LLMBackendError('Set NVIDIA_API_KEY in the repository .env or environment before using hybrid mode.')
        self.client = openai.OpenAI(base_url='https://integrate.api.nvidia.com/v1',
                                    api_key=key, timeout=180.0, max_retries=0)
        self.cfg = cfg
        self.usage = _new_usage()
        self.APIError = openai.APIError

    def complete(self, role, paper_id, system, user, schema, temperature=None,
                 tier='small', want_probs=False, images=None):
        import jsonschema

        if images:
            raise LLMError(f'{role}: images are only supported by local Ollama models')

        # One shared process-wide gate across both models and all papers.
        # Conservative pacing is not a guarantee of NVIDIA's account quota.
        global _nvidia_last_request
        model = self.cfg.model_for(role, tier)
        function_result = model == 'deepseek-ai/deepseek-v4.1-flash'
        if temperature is None:
            temperature = 1.0 if function_result else 0.0
        system += '\n\nReturn only one complete JSON object matching this schema:\n' + json.dumps(schema)
        messages = [{'role':'system', 'content':system}, {'role':'user', 'content':user}]
        max_tokens = self.cfg.nvidia_max_tokens
        # Hosted DeepSeek returns reliable structured answers through tool_calls;
        # this function only carries JSON and is never executed by the harness.
        if function_result:
            output_options = {'top_p':0.95, 'timeout':600.0, 'tools':[{'type':'function', 'function': {
                'name':'submit_screening_response', 'description':'Return the screening assessment as structured data.',
                'parameters':schema}}], 'tool_choice': {
                    'type':'function', 'function':{'name':'submit_screening_response'}}}
        else:
            output_options = {'response_format': {'type':'json_schema', 'json_schema': {
                'name':'screening_response', 'schema':schema}}, 'reasoning_effort':self.cfg.glm_reasoning_effort}
        with _nvidia_lock:
            for attempt in range(3):
                time.sleep(max(0.0, 2.0 - (time.monotonic() - _nvidia_last_request)))
                _nvidia_last_request = time.monotonic()
                t0 = time.monotonic()
                u = self.usage
                u['calls'] += 1
                u['by_model'][model] = u['by_model'].get(model, 0) + 1
                try:
                    resp = self.client.chat.completions.create(
                        model=model, messages=messages, temperature=temperature,
                        max_tokens=max_tokens, stream=False, **output_options)
                except self.APIError as exc:
                    status = getattr(exc, 'status_code', None)
                    retryable = status is None or status in {408, 429} or status >= 500
                    if not retryable or attempt == 2:
                        # Do not persist provider bodies, prompts or credentials in desk errors.
                        raise LLMBackendError(f'{role}: NVIDIA {model} request failed (HTTP {status or "connection"}).') from None
                    time.sleep(2 ** (attempt + 1))
                    continue
                finally:
                    u['seconds'] += time.monotonic() - t0
                if resp.usage:
                    u['prompt_tokens'] += resp.usage.prompt_tokens or 0
                    u['output_tokens'] += resp.usage.completion_tokens or 0
                choice = resp.choices[0] if resp.choices else None
                message = choice.message if choice else None
                try:
                    if function_result:
                        calls = getattr(message, 'tool_calls', None) or []
                        content = (calls[0].function.arguments if len(calls) == 1
                                   and calls[0].type == 'function'
                                   and calls[0].function.name == 'submit_screening_response' else '')
                    else:
                        content = getattr(message, 'content', None) or ''
                    content = content.strip()
                    lines = content.splitlines()
                    if len(lines) >= 3 and lines[0] in {'```', '```json'} and lines[-1] == '```':
                        content = '\n'.join(lines[1:-1])
                    out = json.loads(content)
                    if not isinstance(out, dict):
                        raise ValueError('expected object')
                    jsonschema.validate(out, schema)
                    return out
                except (ValueError, jsonschema.ValidationError) as exc:
                    failure = (f'Schema constraint {exc.validator} failed at {exc.json_path}.'
                               if isinstance(exc, jsonschema.ValidationError) else 'Response is not a JSON object.')
                    if attempt == 2:
                        raise LLMError(f'{role}: NVIDIA {model} returned invalid or schema-incompatible JSON after 3 attempts. {failure}') from None
                    if choice and choice.finish_reason == 'length':
                        max_tokens = self.cfg.nvidia_max_tokens * 2
                    messages = messages[:2] + [{'role':'user', 'content':
                        failure + ' Return only a JSON object matching the supplied schema.'}]


class HybridLLM:
    def __init__(self, cfg):
        self.nvidia = NvidiaLLM(cfg)
        self.ollama = OllamaLLM(cfg)

    def complete(self, role, *args, **kwargs):
        backend = self.nvidia if role.split('.')[0] == 'reader' else self.ollama
        return backend.complete(role, *args, **kwargs)

    @property
    def usage(self):
        usage = _new_usage()
        for backend in (self.ollama, self.nvidia):
            for key in ('calls', 'prompt_tokens', 'output_tokens', 'seconds'):
                usage[key] += backend.usage[key]
            for model, calls in backend.usage['by_model'].items():
                usage['by_model'][model] = usage['by_model'].get(model, 0) + calls
        return usage


def create_llm(cfg):
    return HybridLLM(cfg) if cfg.backend == 'hybrid' else OllamaLLM(cfg)


class MockLLM:
    """Replays scripted responses per (paper, role) in order."""

    def __init__(self, cfg, path=None):
        self.script = json.loads(Path(path or offline_fixtures() / "mock_responses.json").read_text())
        self.cfg = cfg
        self.cursor = {}
        self.usage = _new_usage()
        self.lock = threading.Lock()  # LangGraph may run owner agents in parallel

    def complete(self, role, paper_id, system, user, schema, temperature=0.0,
                 tier="small", want_probs=False, images=None):
        with self.lock:
            queue = self.script.get(paper_id, {}).get(role)
            i = self.cursor.get((paper_id, role), 0)
            if not queue or i >= len(queue):
                raise LLMError(f"mock script has no response #{i + 1} for {paper_id}/{role}")
            self.cursor[(paper_id, role)] = i + 1
            model = self.cfg.model_for(role, tier)
            self.usage["calls"] += 1
            self.usage["by_model"][model] = self.usage["by_model"].get(model, 0) + 1
            out = json.loads(json.dumps(queue[i]))  # deep copy
            if not want_probs:
                out.pop("_value_probs", None)
            return out
