import json
import os
import sqlite3
from pathlib import Path

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
# >>> CHANGED: ChatOllama import removed; the model now comes from agent/llm.py
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from agent import settings
from agent.checks import validate
from agent.columns import normalize_proposal
from agent.database import apply_proposal, compact, kb_columns, select
from agent.intake import proposal_links, screening_context
from agent.llm import make_chat_model, structured   # >>> NEW
from agent.models import KBChangeProposal, ValidationResult
from agent.prompts import SCREENING_NOTE, SYSTEM_PROMPT
from agent.state import AgentState
from agent.tools import TOOLS
from agent.verifier import verify_proposal

MODEL_NAME = settings.model_name()
MAX_TOOL_STEPS = 8   # tool rounds per attempt (stops endless tool loops)
PROPOSALS_DIR = Path(os.environ.get("KB_PROPOSALS_DIR", "data/proposals"))

# >>> CHANGED: was a hard-wired ChatOllama(...). Provider, model, key and URL now come from
# settings (KB_PROVIDER / KB_MODEL / agent/keys.py). The Ollama-only knobs (num_ctx, reasoning)
# are applied inside agent/llm.py. Names llm_with_tools / proposal_llm are kept: scripted.install() swaps them.
llm = make_chat_model("main")
llm_with_tools = llm.bind_tools(TOOLS)
proposal_llm = structured(llm, KBChangeProposal)


def _screening_text(state) -> str:
    target = state.get("envelope") or state.get("screening")
    return screening_context(target) if target else ""


def _tool_steps(messages) -> int:
    """ToolMessages since the last human message (= in the current attempt)."""
    n = 0
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            break
        if isinstance(m, ToolMessage):
            n += 1
    return n


# ==========================================================
# AGENT NODE (tool-using exploration)
# ==========================================================

def agent_node(state: AgentState):
    messages = state.get("messages") or []

    if not messages:
        context = _screening_text(state)
        prompt = (
            f"SOURCE PAPER\n============\n\n{state['paper_text']}\n\n"
            + (f"{SCREENING_NOTE}\n{context}\n\n" if context else "")
            + "Determine the appropriate OPKC knowledge-base action.\n\n"
              "You must inspect the schema and search the existing database "
              "before proposing a change.\n\n"
              "Do not directly modify the database.\n"
        )
        messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
        response = llm_with_tools.invoke(messages)
        return {"messages": messages + [response]}

    # The model must see the tool results from earlier rounds.
    # (The previous version rebuilt a two-message prompt on every call, so
    # tool output never reached the model and it kept repeating tool calls.)
    return {"messages": [llm_with_tools.invoke(messages)]}


tool_node = ToolNode(TOOLS)


def route_after_agent(state: AgentState):
    messages = state.get("messages") or []
    if not messages:
        return "proposal"
    if getattr(messages[-1], "tool_calls", None) and _tool_steps(messages) < MAX_TOOL_STEPS:
        return "tools"
    return "proposal"


# ==========================================================
# PROPOSAL NODE (structured output)
# ==========================================================

def proposal_node(state: AgentState):
    messages = state.get("messages") or []

    tool_context = "\n\n".join(
        f"[{getattr(m, 'name', None) or 'tool'}] {str(m.content)[:3000]}"
        for m in messages if isinstance(m, ToolMessage)
    )
    context = _screening_text(state)
    feedback = state.get("agent_feedback") or []

    prompt = f"""
Produce the final OPKC KBChangeProposal.

SOURCE PAPER
============

{state['paper_text']}

{SCREENING_NOTE + chr(10) + context if context else ''}

==================================================
KB TOOL RESULTS FROM THIS RUN
==================================================

{tool_context or '(none)'}

==================================================
PREVIOUS FEEDBACK (fix these)
==================================================

{chr(10).join('- ' + f for f in feedback) or '(none)'}

Return only the structured proposal.

Be conservative. Do not invent values.

Every change needs evidence_ids, and every Evidence item needs either an
exact "quote" from the paper or an upstream "tool_call_id".
"""
    proposal = proposal_llm.invoke(prompt)

    # Speak the CSV's vocabulary from here on ("Time" -> TimeDays), whatever the model wrote.
    proposal, _ = normalize_proposal(proposal, kb_columns())

    # Link to the screening record deterministically; never trust the LLM for ids.
    record = state.get("screening")
    if record:
        proposal = proposal.model_copy(update=proposal_links(record))

    # One proposal = one attempt (previously every tool round counted).
    return {"proposal": proposal, "attempt": state.get("attempt", 0) + 1}


# ==========================================================
# DETERMINISTIC VALIDATION
# ==========================================================

def validation_node(state: AgentState):
    errors, warnings = validate(state["proposal"], state["paper_text"], state.get("screening"))
    return {"validation": ValidationResult(valid=not errors, errors=errors, warnings=warnings)}


def _out_of_attempts(state) -> bool:
    return state.get("attempt", 1) >= state.get("max_attempts", 3)


def route_after_validation(state: AgentState):
    if state["validation"].valid:
        return "verify"
    return "failed" if _out_of_attempts(state) else "retry"


# >>> NEW: OpenAI/Anthropic reject a conversation where an AI tool call has no ToolMessage after it.
# That happens when MAX_TOOL_STEPS cuts the tool loop short. Ollama tolerated it; others do not.
def _close_dangling_tool_calls(state):
    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    return [ToolMessage(content="Skipped: tool step limit reached.", tool_call_id=tc["id"],
                        name=tc.get("name"))
            for tc in (getattr(last, "tool_calls", None) or [])]


