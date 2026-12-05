"""Token-usage tracking for the action agent.

Every chat model built by agent/llm.py gets a shared callback handler (attached once at
construction). The handler counts input/output tokens across ALL model roles (planner, mapper,
verifier) and every structured or tool-bound call, because langchain fires on_llm_end for the
underlying model regardless of how with_structured_output/bind_tools wraps it.

A run writes its own total to a per-thread JSON line so the batch orchestrator
(scripts/run_opkc_digested.py) can report tokens per paper and a grand total, without the action
agent needing to know about the orchestrator. The sink file is chosen by the KB_TOKEN_LOG
environment variable; when it is unset, tokens are still counted in-process (reset_usage/get_usage)
but nothing is written, so normal runs and tests are unaffected.
"""
import json
import os
import threading
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler


# Field names langchain/providers use for the two token counts, in priority order.
_INPUT_KEYS = ("input_tokens", "prompt_tokens", "prompt_eval_count")
_OUTPUT_KEYS = ("output_tokens", "completion_tokens", "eval_count")


def _first(mapping, keys):
    for key in keys:
        value = (mapping or {}).get(key)
        if isinstance(value, (int, float)) and value:
            return int(value)
    return 0


class UsageTracker(BaseCallbackHandler):
    """Thread-safe accumulator of token counts over a model's lifetime.

    Robust across providers: reads usage from the generation message's usage_metadata
    (Ollama/OpenAI/Anthropic via langchain_core) and from llm_output['token_usage'] as a
    fallback, so a count is captured wherever the provider puts it. A call that reports no
    usage simply adds zero rather than failing the run."""

    def __init__(self):
        self._lock = threading.Lock()
        self.input_tokens = 0
        self.output_tokens = 0
        self.calls = 0

    # --- counting -------------------------------------------------------------------
    def _add(self, input_tokens, output_tokens):
        with self._lock:
            self.input_tokens += int(input_tokens or 0)
            self.output_tokens += int(output_tokens or 0)
            self.calls += 1

    def on_llm_end(self, response, **kwargs):
        in_tokens = out_tokens = 0
        # 1) Per-generation message usage_metadata (the normalized location in langchain_core).
        for batch in getattr(response, "generations", None) or []:
            for generation in batch or []:
                message = getattr(generation, "message", None)
                usage = getattr(message, "usage_metadata", None)
                if usage:
                    in_tokens += _first(usage, _INPUT_KEYS)
                    out_tokens += _first(usage, _OUTPUT_KEYS)
        # 2) Fallback: provider aggregate in llm_output (e.g. OpenAI token_usage, Ollama eval counts).
        if not (in_tokens or out_tokens):
            llm_output = getattr(response, "llm_output", None) or {}
            usage = llm_output.get("token_usage") or llm_output.get("usage") or llm_output
            in_tokens = _first(usage, _INPUT_KEYS)
            out_tokens = _first(usage, _OUTPUT_KEYS)
        self._add(in_tokens, out_tokens)

    # --- reporting ------------------------------------------------------------------
    def snapshot(self) -> dict:
        with self._lock:
            return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                    "total_tokens": self.input_tokens + self.output_tokens, "model_calls": self.calls}

    def reset(self):
        with self._lock:
            self.input_tokens = self.output_tokens = self.calls = 0


# One shared tracker per process: every model built in agent/llm.py registers it, so the totals
# cover all roles and wrappers of the current run.
TRACKER = UsageTracker()


def reset_usage():
    TRACKER.reset()


def get_usage() -> dict:
    return TRACKER.snapshot()


def _log_path():
    path = os.environ.get("KB_TOKEN_LOG")
    return Path(path) if path else None


def record_run(thread_id: str, screening_key: str | None = None, doi: str | None = None,
               status: str | None = None, extra: dict | None = None) -> dict | None:
    """Append this run's token totals to the KB_TOKEN_LOG file (one JSON object per line) and
    return the snapshot. No-op (returns the snapshot) when KB_TOKEN_LOG is unset. Appends are
    atomic per line; the orchestrator sums the lines afterwards."""
    snapshot = get_usage()
    path = _log_path()
    if path is None:
        return snapshot
    entry = {"thread_id": thread_id, "screening_key": screening_key, "doi": doi,
             "status": status, **snapshot}
    if extra:
        entry.update(extra)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return snapshot
