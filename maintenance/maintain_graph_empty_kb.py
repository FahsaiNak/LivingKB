"""The maintenance graph for the empty-KB test (see agent/empty_kb.py).

Same flow as maintain_graph.py (explore, propose, validate, verify, human review) with these
differences, so the recommendation can only come from the schema and the screening output:
  - tools: get_opkc_schema, get_field_evidence, get_verified_data_source. No KB search, no
    corpus lookup, no search of the paper text.
  - prompts: the empty-KB system prompt, and no corpus note in the screening context.
  - feedback to the model does not point at KB tools it does not have.
Validation, routing, review and the terminal nodes are reused from maintain_graph.py, so the two
graphs cannot drift on those rules. Point OPKC_KB_PATH at an empty KB (agent.empty_kb.prepare_workspace)
and set the environment BEFORE importing this module: paths are read at import time.
"""
import json

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from pydantic import ValidationError

import maintain_graph as base
from agent import paper_context
from agent.checks import repair_proposal
from agent.columns import normalize_proposal
from agent.database import compact, kb_columns, select
from agent.empty_kb import EMPTY_KB_NOTE, EMPTY_KB_SYSTEM_PROMPT
from agent.intake import proposal_links, screening_context
from agent.llm import structured
from agent.models import KBChangeProposal
from agent.state import AgentState
from agent.tools import get_field_evidence, get_opkc_schema, get_verified_data_source
from agent.verifier import verify_proposal

TOOLS = [get_opkc_schema, get_field_evidence, get_verified_data_source]

# Names kept like maintain_graph.py: scripted.install() / tests swap these.
llm = base.llm
llm_with_tools = llm.bind_tools(TOOLS)
proposal_llm = structured(llm, KBChangeProposal)


def _screening_text(state) -> str:
    target = state.get("envelope") or state.get("screening")
    text = screening_context(target) if target else ""
    return (text + "\n" if text else "") + EMPTY_KB_NOTE


# ==========================================================
# AGENT NODE
# ==========================================================

def agent_node(state: AgentState):
    messages = state.get("messages") or []
    paper_context.set_paper(state.get("paper_text", ""), state.get("screening"))
    if not messages:
        prompt = (
            f"TEXT REBUILT FROM THE SCREENING RECORD\n======================================\n\n"
            f"{state['paper_text']}\n\n{_screening_text(state)}\n\n"
            "Recommend the OPKC knowledge-base action for this paper. Call get_opkc_schema, "
            "get_field_evidence and get_verified_data_source before proposing.\n\n"
            "Do not directly modify the database.\n"
        )
        messages = [SystemMessage(content=EMPTY_KB_SYSTEM_PROMPT), HumanMessage(content=prompt)]
        return {"messages": messages + [llm_with_tools.invoke(messages)]}
    return {"messages": [llm_with_tools.invoke(messages)]}


tool_node = ToolNode(TOOLS)


# ==========================================================
# PROPOSAL NODE
# ==========================================================

def proposal_node(state: AgentState):
    messages = state.get("messages") or []
    tool_context = "\n\n".join(
        f"[{getattr(m, 'name', None) or 'tool'}] {str(m.content)[:3000]}"
        for m in messages if isinstance(m, ToolMessage))
    feedback = state.get("agent_feedback") or []
    prompt = f"""
Produce the final OPKC KBChangeProposal for the EMPTY knowledge base.

TEXT REBUILT FROM THE SCREENING RECORD
======================================

{state['paper_text']}

{_screening_text(state)}

==================================================
TOOL RESULTS FROM THIS RUN (schema and screening only)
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
e2, ...) and either an exact "quote" from the text above or an upstream
"tool_call_id" (e.g. "locator-0-2"). Each change's "evidence_ids" must name
those evidence_id values. Never put a tool_call_id directly in a change's
evidence_ids.
"""
    attempt = state.get("attempt", 0) + 1
    try:
        proposal = proposal_llm.invoke(prompt)
    except ValidationError as e:
        issues = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                           for err in e.errors()[:10])
        placeholder = KBChangeProposal(action="no_action", confidence=0.0,
                                       reasoning_summary="model output did not parse")
        return {"proposal": placeholder, "attempt": attempt,
                "proposal_parse_errors": [
                    f"Your response did not match the required format. Fix these fields "
                    f"and return the whole proposal again: {issues}"]}
    record = state.get("screening")
    proposal, repair_warnings = repair_proposal(proposal, state["paper_text"], record)
    proposal, _ = normalize_proposal(proposal, kb_columns())
    if record:
        proposal = proposal.model_copy(update=proposal_links(record))
    return {"proposal": proposal, "attempt": attempt, "repair_warnings": repair_warnings}


# ==========================================================
# FEEDBACK AND VERIFICATION (the base versions mention KB tools and the corpus)
# ==========================================================

def _feedback(state, items):
    unique = list(dict.fromkeys(items))
    shown = unique[:base.MAX_FEEDBACK_ITEMS]
    more = (f"\n- ...and {len(unique) - len(shown)} more similar issue(s)."
            if len(unique) > len(shown) else "")
    return {
        "agent_feedback": unique,
        "messages": base._close_dangling_tool_calls(state) + [HumanMessage(
            content="Your previous proposal was rejected. Fix these issues before returning a new "
                    "proposal. The KB is empty: there are no rows to revise or retire, and your only "
                    "sources are the schema and the screening output:\n"
                    + "\n".join(f"- {i}" for i in shown) + more)],
    }


def retry_node(state: AgentState):
    return _feedback(state, state["validation"].errors)


def retry_verification_node(state: AgentState):
    v = state["verification"]
    return _feedback(state, v.errors + v.warnings)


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
        paper=state["paper_text"], proposal=proposal,
        current_records=json.dumps(records, indent=1) if records else "(the KB is empty: no rows)",
        screening_context=context)
    return {"verification": result}


# ==========================================================
# GRAPH
# ==========================================================

builder = StateGraph(AgentState)
for name, fn in [
    ("agent", agent_node), ("tools", tool_node), ("proposal", proposal_node),
    ("validate", base.validation_node), ("retry", retry_node), ("verify", verification_node),
    ("retry_verification", retry_verification_node), ("human_review", base.human_review_node),
    ("apply", base.apply_node), ("no_change", base.no_change_node), ("failed", base.failed_node),
]:
    builder.add_node(name, fn)

builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", base.route_after_agent, {"tools": "tools", "proposal": "proposal"})
builder.add_edge("tools", "agent")
builder.add_edge("proposal", "validate")
builder.add_conditional_edges("validate", base.route_after_validation,
                              {"retry": "retry", "verify": "verify", "failed": "failed"})
builder.add_edge("retry", "agent")
builder.add_conditional_edges("verify", base.route_after_verification,
                              {"retry_verification": "retry_verification",
                               "human_review": "human_review",
                               "no_change": "no_change", "failed": "failed"})
builder.add_edge("retry_verification", "agent")
builder.add_conditional_edges("human_review", base.route_after_human, {"apply": "apply", "end": END})
builder.add_edge("apply", END)
builder.add_edge("no_change", END)
builder.add_edge("failed", END)

graph = builder.compile(checkpointer=base.make_checkpointer())
