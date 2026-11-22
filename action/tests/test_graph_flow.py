"""The whole agent on the screener's output, with a scripted LLM (no Ollama), on a SMALL KB.

Real: intake, the LangGraph wiring, the SQLite checkpointer/interrupt/resume,
deterministic validation, tools, the CSV, the status write-back.
Scripted: the tool-calling model, the proposal model, and the LLM verifier.
(test_real_flow.py runs the same machinery on the real KB.)

Runs on both screener variants (snapshot, live), and skips itself if langgraph /
langchain / pydantic are not installed.
"""
import json
from pathlib import Path

import pytest

for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "langchain_ollama", "pydantic"):
    pytest.importorskip(_mod)

import pandas as pd
from langchain_core.messages import ToolMessage

import helpers
from agent import scripted
from flowkit import make_flow

BAD_QUOTE = "All twelve ferrets were sampled hourly for a month."


@pytest.fixture
def flow(monkeypatch, tmp_path, opkc_kb, screener_output):
    f = make_flow(monkeypatch, tmp_path, screener_output)
    f.csv = opkc_kb / "data" / "kb" / "opkc.csv"
    return f


def recruit_p1(root, quote=None):
    return scripted.recruit_proposal(helpers.record(root, "p1"), fields={"Pathogen": "Influenza"}, quote=quote)


def revise_p4(root):
    return scripted.revise_proposal(
        helpers.record(root, "p4"),
        match={"StudyID": "Doe2025", "Patient Identifier": "Doe2025_FC001", "Time": "1"},
        field="Biomarker Quantity", old="7.0", new="7.1")


def test_p1_recruit_pauses_for_review_then_is_saved_for_manual_apply(flow):
    _, proposer = flow.install([recruit_p1(flow.root)])
    kb_before = flow.csv.read_bytes()

    key, entry = flow.run("p1")
    assert entry["processing_status"] == "kb_review_pending"
    assert "SCREENING RESULT" in proposer.prompts[0]
    ids = helpers.tool_ids(helpers.record(flow.root, "p1"), "access")
    assert ids and all(f"[{tid}]" in proposer.prompts[0] for tid in ids)

    flow.rm.resume(entry["kb_thread_id"], "approve")      # a separate call, like the CLI's `approve`
    entry = helpers.index(flow.root)[key]
    assert entry["processing_status"] == "kb_proposal_approved"
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    rec = helpers.record(flow.root, "p1")
    assert saved["decision"] == "approved"
    assert saved["proposal"]["screening_record_id"] == rec["record_id"]
    assert saved["proposal"]["source_doi"] == rec["paper"]["doi"]
    assert flow.csv.read_bytes() == kb_before              # recruit is never auto-applied


def test_p1_rejection_leaves_the_kb_alone(flow):
    flow.install([recruit_p1(flow.root)])
    key, entry = flow.run("p1")
    flow.rm.resume(entry["kb_thread_id"], "reject")
    assert helpers.index(flow.root)[key]["processing_status"] == "kb_proposal_rejected"
    saved = json.loads(Path(helpers.index(flow.root)[key]["kb_proposal_path"]).read_text())
    assert saved["decision"] == "rejected"


def test_p4_quote_only_revise_remains_manual(flow):
    flow.install([revise_p4(flow.root)])
    key, entry = flow.run("p4", allow_demo=True)
    assert entry["processing_status"] == "kb_review_pending"

    flow.rm.resume(entry["kb_thread_id"], "approve")
    assert helpers.index(flow.root)[key]["processing_status"] == "kb_proposal_approved"
    df = pd.read_csv(flow.csv, dtype=str, keep_default_na=False)
    load = lambda gid, t: df[(df["GlobalIndivID"] == gid) & (df["TimeDays"] == t)]["BiomarkerQuantity"].iloc[0]
    assert load("Doe2025_FC001", "1") == "7.0"
    assert load("Doe2025_FC001", "0") == "6.4" and load("Doe2025_FC002", "0") == "5.1"   # untouched
    saved = json.loads(Path(helpers.index(flow.root)[key]["kb_proposal_path"]).read_text())
    assert saved["proposal"]["study_id"] == "Doe2025"                     # stamped from kb_match
    assert saved["proposal"]["changes"][0]["field"] == "BiomarkerQuantity"  # schema name -> CSV column


def test_tool_results_reach_the_model_and_a_clean_no_action_skips_review(flow):
    call = {"name": "search_opkc", "args": {"query": "Doe2025"}, "id": "call-1", "type": "tool_call"}
    agent, proposer = flow.install([scripted.no_action_proposal()], tool_call=call)

    key, entry = flow.run("p4", allow_demo=True)
    # the regression: the model must SEE the tool output on its next turn
    assert any(isinstance(m, ToolMessage) and "Doe2025_FC001" in m.content for m in agent.seen[1])
    assert "Doe2025_FC001" in proposer.prompts[0]
    assert entry["processing_status"] == "kb_no_change"                    # no human needed


