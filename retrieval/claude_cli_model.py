"""Run a Pydantic AI agent on a Claude subscription, through the `claude -p` CLI.

Pydantic AI normally calls a model API with an API key. If you have a Claude
subscription (Claude Code) instead, this adapter turns each model step into one
headless `claude -p` call:

  1. render the conversation so far (instructions, tools, tool results) as text
  2. ask Claude for the next step as JSON: {"thought", "tool_calls": [{name, args}]}
  3. hand the tool calls back to Pydantic AI, which runs the tools and loops

Pydantic AI still owns the loop, the tools and the output validation; only the
model call is swapped. Claude Code's own tools are switched off (`--tools ""`),
so the model can only act through this agent's tools. Every call's tokens and
cost are recorded in `self.calls` for the efficiency report.

Use it with:  Agent(claude_cli_model("sonnet"), ...)
"""
import json
import subprocess
import tempfile
import time

from pydantic_ai.messages import (ModelRequest, ModelResponse, RetryPromptPart, SystemPromptPart,
                                  TextPart, ToolCallPart, ToolReturnPart, UserPromptPart)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

SYSTEM = """You are the reasoning step of an agent. This session has no native tools: you act
only by writing actions into your JSON answer. Each turn you read the conversation so far and
list the next actions; the agent runs them in order and shows you their results next turn.

Reply with JSON only: {"thought": "<one or two sentences>", "actions": [{"action": ..., "args": {...}}]}
List several actions in one turn when they do not depend on each other (it saves turns).
When the task is done, and only after you have read the results of your earlier actions, use the
finishing action named below with the complete result, alone in its own turn."""

NOT_STARTED = """NOTE: your last answer tried to finish before any action had run. The actions
listed above are not native tools; they run only when you write them in the "actions" list of
your JSON answer. Start the task now by listing your first actions."""

MAX_RESULT_CHARS = 15000  # long tool results are cut so the transcript stays small (about 25 search hits fit)


def _tool_block(tools):
    return "\n\n".join(
        f"- {t.name}: {t.description or ''}\n  args schema: {json.dumps(t.parameters_json_schema)}"
        for t in tools)


def _render(messages):
    lines = []
    for m in messages:
        for p in m.parts:
            if isinstance(p, SystemPromptPart):
                continue
            if isinstance(p, UserPromptPart):
                lines.append(f"USER:\n{p.content}")
            elif isinstance(p, ToolReturnPart):
                content = p.content if isinstance(p.content, str) else json.dumps(p.content, default=str)
                if len(content) > MAX_RESULT_CHARS:
                    content = content[:MAX_RESULT_CHARS] + f" ...[cut, {len(content)} chars]"
                lines.append(f"RESULT of {p.tool_name} [{p.tool_call_id}]:\n{content}")
            elif isinstance(p, RetryPromptPart):
                lines.append(f"ERROR from {p.tool_name or 'the last step'}:\n{p.model_response()}")
            elif isinstance(p, TextPart) and p.content:
                lines.append(f"YOU (thought): {p.content}")
            elif isinstance(p, ToolCallPart):
                lines.append(f"YOU ACTED {p.tool_name}({json.dumps(p.args_as_dict())}) "
                             f"[{p.tool_call_id}]")
    return "\n\n".join(lines)


