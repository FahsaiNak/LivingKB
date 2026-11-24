"""LLM backends for the screening workflow.

- OllamaLLM: local models via Ollama, JSON-schema-constrained output, optional
  token log-probabilities (used by the Router's confidence routing).
- MockLLM: scripted answers (fixtures/mock_responses.json) so the whole flow,
  every branch can be tested without a GPU.

Every call names its `role` (e.g. "reader.step", "critic.final") and the
paper's model `tier`; Config.model_for() maps them to a model.
All backends expose a `usage` tally used for the cost comparison.
"""
import json
import math
import threading
import time
from pathlib import Path

from .paper import offline_fixtures
from agents.common import runtime


class LLMError(RuntimeError):
    pass


class LLMBackendError(LLMError):
    """Inference service remains unhealthy after bounded recovery."""


_inference_lock = threading.Lock()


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

        self.client = ollama.Client(host=host or runtime.ollama_host())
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
        for attempt in range(3):  # retries on malformed, truncated or empty JSON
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
                if attempt >= 1:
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
                if getattr(resp, "done_reason", None) == "length":
                    kwargs["options"]["num_predict"] = self.cfg.num_predict * 2
                elif not (resp.message.content or '').strip():
                    # A reasoning model can stop after its hidden reasoning with no answer; an identical
                    # retry repeats it, so vary the sampling and give the answer more room.
                    kwargs["options"]["temperature"] = max(temperature, 0.2) + 0.2 * (attempt + 1)
                    kwargs["options"]["num_predict"] = self.cfg.num_predict * 2
                continue
            if want_probs and resp.logprobs:
                out["_value_probs"] = value_probs(resp.logprobs, out)
            return out
        raise LLMError(f"{role}: model {model} returned invalid JSON after 3 attempts: {last}; "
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


def create_llm(cfg):
    return OllamaLLM(cfg)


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
