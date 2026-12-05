"""LangGraph orchestration of the screening agents.

The graph mirrors the spec's figure: nodes are agents, conditional edges are
the routing rules in core.steps, the three evidence agents fan out in
parallel, and the Human curator is an interrupt() that pauses the run until
someone answers (the checkpointer keeps the state meanwhile).
"""
import operator
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from core import steps
from core.inspection import inspect_data, reconcile_fields
from core.source_review import review_sources
from core.provenance import resolve_provenance


def _merge(a, b):
    return {**(a or {}), **(b or {})}


def _phase(a, b):
    # Parallel defenders all write phase 2; the sequential Planner may start a new cycle at 0.
    return b


class ScreenState(TypedDict, total=False):
    paper_id: str
    route: str
    router_labels: list
    router_mode: Any
    router_confidence: Any
    tier: str
    plan: dict
    owners_to_run: list
    owners_ran: int
    replans: int
    reflections: Annotated[list, operator.add]
    facts: Annotated[dict, _merge]
    necessary: dict
    data_access: dict
    inspection: dict
    reconciliation: dict
    necessary_evidence: dict
    missing_fields: list
    identifier_assignments: dict
    check_results: dict
    source_reviews: dict
    data_provenance: dict
    data_coverage: dict
    recovery: dict
    tool_log: Annotated[list, operator.add]
    trajectories: Annotated[list, operator.add]
    unsupported: list
    label: str
    proposed_label: Any
    review_reasons: list
    rule: str
    deciding: list
    debate_round: Annotated[int, _phase]
    debate: Annotated[list, operator.add]
    challenges: dict
    critic_agreed: Any
    defended: Annotated[list, operator.add]
    flips_without_evidence: Annotated[list, operator.add]
    unresolved: list
    escalate_reasons: list
    question: Any
    confidence: Any
    curator_answer: Any
    record: Any
    trace: Annotated[list, operator.add]
    steps_done: Annotated[list, operator.add]


def build_graph(ctx, checkpointer=None):
    g = StateGraph(ScreenState)

    g.add_node("router", lambda s: steps.router(s, ctx))
    g.add_node("planner", lambda s: steps.planner(s, ctx))
    for owner in ("reader", "locator", "librarian"):
        g.add_node(owner, lambda s, o=owner: steps.owner_step(s, ctx, o))
    g.add_node("inspect_data", lambda s: inspect_data(s, ctx))
    g.add_node("resolve_provenance", lambda s: resolve_provenance(s, ctx))
    g.add_node("reconcile_fields", lambda s: reconcile_fields(s, ctx))
    g.add_node("review_sources", lambda s: review_sources(s, ctx))
    g.add_node("refresh_provenance", lambda s: resolve_provenance(s, ctx))
    g.add_node("verifier", lambda s: steps.verifier(s, ctx))
    g.add_node("critic", lambda s: steps.critic(s, ctx))
    g.add_node("gate", lambda s: steps.gate(s, ctx))

    def curator(s):
        # Pauses the graph. Resume with graph.invoke(Command(resume=answer), config).
        answer = interrupt({"question": s["question"], "proposed_label": s.get("proposed_label"),
                            "legacy_label": s["label"],
                            "reasons": s["escalate_reasons"]})
        parsed = steps.parse_curator_answer(answer, s["label"])
        return {"curator_answer": parsed, "steps_done": ["curator"],
                "trace": [f"curator: {parsed['decision']} -> {parsed['label']}"]}

    g.add_node("curator", curator)
    g.add_node("finalize", lambda s: steps.finalize(s, ctx))

    g.add_edge(START, "router")
    g.add_edge("router", "planner")
    g.add_conditional_edges("planner", steps.after_planner, ["reader", "locator", "librarian"])
    for owner in ("reader", "locator", "librarian"):
        # Extract -> required inspection/reconciliation; defense -> Critic.
        g.add_conditional_edges(owner, lambda s: "critic" if s.get("debate_round") == 2 else "inspect_data",
                                ["inspect_data", "critic"])
    g.add_edge("inspect_data", "resolve_provenance")
    g.add_edge("resolve_provenance", "reconcile_fields")
    g.add_edge("reconcile_fields", "review_sources")
    g.add_edge("review_sources", "refresh_provenance")
    g.add_edge("refresh_provenance", "verifier")
    g.add_conditional_edges("verifier", lambda s: steps.after_verifier(s, ctx.cfg),
                            ["planner", "critic", "gate", "inspect_data"])
    g.add_conditional_edges("critic", steps.after_critic,
                            ["reader", "locator", "librarian", "resolve_provenance"])
    g.add_conditional_edges("gate", steps.after_gate, ["curator", "finalize"])
    g.add_edge("curator", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())


def screen_paper(paper_id, ctx, curator_fn=None):
    """Run one paper. curator_fn(payload) -> answer is called at each interrupt."""
    graph = build_graph(ctx)
    config = {"configurable": {"thread_id": f"screen-{paper_id}"}, "recursion_limit": 60}
    result = graph.invoke(steps.init_state(paper_id), config)
    while result.get("__interrupt__"):
        payload = result["__interrupt__"][0].value
        answer = curator_fn(payload) if curator_fn is not None else None
        if answer is None:
            # No human decision available (no curator, or memory had nothing to reuse):
            # keep the derived prediction and pending question without fabricating one.
            return steps.finalize(result, ctx)['record']
        result = graph.invoke(Command(resume=answer), config)
    return result["record"]
