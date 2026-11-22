"""Scripted stand-ins for the three model calls, so the whole agent runs without Ollama.

Used by the automated tests and by `run_demo.py --mode mock`. Everything else
(intake, tools, validation, the graph, the checkpointer, the CSV edit) is real.
"""
from langchain_core.messages import AIMessage

from agent.models import Evidence, FieldChange, KBChangeProposal, RowTarget, VerificationResult


class FakeAgent:
    """The tool-calling model. Optionally asks for one tool call first."""

    def __init__(self, first_tool_call=None):
        self.first, self.seen = first_tool_call, []

    def invoke(self, messages):
        self.seen.append(list(messages))
        if self.first and len(self.seen) == 1:
            return AIMessage(content="", tool_calls=[self.first])
        return AIMessage(content="I inspected the KB.")


class FakeProposer:
    """The structured-output model; the last proposal repeats."""

    def __init__(self, proposals):
        self.queue, self.prompts = list(proposals), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]


def approving_verifier(**kwargs):
    return VerificationResult(approved=True, summary="scripted approval")


def make_fakes(proposals, tool_call=None):
    return FakeAgent(tool_call), FakeProposer(proposals)


def install(module, proposals, tool_call=None):
    """Swap the three model calls in maintain_graph for scripted ones (demo use)."""
    agent, proposer = make_fakes(proposals, tool_call)
    module.llm_with_tools, module.proposal_llm = agent, proposer
    module.table_llm = proposer
    module.verify_proposal = approving_verifier
    return agent, proposer


def first_quote(record):
    return next(e["quote"] for f in record["facts"].values() for e in f["evidence"] if e.get("quote"))


def first_tool_id(record):
    return next((e["tool_call_id"] for f in record["facts"].values() for e in f["evidence"]
                 if e.get("tool_call_id")), None)


def _evidence(record, quote=None):
    items = [Evidence(evidence_id="e1", claim="sentence from the paper", quote=quote or first_quote(record))]
    tool = first_tool_id(record)
    if tool:
        items.append(Evidence(evidence_id="e2", claim="upstream tool result", tool_call_id=tool))
    return items, [e.evidence_id for e in items]


def recruit_proposal(record, fields=None, quote=None):
    fields = fields or {"Pathogen": "Influenza", "Pathogen Subtype": "H3N2"}
    evidence, ids = _evidence(record, quote)
    return KBChangeProposal(
        action="recruit", reasoning_summary="The screened paper reports new individual-level data.",
        confidence=0.8, evidence=evidence,
        changes=[FieldChange(field=f, new_value=v, evidence_ids=ids) for f, v in fields.items()])


def revise_proposal(record, match, field, old, new, quote=None):
    evidence, ids = _evidence(record, quote)
    return KBChangeProposal(
        action="revise", reasoning_summary=f"Correct {field} for the matched row.", confidence=0.7,
        target_rows=[RowTarget(match=match)], evidence=evidence,
        changes=[FieldChange(field=field, old_value=old, new_value=new, evidence_ids=ids)])


def no_action_proposal(reason="The KB already represents this study."):
    return KBChangeProposal(action="no_action", reasoning_summary=reason, confidence=0.9)
