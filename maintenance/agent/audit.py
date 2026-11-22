"""Append-only audit trail of everything the maintenance agent does.

One JSON object per line in audit.jsonl. Every event carries a sequence number, a UTC timestamp,
the run id, the paper key, an event name and a data dict, plus a hash chained to the previous
line: hash = sha256(previous hash + this event's canonical JSON). Editing, deleting or reordering
any line breaks the chain, and verify() says where.

Two kinds of events:
  - AuditHandler (a LangChain callback) records what happens INSIDE the graph without changing a
    node: every node start/end/pause, every model prompt and response (including the tool calls a
    structured proposal arrives as), and every tool call with its input and output.
  - The caller records what happens AROUND the graph with AuditLog.record(): intake, the human
    decision, rows built, KB writes, run start and end.

The handler sets raise_error: if an event cannot be written, the run stops instead of carrying on
with a silent gap in the record.
"""
import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler

GENESIS = "0" * 64
MAX_TEXT = 50_000        # per prompt message / tool output; the full text's sha256 is kept alongside
MAX_ITEMS = 200          # per list


def sha256_text(text) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def clip(text, limit=MAX_TEXT):
    """Text capped at `limit` characters. Longer text becomes {text, truncated, chars, sha256}."""
    text = "" if text is None else str(text)
    if len(text) <= limit:
        return text
    return {"text": text[:limit], "truncated": True, "chars": len(text), "sha256": sha256_text(text)}


def jsonable(value, depth=0):
    """A JSON-safe copy of anything a node, model or tool hands back (pydantic, messages, ...)."""
    if depth > 6:
        return clip(repr(value), 500)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return clip(value)
    if isinstance(value, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in list(value.items())[:MAX_ITEMS]}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v, depth + 1) for v in list(value)[:MAX_ITEMS]]
    if hasattr(value, "model_dump"):
        try:
            return jsonable(value.model_dump(), depth + 1)
        except Exception:
            pass
    if hasattr(value, "content") and hasattr(value, "type"):          # a LangChain message
        out = {"role": value.type, "content": jsonable(value.content, depth + 1)}
        if getattr(value, "tool_calls", None):
            out["tool_calls"] = jsonable(value.tool_calls, depth + 1)
        if getattr(value, "tool_call_id", None):
            out["tool_call_id"] = value.tool_call_id
        if getattr(value, "name", None):
            out["name"] = value.name
        return out
    return clip(repr(value), 2000)