# >>> CHANGED: takes `state` so dangling tool calls can be closed first
def _feedback(state, items):
    return {
        "agent_feedback": items,
        "messages": _close_dangling_tool_calls(state) + [HumanMessage(
            content="Your previous proposal was rejected. Fix these issues "
                    "(use your tools again if needed):\n" + "\n".join(f"- {i}" for i in items))],
    }


def retry_node(state: AgentState):
    return _feedback(state, state["validation"].errors)   # >>> CHANGED: passes state


# ==========================================================
# VERIFICATION (independent LLM check)
# ==========================================================

def verification_node(state: AgentState):
    proposal = state["proposal"]
    records = []
    for target in proposal.target_rows:
        try:
            total, rows = select(target.match, limit=20)
            records.append({"target": target.match, "total_matches": total,
                            "rows": [compact(r) for r in rows]})
        except ValueError as e:
            records.append({"target": target.match, "error": str(e)})

    warnings = state["validation"].warnings
    context = _screening_text(state)
    if warnings:
        context += "\n\nDETERMINISTIC WARNINGS:\n" + "\n".join(f"- {w}" for w in warnings)

    result = verify_proposal(
        paper=state["paper_text"],
        proposal=proposal,
        current_records=json.dumps(records, indent=1),
        screening_context=context,
    )
    return {"verification": result}


def route_after_verification(state: AgentState):
    if state["verification"].approved:
        proposal, validation = state["proposal"], state["validation"]
        # A clean no_action needs no human; anything surprising still does.
        if proposal.action == "no_action" and not validation.warnings:
            return "no_change"
        return "human_review"
    return "failed" if _out_of_attempts(state) else "retry_verification"


def retry_verification_node(state: AgentState):
    v = state["verification"]
    return _feedback(state, v.errors + v.warnings)   # >>> CHANGED: passes state


# ==========================================================
# HUMAN REVIEW
# ==========================================================

def human_review_node(state: AgentState):
    record = state.get("screening") or {}
    decision = interrupt({
        "type": "opkc_change_approval",
        "message": "Review this proposed OPKC change.",
        "screening_record_id": state.get("screening_record_id"),
        "screening_label": (record.get("label") or {}).get("status"),
        "proposal": state["proposal"].model_dump(),
        "verification": state["verification"].model_dump(),
        "warnings": state["validation"].warnings,
    })
    return {"status": "approved" if decision == "approve" else "rejected"}


def route_after_human(state: AgentState):
    return "apply" if state.get("status") == "approved" else "end"


# ==========================================================
# APPLY / TERMINAL NODES
# ==========================================================

def _save_proposal(state, decision) -> str:
    PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)
    name = state.get("screening_record_id") or Path(state.get("paper_path", "paper")).stem
    path = PROPOSALS_DIR / f"{name}.json"
    path.write_text(json.dumps({
        "decision": decision,
        "screening_record_id": state.get("screening_record_id"),
        "proposal": state["proposal"].model_dump(),
        "verification": state["verification"].model_dump(),
        "warnings": state["validation"].warnings,
    }, indent=2, default=str))
    return str(path)


def apply_node(state: AgentState):
    # Always keep the approved proposal on disk; only REVISE is auto-applied
    # (database.apply_proposal refuses recruit / retire / schema_gap).
    path = _save_proposal(state, "approved")
    if state["proposal"].action == "no_action":
        return {"status": "no_change", "proposal_path": path}
    try:
        apply_proposal(state["proposal"])
    except ValueError as e:
        return {"status": "approved_manual", "failure": [str(e)], "proposal_path": path}
    return {"status": "applied", "proposal_path": path}


def no_change_node(state: AgentState):
    return {"status": "no_change", "proposal_path": _save_proposal(state, "no_change")}


def failed_node(state: AgentState):
    errors = []
    if state.get("validation") and not state["validation"].valid:
        errors += state["validation"].errors
    if state.get("verification") and not state["verification"].approved:
        errors += state["verification"].errors
    return {"status": "failed", "failure": errors}


# ==========================================================
# GRAPH
# ==========================================================

builder = StateGraph(AgentState)

for name, fn in [
    ("agent", agent_node), ("tools", tool_node), ("proposal", proposal_node),
    ("validate", validation_node), ("retry", retry_node), ("verify", verification_node),
    ("retry_verification", retry_verification_node), ("human_review", human_review_node),
    ("apply", apply_node), ("no_change", no_change_node), ("failed", failed_node),
]:
    builder.add_node(name, fn)

builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", route_after_agent, {"tools": "tools", "proposal": "proposal"})
builder.add_edge("tools", "agent")
builder.add_edge("proposal", "validate")
builder.add_conditional_edges("validate", route_after_validation,
                              {"retry": "retry", "verify": "verify", "failed": "failed"})
builder.add_edge("retry", "agent")
builder.add_conditional_edges("verify", route_after_verification,
                              {"retry_verification": "retry_verification",
                               "human_review": "human_review",
                               "no_change": "no_change", "failed": "failed"})
builder.add_edge("retry_verification", "agent")
builder.add_conditional_edges("human_review", route_after_human, {"apply": "apply", "end": END})
builder.add_edge("apply", END)
builder.add_edge("no_change", END)
builder.add_edge("failed", END)


# A file-backed checkpointer, so `main.py approve <thread>` works from a
# different process than the one that hit the interrupt (InMemorySaver cannot).
def make_checkpointer(path=None):
    path = path or os.environ.get("KB_CHECKPOINT_DB", "data/checkpoints.sqlite")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(path, check_same_thread=False))


graph = builder.compile(checkpointer=make_checkpointer())
