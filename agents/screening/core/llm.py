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


# A string field the schema leaves unbounded gets this many characters at most. Ollama applies the schema as
# a grammar, so one runaway field (a model repeating itself inside a quote) can no longer consume the whole
# output budget and leave unterminated JSON (Baker 2024, Wongnak 2024, Savela 2022, ppat.1012171).
STRING_CAP = 2000
SHORTEN = ("\n\nYour previous answer ran past the length limit inside a text field. Keep every string short: "
           "quote at most two sentences and give reasons in a few sentences.")


def bounded(schema, cap=STRING_CAP):
    """A copy of a JSON schema in which every string without a maxLength (and no enum/const) has one."""
    if isinstance(schema, list):
        return [bounded(item, cap) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {key: bounded(value, cap) if isinstance(value, (dict, list)) else value for key, value in schema.items()}
    types = out.get('type')
    if (types == 'string' or (isinstance(types, list) and 'string' in types)) \
            and 'maxLength' not in out and 'enum' not in out and 'const' not in out:
        out['maxLength'] = cap
    return out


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
        schema = bounded(schema)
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
                    # At temperature 0 an identical retry repeats the same runaway text: vary the sampling
                    # and ask for short strings as well as giving the answer more room.
                    kwargs["options"]["num_predict"] = self.cfg.num_predict * 2
                    kwargs["options"]["temperature"] = max(temperature, 0.2) + 0.2 * attempt
                    if not kwargs["messages"][0]["content"].endswith(SHORTEN):
                        kwargs["messages"][0]["content"] += SHORTEN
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


def _action_keys_file_value(name):
    """Last-resort key lookup: the action agent's agents/action/agent/keys.py, so a key
    set up once there also works for screening. Resolved by path (no cross-package import
    coupling); a PASTE/placeholder value is ignored."""
    import importlib.util
    keys_path = Path(__file__).resolve().parents[2] / "action" / "agent" / "keys.py"
    if not keys_path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_action_keys", keys_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return None
    value = getattr(module, name, None)
    if value and not str(value).startswith(("PASTE", "sk-PASTE")):
        return value
    return None


def _strict_ready(schema):
    """True if every object in the schema already marks all its properties required.
    OpenAI strict json_schema needs that (plus additionalProperties:false, which
    _as_strict adds); schemas with genuinely optional fields are not strict-ready."""
    if not isinstance(schema, dict):
        return True
    if schema.get("type") == "object":
        props = schema.get("properties") or {}
        if set(props) != set(schema.get("required") or []):
            return False
        return all(_strict_ready(v) for v in props.values())
    if schema.get("type") == "array":
        return _strict_ready(schema.get("items") or {})
    return True


def _as_strict(schema):
    """A deep copy with additionalProperties:false on every object, for strict mode.
    Only call when _strict_ready(schema) is True."""
    import copy
    def walk(s):
        if not isinstance(s, dict):
            return s
        s = dict(s)
        if s.get("type") == "object":
            s["additionalProperties"] = False
            s["properties"] = {k: walk(v) for k, v in (s.get("properties") or {}).items()}
        elif s.get("type") == "array" and "items" in s:
            s["items"] = walk(s["items"])
        return s
    return walk(copy.deepcopy(schema))


class OpenAILLM:
    """OpenAI (or any OpenAI-compatible server) backend with JSON-schema-constrained
    output. Same complete() contract as OllamaLLM. Key resolution: OPENAI_API_KEY or
    KB_API_KEY (config.py loads a repo-root .env), then the action agent's
    agents/action/agent/keys.py as a fallback so one key serves both agents. Token
    log-probs are not requested (want_probs is unused across the screening workflow);
    images use vision content blocks."""

    def __init__(self, cfg, api_key=None, base_url=None):
        import os
        from openai import OpenAI  # imported lazily so ollama/mock runs need no openai install

        key = (api_key or os.environ.get('OPENAI_API_KEY') or os.environ.get('KB_API_KEY')
               or _action_keys_file_value('OPENAI_API_KEY'))
        url = base_url or os.environ.get('KB_BASE_URL')
        if not key and not url:
            raise LLMError("No OpenAI API key: set OPENAI_API_KEY (or KB_API_KEY) in the "
                           "environment or a repo-root .env, put it in agents/action/agent/keys.py, "
                           "or set KB_BASE_URL for a local OpenAI-compatible server.")
        self.client = OpenAI(api_key=key or 'not-needed', base_url=url)
        self.cfg = cfg
        self.usage = _new_usage()
        self.lock = threading.Lock()

    def complete(self, role, paper_id, system, user, schema, temperature=0.0,
                 tier="small", want_probs=False, images=None):
        with _inference_lock:
            return self._complete(role, paper_id, system, user, schema, temperature, tier, images)

    _TRIES = 3

    def _complete(self, role, paper_id, system, user, schema, temperature, tier, images=None):
        model = self.cfg.model_for(role, tier)
        # OpenAI's non-strict json_schema is only a hint (strict mode would need
        # additionalProperties:false and every field required on every object, which these
        # screening schemas do not have). So also state the schema in the prompt -- as the
        # Ollama backend does -- and validate required top-level fields, retrying with a
        # corrective nudge. This stops the model from silently omitting required keys.
        system = system + "\n\nReturn one complete JSON object matching this schema:\n" + json.dumps(schema)
        content = [{"type": "text", "text": user}]
        for img in (images or []):
            data = img if isinstance(img, str) else __import__("base64").b64encode(img).decode()
            content.append({"type": "image_url",
                            "image_url": {"url": data if str(data).startswith("http") else f"data:image/png;base64,{data}"}})
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": content if images else user}]
        # Strict mode GUARANTEES the required fields when the schema qualifies (all
        # properties required, no optional fields); otherwise fall back to a non-strict
        # hint plus the prompt-stated schema and the required-field retry below.
        strict = _strict_ready(schema)
        json_schema = {"name": "screening_output",
                       "schema": _as_strict(schema) if strict else schema, "strict": strict}
        kwargs = dict(model=model, messages=messages,
                      response_format={"type": "json_schema", "json_schema": json_schema})
        # Reasoning-style models reject an explicit temperature and use max_completion_tokens.
        reasoning = model.lower().startswith(("o1", "o3", "o4", "gpt-5"))
        if not reasoning:
            kwargs["temperature"] = temperature
        kwargs["max_completion_tokens" if reasoning else "max_tokens"] = self.cfg.num_predict
        # Validate the parsed output against the FULL call schema (enums, types and missing
        # fields), not just top-level required keys: non-strict mode does not enforce enums,
        # so the model can emit e.g. a tool id where an enum value belongs, which the
        # downstream screening-record schema then rejects. On a violation, nudge with the
        # exact error and retry; if it never validates, return the last parse (best-effort,
        # like the Ollama backend -- callers read fields defensively).
        try:
            from jsonschema import Draft202012Validator
            errors_for = lambda obj: [
                (".".join(map(str, e.path)) or "root", e.message)
                for e in sorted(Draft202012Validator(schema).iter_errors(obj), key=lambda e: list(e.path))][:6]
        except Exception:
            errors_for = lambda obj: []   # jsonschema unavailable: skip validation, return parse
        last = None
        parsed = None  # most recent well-formed JSON, even if schema-invalid
        for attempt in range(self._TRIES):
            t0 = time.time()
            try:
                resp = self.client.chat.completions.create(**kwargs)
            except Exception as exc:  # network / API error
                if attempt == self._TRIES - 1 and parsed is None:
                    raise LLMBackendError(f"{role}: model {model} OpenAI call failed: {exc}") from exc
                last = exc
                continue
            self._tally(model, resp, time.time() - t0)
            text = resp.choices[0].message.content or ""
            try:
                out = json.loads(text)
            except json.JSONDecodeError as e:
                last = e
                if resp.choices[0].finish_reason == "length":
                    kwargs["max_completion_tokens" if reasoning else "max_tokens"] *= 2
                continue
            parsed = out
            violations = errors_for(out)
            if violations and attempt < self._TRIES - 1:
                last = violations
                detail = "; ".join(f"{path}: {msg}" for path, msg in violations)
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user",
                                 "content": "Your JSON does not match the schema. Fix exactly these and "
                                            f"return the COMPLETE corrected JSON object: {detail}"})
                continue
            return out
        # Parsed at least once: return it even if schema-invalid (callers read defensively,
        # matching the Ollama backend). Only a total parse failure is fatal.
        if parsed is not None:
            return parsed
        raise LLMError(f"{role}: model {model} returned no valid JSON after {self._TRIES} tries: {last!r}")

    def _tally(self, model, resp, seconds):
        with self.lock:
            u = self.usage
            u["calls"] += 1
            u["by_model"][model] = u["by_model"].get(model, 0) + 1
            usage = getattr(resp, "usage", None)
            u["prompt_tokens"] += getattr(usage, "prompt_tokens", 0) or 0
            u["output_tokens"] += getattr(usage, "completion_tokens", 0) or 0
            u["seconds"] += seconds


def create_llm(cfg):
    if getattr(cfg, "backend", "ollama") == "openai":
        return OpenAILLM(cfg)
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