class AuditLog:
    """The ledger file. Continues the chain when the file already has events (a second run)."""

    def __init__(self, path, run_id):
        self.path, self.run_id, self.paper = Path(path), run_id, None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.seq, self.prev = 0, GENESIS
        if self.path.exists() and self.path.stat().st_size:
            last = self.path.read_text(encoding="utf-8").strip().splitlines()[-1]
            event = json.loads(last)
            self.seq, self.prev = event["seq"], event["hash"]

    def record(self, event, **data):
        with self._lock:
            self.seq += 1
            body = {"seq": self.seq, "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "run_id": self.run_id, "paper": self.paper, "event": event, "data": jsonable(data)}
            digest = sha256_text(self.prev + _canonical(body))
            line = _canonical({**body, "prev": self.prev, "hash": digest})
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
            self.prev = digest
            return self.seq


def read_events(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def verify(path):
    """(ok, problem). Re-computes the whole chain: a changed, removed or reordered line is reported."""
    prev, expected_seq = GENESIS, 1
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            return False, f"line {n}: blank line"
        try:
            event = json.loads(line)
        except ValueError:
            return False, f"line {n}: not valid JSON"
        body = {k: event.get(k) for k in ("seq", "ts", "run_id", "paper", "event", "data")}
        if event.get("prev") != prev:
            return False, f"line {n}: does not follow the previous event (a line was removed or moved)"
        if event.get("seq") != expected_seq:
            return False, f"line {n}: sequence {event.get('seq')}, expected {expected_seq}"
        if event.get("hash") != sha256_text(prev + _canonical(body)):
            return False, f"line {n}: content does not match its hash (the line was edited)"
        prev, expected_seq = event["hash"], expected_seq + 1
    return True, None


# ------------------------------------------------------------ what goes in a node_end
def _update_summary(outputs) -> dict:
    """A node's state update, without re-logging the whole conversation on every step."""
    if not isinstance(outputs, dict):
        return {"output": jsonable(outputs)}
    out = {}
    for key, value in outputs.items():
        if key == "messages":
            msgs = value if isinstance(value, list) else [value]
            out["messages_added"] = [{"role": getattr(m, "type", "?"),
                                      "chars": len(str(getattr(m, "content", ""))),
                                      "tool_calls": [t.get("name") for t in (getattr(m, "tool_calls", None) or [])]}
                                     for m in msgs]
        else:
            out[key] = jsonable(value)
    return out


class AuditHandler(BaseCallbackHandler):
    """Pass in the graph config: graph.invoke(state, {"callbacks": [AuditHandler(log)], ...})."""
    raise_error = True      # a failed write must stop the run, not be swallowed

    def __init__(self, log: AuditLog):
        self.log = log
        self._nodes, self._timers = {}, {}

    # -- graph nodes and routing decisions
    def on_chain_start(self, serialized, inputs, *, run_id, metadata=None, **kwargs):
        node = (metadata or {}).get("langgraph_node")
        name = kwargs.get("name") or ""
        if name.startswith("route_"):                       # a conditional edge: where the graph goes next
            self._nodes[run_id] = "\0" + name
            return
        if node and name == node:
            self._nodes[run_id] = node
            self._timers[run_id] = time.monotonic()
            state = inputs if isinstance(inputs, dict) else {}
            self.log.record("node_start", node=node, attempt=state.get("attempt"), status=state.get("status"))

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        node = self._nodes.pop(run_id, None)
        if node and node.startswith("\0"):
            self.log.record("route", router=node[1:], next=jsonable(outputs))
        elif node:
            seconds = round(time.monotonic() - self._timers.pop(run_id, time.monotonic()), 3)
            self.log.record("node_end", node=node, seconds=seconds, update=_update_summary(outputs))

    def on_chain_error(self, error, *, run_id, **kwargs):
        node = self._nodes.pop(run_id, None)
        if node and node.startswith("\0"):
            self.log.record("route_error", router=node[1:], error=f"{type(error).__name__}: {error}")
        elif node:
            self._timers.pop(run_id, None)
            paused = type(error).__name__ in ("GraphInterrupt", "NodeInterrupt")
            self.log.record("node_paused" if paused else "node_error", node=node,
                            error=None if paused else f"{type(error).__name__}: {error}")

    # -- model calls
    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
        self._timers[run_id] = time.monotonic()
        params = kwargs.get("invocation_params") or {}
        self.log.record("model_call", node=(metadata or {}).get("langgraph_node"),
                        model=params.get("model") or params.get("model_name") or params.get("_type"),
                        messages=[[jsonable(m) for m in batch] for batch in messages])

    def on_llm_start(self, serialized, prompts, *, run_id, metadata=None, **kwargs):
        self._timers[run_id] = time.monotonic()
        self.log.record("model_call", node=(metadata or {}).get("langgraph_node"),
                        model=(kwargs.get("invocation_params") or {}).get("model"),
                        prompts=[clip(p) for p in prompts])

    def on_llm_end(self, response, *, run_id, **kwargs):
        seconds = round(time.monotonic() - self._timers.pop(run_id, time.monotonic()), 3)
        gens = []
        for batch in response.generations:
            for g in batch:
                message = getattr(g, "message", None)
                gens.append({"text": clip(g.text),
                             "tool_calls": jsonable(getattr(message, "tool_calls", None) or []),
                             "usage": jsonable(getattr(message, "usage_metadata", None))})
        self.log.record("model_response", seconds=seconds, generations=gens)

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._timers.pop(run_id, None)
        self.log.record("model_error", error=f"{type(error).__name__}: {error}")

    # -- tool calls
    def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
        self._timers[run_id] = time.monotonic()
        self.log.record("tool_call", tool=(serialized or {}).get("name") or kwargs.get("name"),
                        input=jsonable(inputs if inputs is not None else input_str))

    def on_tool_end(self, output, *, run_id, **kwargs):
        seconds = round(time.monotonic() - self._timers.pop(run_id, time.monotonic()), 3)
        content = getattr(output, "content", output)
        self.log.record("tool_result", seconds=seconds, output=clip(content))

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._timers.pop(run_id, None)
        self.log.record("tool_error", error=f"{type(error).__name__}: {error}")