def _unsupported_recruit():
    """A recruit whose only change rests on a fabricated quote and no tool call, so
    the repair step drops the change and validation fails (nothing verifiable left)."""
    from agent.models import Evidence, FieldChange, KBChangeProposal
    return KBChangeProposal(
        action="recruit", confidence=0.8, reasoning_summary="new data",
        evidence=[Evidence(evidence_id="e1", quote=BAD_QUOTE)],
        changes=[FieldChange(field="Pathogen", new_value="Influenza", evidence_ids=["e1"])])


def test_validation_failure_is_fed_back_and_retried(flow):
    _, proposer = flow.install([_unsupported_recruit(), recruit_p1(flow.root)])
    key, entry = flow.run("p1")
    assert len(proposer.prompts) == 2
    assert "verifiable" in proposer.prompts[1]                             # evidence/drop feedback
    assert entry["processing_status"] == "kb_review_pending"


def test_unparseable_model_output_is_fed_back_not_crashed(flow, monkeypatch):
    """A structured-output ValidationError (e.g. the model omits a required field)
    must become a retry, not an uncaught traceback that kills the whole run."""
    from pydantic import ValidationError

    class RaisingThenGood:
        def __init__(self):
            self.prompts = []

        def invoke(self, prompt):
            self.prompts.append(prompt)
            if len(self.prompts) == 1:
                raise ValidationError.from_exception_data(
                    "KBChangeProposal", [{"type": "missing", "loc": ("evidence", 0, "claim"), "input": {}}])
            return recruit_p1(flow.root)

    flow.install([scripted.no_action_proposal()])     # scripts the agent + verifier
    proposer = RaisingThenGood()
    monkeypatch.setattr(flow.mg, "proposal_llm", proposer)   # override just the proposer

    key, entry = flow.run("p1")
    assert len(proposer.prompts) == 2                                     # retried after the parse error
    assert "did not match the required format" in proposer.prompts[1]     # actionable feedback
    assert entry["processing_status"] == "kb_review_pending"             # recovered to a real proposal


def test_agent_stops_after_a_repeated_invalid_proposal(flow):
    _, proposer = flow.install([_unsupported_recruit()])
    key, entry = flow.run("p1")
    assert len(proposer.prompts) == 2                                      # no third identical failure
    assert entry["processing_status"] == "kb_agent_failed"
    assert helpers.index(flow.root)[key]["screening_label"] == "DE"        # peer's fields untouched


def test_papers_the_agent_does_not_act_on_are_never_run(flow):
    flow.install([scripted.no_action_proposal()])
    for pid in ("p2", "p3", "p5"):
        with pytest.raises(ValueError, match="not ready"):
            flow.rm.run_screened(flow.root, helpers.doi(flow.root, pid), allow_demo=True)


def test_recruit_saves_local_and_derived_global_ids(flow):
    flow.install([scripted.recruit_proposal(
        helpers.record(flow.root, 'p1'), fields={'StudyID': 'ExampleStudy', 'IndivID': '001'})])
    before = flow.csv.read_bytes()
    key, entry = flow.run('p1')
    assert entry['processing_status'] == 'kb_review_pending'
    flow.rm.resume(entry['kb_thread_id'], 'approve')
    saved = json.loads(Path(helpers.index(flow.root)[key]['kb_proposal_path']).read_text())
    changes = {c['field']: c for c in saved['proposal']['changes']}
    assert changes['IndivID']['new_value'] == '001'
    assert changes['GlobalIndivID']['new_value'] == 'ExampleStudy_001'
    assert set(changes['GlobalIndivID']['evidence_ids']) == set(changes['IndivID']['evidence_ids'])
    assert flow.csv.read_bytes() == before  # Recruitment still awaits manual insertion.


def test_paper_tool_results_reach_the_model_through_the_full_graph(flow):
    query = helpers.quotes(helpers.record(flow.root, 'p1'))[0].split()[0]
    call = {'name': 'search_paper', 'args': {'query': query}, 'id': 'source-1', 'type': 'tool_call'}
    agent, _ = flow.install([scripted.no_action_proposal()], tool_call=call)
    flow.run('p1')
    result = next(m for m in agent.seen[1] if isinstance(m, ToolMessage))
    assert 'error' not in json.loads(result.content)
    assert json.loads(result.content)['total'] > 0
