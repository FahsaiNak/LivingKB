import json
import os
import sqlite3
from pathlib import Path

from pydantic import ValidationError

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

from agent import corpus, paper_context, settings
from agent.checks import repair_proposal, validate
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
PROPOSAL_TRIES = 3   # structured-output tries per attempt (1 + 2 retries) before a clean fail
PROPOSALS_DIR = Path(os.environ.get("KB_PROPOSALS_DIR", "data/proposals"))

# A short nudge appended after a malformed/None structured response, so a transient parse
# failure (gpt-4o-mini intermittently drops required fields) recovers within the SAME attempt
# instead of burning a whole graph attempt.
RETRY_NUDGE = (
    "\n\nYour previous response was missing required fields or was not valid JSON. "
    "Return the COMPLETE proposal as ONE object with ALL required fields: action, "
    "reasoning_summary, confidence, evidence, changes. Do not omit reasoning_summary "
    "or confidence."
)

# langchain's structured output can raise OutputParserException on a malformed response;
# import defensively so the retry loop can catch it when present.
try:
    from langchain_core.exceptions import OutputParserException as _OutputParserException
    _PARSE_ERRORS = (ValidationError, _OutputParserException)
except Exception:  # pragma: no cover - older/newer langchain without this symbol
    _PARSE_ERRORS = (ValidationError,)

# >>> CHANGED: was a hard-wired ChatOllama(...). Provider, model, key and URL now come from
# settings (KB_PROVIDER / KB_MODEL / agent/keys.py). The Ollama-only knobs (num_ctx, reasoning)
# are applied inside agent/llm.py. Names llm_with_tools / proposal_llm are kept: scripted.install() swaps them.
llm = make_chat_model("main")
llm_with_tools = llm.bind_tools(TOOLS)
proposal_llm = structured(llm, KBChangeProposal)


