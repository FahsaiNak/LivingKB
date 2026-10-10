"""The whole agent on the screener's output, with a scripted LLM (no Ollama).

Real: intake, the LangGraph wiring, the SQLite checkpointer/interrupt/resume,
deterministic validation, tools, the CSV, the status write-back.
Scripted: the tool-calling model, the proposal model, and the LLM verifier.

Runs on both screener variants (snapshot, live) like the hand-off tests, and
skips itself if langgraph / langchain / pydantic are not installed.
"""
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "langchain_ollama", "pydantic"):
    pytest.importorskip(_mod)

import pandas as pd
from langchain_core.messages import AIMessage, ToolMessage

import helpers
from agent.models import Evidence, FieldChange, KBChangeProposal, RowTarget, VerificationResult


# ------------------------------------------------------------ scripted models
class FakeAgent:
    """Stands in for the tool-calling model. Optionally asks for one tool first."""

    def __init__(self, first_tool_call=None):
        self.first, self.seen = first_tool_call, []

    def invoke(self, messages):
        self.seen.append(list(messages))
        if self.first and len(self.seen) == 1:
            return AIMessage(content="", tool_calls=[self.first])
        return AIMessage(content="I inspected the KB.")


class FakeProposer:
    """Stands in for the structured-output model; the last proposal repeats."""

    def __init__(self, proposals):
        self.queue, self.prompts = list(proposals), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]