class ClaudeCLI:
    def __init__(self, model="sonnet", effort=None, timeout=600):
        self.model, self.effort, self.timeout = model, effort, timeout
        self.calls = []  # one dict per model call: tokens, cost_usd, seconds
        self.failures = []  # CLI calls that returned no usable answer (retried once)
        self.workdir = tempfile.mkdtemp(prefix="retrieval-claude-")

    def __call__(self, messages: list, info: AgentInfo) -> ModelResponse:
        tools = list(info.function_tools) + list(info.output_tools)
        output_names = [t.name for t in info.output_tools]
        system = (f"{SYSTEM}\nFinishing action: {', '.join(output_names)}.\n\n"
                  f"# Agent instructions\n{info.instructions or ''}\n\n"
                  f"# Actions\n{_tool_block(tools)}")
        schema = {"type": "object", "required": ["thought", "actions"], "properties": {
            "thought": {"type": "string"},
            "actions": {"type": "array", "minItems": 1, "items": {
                "type": "object", "required": ["action", "args"],
                "properties": {"action": {"type": "string", "enum": [t.name for t in tools]},
                               "args": {"type": "object"}}}}}}
        # A bare session: no built-in tools, MCP servers, skills or user settings, run from an
        # empty folder so no CLAUDE.md or project memory is loaded. This keeps the fixed
        # overhead per call around 1k tokens instead of tens of thousands.
        cmd = ["claude", "-p", "--model", self.model, "--tools", "", "--system-prompt", system,
               "--no-session-persistence", "--output-format", "json",
               "--json-schema", json.dumps(schema), "--max-turns", "3",
               "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "local"]
        if self.effort:
            cmd += ["--effort", self.effort]

        prompt = _render(messages)
        started = any(isinstance(p, ToolReturnPart) and p.tool_name not in output_names
                      for m in messages for p in m.parts)
        call = {"input_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
                "output_tokens": 0, "cost_usd": 0.0, "seconds": 0.0, "attempts": 0}
        actions, out = None, {}
        for _ in range(3):  # retry if the CLI gives no usable answer, or quits before starting
            out = self._ask(cmd, prompt, call)
            actions = out.get("actions") if out else None
            if not actions:
                continue
            if not started and all(a["action"] in output_names for a in actions):
                prompt = _render(messages) + "\n\n" + NOT_STARTED
                actions = None
                continue
            break
        if not actions:
            raise RuntimeError(f"claude -p returned no usable answer: {self.failures[-3:]}")
        call["actions"] = [a["action"] for a in actions]
        self.calls.append(call)

        if len(actions) > 1:  # finishing in the same turn as other actions would drop their results
            actions = [a for a in actions if a["action"] not in output_names] or actions[:1]
        parts = [TextPart(out["thought"])] if out.get("thought") else []
        parts += [ToolCallPart(a["action"], a.get("args") or {}) for a in actions]
        usage = RequestUsage(input_tokens=call["input_tokens"] + call["cache_read_tokens"]
                             + call["cache_write_tokens"],
                             cache_read_tokens=call["cache_read_tokens"],
                             cache_write_tokens=call["cache_write_tokens"],
                             output_tokens=call["output_tokens"])
        return ModelResponse(parts=parts, usage=usage, model_name=f"claude-cli:{self.model}")

    def _ask(self, cmd, prompt, call):
        """One `claude -p` run. Adds its tokens and cost to `call`; returns the JSON answer or {}."""
        t0 = time.time()
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                              timeout=self.timeout, cwd=self.workdir)
        data = _parse(proc.stdout)
        u = data.get("usage", {})
        call["attempts"] += 1
        call["seconds"] = round(call["seconds"] + time.time() - t0, 1)
        call["input_tokens"] += u.get("input_tokens", 0)
        call["cache_read_tokens"] += u.get("cache_read_input_tokens", 0)
        call["cache_write_tokens"] += u.get("cache_creation_input_tokens", 0)
        call["output_tokens"] += u.get("output_tokens", 0)
        call["cost_usd"] += data.get("total_cost_usd", 0.0)
        out = data.get("structured_output")
        if out is None and data.get("result"):
            out = _parse(data["result"])
        if not out:
            self.failures.append({"returncode": proc.returncode, "subtype": data.get("subtype"),
                                  "stdout": proc.stdout[-1500:], "stderr": proc.stderr[-500:]})
        return out or {}


def _parse(stdout):
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        return {}


def claude_cli_model(model="sonnet", effort=None):
    """A FunctionModel backed by `claude -p`; `.function` keeps the per-call usage log."""
    return FunctionModel(ClaudeCLI(model, effort), model_name=f"claude-cli:{model}")
