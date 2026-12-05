"""The action agent writes a step-by-step trajectory file for each run thread.

Runs the real graph with a scripted model (same harness as test_graph_flow) and checks
that the captured trajectory records the ordered node path and the salient per-step
state, and that it extends across an interactive approve resume.
"""
import json
from pathlib import Path

import pytest

for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "pydantic"):
    pytest.importorskip(_mod)

import helpers
import scripted
from flowkit import make_flow


@pytest.fixture
def flow(monkeypatch, tmp_path, opkc_kb, screener_output):
    f = make_flow(monkeypatch, tmp_path, screener_output)
    f.csv = opkc_kb / "data" / "kb" / "opkc.csv"
    return f


def _trajectory(flow, thread_id):
    path = flow.proposals / "trajectories" / f"{thread_id}.trajectory.json"
    assert path.exists(), f"no trajectory written at {path}"
    return json.loads(path.read_text())


def test_recruit_trajectory_records_the_node_path_and_resumes(flow):
    flow.install([scripted.recruit_proposal(
        helpers.record(flow.root, "p1"), fields={"Pathogen": "Influenza"})])

    key, entry = flow.run("p1")
    thread_id = entry["kb_thread_id"]

    captured = _trajectory(flow, thread_id)
    assert captured["thread_id"] == thread_id
    assert captured["step_count"] == len(captured["steps"])
    # The run pauses at human_review for a recruit, so the trajectory reaches proposal
    # -> validate -> verify and stops at the review interrupt.
    assert "proposal" in captured["nodes"]
    assert "validate" in captured["nodes"]
    assert captured["status"] == "awaiting_review"
    # Steps are ordered and numbered sequentially.
    assert [s["step"] for s in captured["steps"]] == list(range(1, len(captured["steps"]) + 1))
    proposal_step = next(s for s in captured["steps"] if s["node"] == "proposal")
    assert proposal_step["summary"].get("action") == "recruit"

    # Approving (a separate process-like call) must extend the SAME trajectory file to apply.
    flow.rm.resume(thread_id, "approve")
    resumed = _trajectory(flow, thread_id)
    assert resumed["step_count"] > captured["step_count"]
    assert resumed["status"] in {"applied", "approved_manual"}
    assert any(node in resumed["nodes"] for node in ("apply",))


def test_no_action_trajectory_reaches_a_terminal_node(flow):
    flow.install([scripted.no_action_proposal()])
    key, entry = flow.run("p4", allow_demo=True)
    captured = _trajectory(flow, entry["kb_thread_id"])
    assert captured["status"] == "no_change"
    assert "no_change" in captured["nodes"]