@pytest.fixture
def flow(monkeypatch, tmp_path, opkc_kb, screener_output):
    # paths are read at import time, so set them first and reload
    monkeypatch.setenv("KB_CHECKPOINT_DB", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("KB_PROPOSALS_DIR", str(tmp_path / "proposals"))
    import maintain_graph, run_maintenance
    importlib.reload(maintain_graph)
    importlib.reload(run_maintenance)
    monkeypatch.setattr(maintain_graph, "verify_proposal",
                        lambda **kw: VerificationResult(approved=True, summary="scripted approval"))

    def install(proposals, tool_call=None):
        agent, proposer = FakeAgent(tool_call), FakeProposer(proposals)
        monkeypatch.setattr(maintain_graph, "llm_with_tools", agent)
        monkeypatch.setattr(maintain_graph, "proposal_llm", proposer)
        return agent, proposer

    def run(pid, allow_demo=False):
        key = helpers.doi(screener_output, pid)
        run_maintenance.run_screened(screener_output, key, allow_demo=allow_demo)
        return key, helpers.index(screener_output)[key]

    return SimpleNamespace(root=screener_output, rm=run_maintenance, install=install, run=run,
                           csv=opkc_kb / "data" / "kb" / "opkc.csv", proposals=tmp_path / "proposals")


# ------------------------------------------------------------ proposals built from the real records
def recruit_p1(root, quote=None):
    rec = helpers.record(root, "p1")
    return KBChangeProposal(
        action="recruit", reasoning_summary="New open per-animal data.", confidence=0.8,
        evidence=[Evidence(evidence_id="e1", claim="ferrets inoculated", quote=quote or helpers.quotes(rec)[0]),
                  Evidence(evidence_id="e2", claim="repo has the per-animal csv",
                           tool_call_id=helpers.tool_ids(rec, "access")[0])],
        changes=[FieldChange(field="Pathogen", new_value="influenza A(H3N2)", evidence_ids=["e1", "e2"])])


def revise_p4(root):
    rec = helpers.record(root, "p4")
    return KBChangeProposal(
        action="revise", reasoning_summary="Corrected value.", confidence=0.7,
        target_rows=[RowTarget(match={"StudyID": "Doe2025", "Patient Identifier": "FC001", "Time": "1"})],
        evidence=[Evidence(evidence_id="e1", claim="cohort data", quote=helpers.quotes(rec)[0])],
        changes=[FieldChange(field="Load", old_value="7.0", new_value="7.1", evidence_ids=["e1"])])


def no_action():
    return KBChangeProposal(action="no_action", reasoning_summary="KB already matches.", confidence=0.9)


# ------------------------------------------------------------ tests
def test_p1_recruit_pauses_for_review_then_is_saved_for_manual_apply(flow):
    _, proposer = flow.install([recruit_p1(flow.root)])
    kb_before = flow.csv.read_text()

    key, entry = flow.run("p1")
    assert entry["processing_status"] == "kb_review_pending"
    assert "SCREENING RESULT" in proposer.prompts[0] and "[locator-d-1]" in proposer.prompts[0]

    flow.rm.resume(entry["kb_thread_id"], "approve")      # a separate call, like the CLI's `approve`
    entry = helpers.index(flow.root)[key]
    assert entry["processing_status"] == "kb_proposal_approved"
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    rec = helpers.record(flow.root, "p1")
    assert saved["decision"] == "approved"
    assert saved["proposal"]["screening_record_id"] == rec["record_id"]
    assert saved["proposal"]["source_doi"] == rec["paper"]["doi"]
    assert flow.csv.read_text() == kb_before              # recruit is never auto-applied


def test_p1_rejection_leaves_the_kb_alone(flow):
    flow.install([recruit_p1(flow.root)])
    key, entry = flow.run("p1")
    flow.rm.resume(entry["kb_thread_id"], "reject")
    assert helpers.index(flow.root)[key]["processing_status"] == "kb_proposal_rejected"
    assert not flow.proposals.exists()


def test_p4_revise_is_applied_to_the_matched_study_rows(flow):
    _, proposer = flow.install([revise_p4(flow.root)])
    key, entry = flow.run("p4", allow_demo=True)
    assert entry["processing_status"] == "kb_review_pending"

    flow.rm.resume(entry["kb_thread_id"], "approve")
    assert helpers.index(flow.root)[key]["processing_status"] == "kb_updated"
    df = pd.read_csv(flow.csv, dtype=str, keep_default_na=False)
    load = lambda pid, t: df[(df["Patient Identifier"] == pid) & (df["Time"] == t)]["Load"].iloc[0]
    assert load("FC001", "1") == "7.1"
    assert load("FC001", "0") == "6.4" and load("FC002", "0") == "5.1"      # untouched
    saved = json.loads(Path(helpers.index(flow.root)[key]["kb_proposal_path"]).read_text())
    assert saved["proposal"]["study_id"] == "Doe2025"                     # stamped from kb_match


def test_tool_results_reach_the_model_and_a_clean_no_action_skips_review(flow):
    call = {"name": "search_opkc", "args": {"query": "Doe2025"}, "id": "call-1", "type": "tool_call"}
    agent, proposer = flow.install([no_action()], tool_call=call)

    key, entry = flow.run("p4", allow_demo=True)
    # the regression: the model must SEE the tool output on its next turn
    assert any(isinstance(m, ToolMessage) and "FC001" in m.content for m in agent.seen[1])
    assert "FC001" in proposer.prompts[0]
    assert entry["processing_status"] == "kb_no_change"                    # no human needed


def test_validation_failure_is_fed_back_and_retried(flow):
    bad = recruit_p1(flow.root, quote="All twelve ferrets were sampled hourly for a month.")
    _, proposer = flow.install([bad, recruit_p1(flow.root)])
    key, entry = flow.run("p1")
    assert len(proposer.prompts) == 2
    assert "not verifiable" in proposer.prompts[1]
    assert entry["processing_status"] == "kb_review_pending"


def test_agent_gives_up_after_three_bad_proposals(flow):
    bad = recruit_p1(flow.root, quote="All twelve ferrets were sampled hourly for a month.")
    _, proposer = flow.install([bad])
    key, entry = flow.run("p1")
    assert len(proposer.prompts) == 3                                      # attempts count proposals
    assert entry["processing_status"] == "kb_agent_failed"
    assert helpers.index(flow.root)[key]["screening_label"] == "DE"        # peer's fields untouched


def test_papers_the_agent_does_not_act_on_are_never_run(flow):
    flow.install([no_action()])
    for pid in ("p2", "p3", "p5"):
        with pytest.raises(ValueError, match="not actioned"):
            flow.rm.run_screened(flow.root, helpers.doi(flow.root, pid), allow_demo=True)