def _screening_text(state) -> str:
    target = state.get("envelope") or state.get("screening")
    text = screening_context(target) if target else ""
    # Cross-source reference from the screening/retrieval stages (already-in-KB status,
    # canonical study_id, verified repository). Helps both the proposal and the verifier.
    record = state.get("screening") or {}
    doi = ((record.get("paper") or {}).get("doi")
           or (state.get("envelope") or {}).get("doi"))
    if doi:
        try:
            note = corpus.recommendation_note(doi)
            if note:
                text = (text + "\n\n" if text else "") + "CORPUS REFERENCE (screening + retrieval)\n" + note
        except Exception:
            pass
    return text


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

    # Make the paper and its screening record available to the paper-reading tools
    # for this run (search_paper / get_field_evidence / get_verified_data_source).
    paper_context.set_paper(state.get("paper_text", ""), state.get("screening"))

    if not messages:
        context = _screening_text(state)
        prompt = (
            f"SOURCE PAPER\n============\n\n{state['paper_text']}\n\n"
            + (f"{SCREENING_NOTE}\n{context}\n\n" if context else "")
            + "Determine the appropriate OPKC knowledge-base action.\n\n"
              "You must inspect the schema and search the existing database "
              "before proposing a change. Use get_field_evidence and "
              "get_verified_data_source to pull real values and citable evidence "
              "from this paper; use search_paper to copy an exact sentence.\n\n"
              "First check with your tools (find_opkc_duplicates, search_opkc, "
              "get_opkc_record, lookup_corpus) whether the KB already has rows for "
              "this paper's DOI/StudyID. If it is already represented and no field "
              "genuinely differs from the stored value, prefer no_action.\n\n"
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

Be conservative. Do not invent values. A new_value is a short cell value for
one column, never a sentence; put explanations and quotes in Evidence items.

Build the 'evidence' list first: each item has an evidence_id YOU choose (e1,
e2, ...) and either an exact "quote" from the paper or an upstream
"tool_call_id" (e.g. "locator-0-2"). Each change's "evidence_ids" must name
those evidence_id values. Never put a tool_call_id directly in a change's
evidence_ids.
"""
    attempt = state.get("attempt", 0) + 1

    # Bounded retry-with-nudge: gpt-4o-mini intermittently emits a KBChangeProposal missing a
    # required field (or with_structured_output hands back None). A single-shot call turned that
    # transient failure into a failed run; instead try up to PROPOSAL_TRIES times within this
    # node, nudging after each failure, and only fall through to the clean-failure path below if
    # every try fails. A well-formed first response is processed exactly as before.
    proposal = None
    last_error = None
    for i in range(PROPOSAL_TRIES):
        attempt_prompt = prompt if i == 0 else prompt + RETRY_NUDGE
        try:
            candidate = proposal_llm.invoke(attempt_prompt)
        except _PARSE_ERRORS as e:
            last_error = e
            continue
        if candidate is None:
            # with_structured_output can return None on a malformed response; treat as a failure.
            last_error = None
            continue
        proposal = candidate
        break

    if proposal is None:
        # Every try failed to parse. Reproduce the existing clean-failure behavior: a no_action
        # placeholder plus proposal_parse_errors (validation_node short-circuits on these), so the
        # graph retries or stops cleanly instead of crashing. Never call repair/normalize on None.
        if isinstance(last_error, ValidationError):
            issues = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                               for err in last_error.errors()[:10])
        elif last_error is not None:
            issues = str(last_error)
        else:
            issues = "the structured response was empty or malformed"
        placeholder = KBChangeProposal(action="no_action", confidence=0.0,
                                       reasoning_summary="model output did not parse")
        return {"proposal": placeholder, "attempt": attempt,
                "proposal_parse_errors": [
                    f"Your response did not match the required format. Fix these fields "
                    f"and return the whole proposal again: {issues}"]}

    # Deterministic clean-up: link tool-call ids put in evidence_ids, and drop evidence
    # (and changes) that cannot be verified against the paper or a real tool call. This
    # keeps a sound proposal alive instead of failing it over a few over-reached fields.
    record = state.get("screening")
    proposal, repair_warnings = repair_proposal(proposal, state["paper_text"], record)

    # Speak the CSV's vocabulary from here on ("Time" -> TimeDays), whatever the model wrote.
    proposal, _ = normalize_proposal(proposal, kb_columns())

    # Link to the screening record deterministically; never trust the LLM for ids.
    if record:
        proposal = proposal.model_copy(update=proposal_links(record))

    # One proposal = one attempt (previously every tool round counted).
    return {"proposal": proposal, "attempt": attempt,
            "repair_warnings": repair_warnings}


# ==========================================================
# DETERMINISTIC VALIDATION
# ==========================================================

def validation_node(state: AgentState):
    # The model's structured output did not parse this turn: report that as a failed
    # validation (so the graph retries or stops cleanly) and clear the flag.
    parse_errors = state.get("proposal_parse_errors")
    if parse_errors:
        return {"validation": ValidationResult(valid=False, errors=parse_errors),
                "proposal_parse_errors": None}
    # Defensive: a None proposal with no recorded parse errors must still fail cleanly rather
    # than crash validate()/normalize_proposal on None.
    if state.get("proposal") is None:
        return {"validation": ValidationResult(
            valid=False, errors=["No proposal was produced (model output did not parse)."])}
    errors, warnings = validate(state["proposal"], state["paper_text"], state.get("screening"))
    warnings = (state.get("repair_warnings") or []) + warnings
    return {"validation": ValidationResult(valid=not errors, errors=errors, warnings=warnings)}


# max_attempts is set by the caller (run_maintenance.run_screened / run, run_demo_empty,
# run_empty_kb) and defaults to 3 here only as a fallback. Task 14.4 considered raising it to 4
# to give the repair-then-reverify loop one more chance, but it is LEFT AT 3 deliberately: the
# real convergence fix is deterministic (repair_proposal re-derives the known values every attempt
# and retry_verification_node now restates them in the feedback), so a verification retry is
# productive rather than a fresh LLM guess -- an extra attempt is not the bottleneck. Keeping 3 also
# preserves the existing graph-flow contract (test_agent_gives_up_after_three_bad_proposals expects
# exactly 3 proposals) and avoids longer live loops. Raising it would require changing every caller.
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
MAX_FEEDBACK_ITEMS = 8


def _feedback(state, items):
    # De-duplicate and cap so a flood of similar errors does not drown the signal;
    # a focused list is what lets the next attempt actually converge.
    seen, unique = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            unique.append(i)
    shown = unique[:MAX_FEEDBACK_ITEMS]
    more = f"\n- ...and {len(unique) - len(shown)} more similar issue(s)." if len(unique) > len(shown) else ""
    return {
        "agent_feedback": unique,
        "messages": _close_dangling_tool_calls(state) + [HumanMessage(
            content="Your previous proposal was rejected. Fix these issues before returning a new "
                    "proposal (use get_opkc_record to read a row's current values, and target a "
                    "SINGLE row per change):\n" + "\n".join(f"- {i}" for i in shown) + more)],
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


# Per-STUDY constant columns whose values the deterministic repair pass
# (checks.repair_proposal -> normalize_categorical / derive_from_data_source) fixes up each
# attempt: normalized categoricals (IndivSpecies "Homo sapiens" -> "Human") and data-source
# -derived Biomarker/AssayType/Units for a Ct source. These are the values the model keeps
# re-guessing wrong; on a verification retry we restate the ones the repaired proposal now
# carries so the next attempt keeps them and only addresses the verifier's concern.
_DERIVED_CONSTANT_FIELDS = ("Biomarker", "AssayType", "Units", "IndivSpecies", "Pathogen")


def _derived_values_note(proposal):
    """A single converging-feedback line restating the DETERMINISTIC values already on the
    CURRENT repaired proposal, or None when there is nothing to restate.

    Pulls only values that are actually present on `proposal` (post-repair state): the
    per-study constant changes the pipeline normalized/derived, plus DOI/StudyID deterministically
    stamped by proposal_links / defaulted by build_plan. Nothing is fabricated -- a field the
    proposal does not carry is simply not mentioned. This stops the model re-proposing a wrong or
    omitted value for something the code already settled."""
    if proposal is None or getattr(proposal, "action", None) != "recruit":
        return None
    parts = []
    # DOI / StudyID are stamped deterministically (proposal_links) and defaulted by build_plan,
    # so the model must not drop or change them.
    if getattr(proposal, "source_doi", None):
        parts.append(f"DOI={proposal.source_doi!r}")
    if getattr(proposal, "study_id", None):
        parts.append(f"StudyID={proposal.study_id!r}")
    # Per-study constants the repair pass normalized / derived from the verified data source.
    seen = set()
    for field in _DERIVED_CONSTANT_FIELDS:
        for c in (proposal.changes or []):
            if c.field == field and c.new_value not in (None, "") and field not in seen:
                parts.append(f"{field}={str(c.new_value)!r}")
                seen.add(field)
                break
    if not parts:
        return None
    return ("The pipeline has already set these values from the paper and the verified data "
            "source: " + ", ".join(parts) + ". KEEP these exactly -- do not change, re-guess, or "
            "omit them; address ONLY the verifier's specific concern below.")


def retry_verification_node(state: AgentState):
    v = state["verification"]
    # Converging feedback: lead with the deterministic values the repaired proposal already
    # carries (so the model stops re-proposing wrong/omitted per-study constants and DOI/StudyID),
    # then the verifier's concrete errors/warnings. _feedback still dedupes and caps the list.
    # The deterministic values themselves persist independently: the retry loops back through
    # proposal_node, whose repair_proposal re-applies normalize_categorical / derive_from_data_source
    # every attempt, so the restated values are reproduced rather than relied on from this text.
    note = _derived_values_note(state.get("proposal"))
    items = ([note] if note else []) + v.errors + v.warnings
    return _feedback(state, items)   # >>> CHANGED: passes state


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
