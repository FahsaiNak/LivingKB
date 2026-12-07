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


def _traj_dir(flow):
    return Path(flow.root) / "reports" / "action_trajectories"


def _trajectory(flow, thread_id):
    matches = list(_traj_dir(flow).glob(f"*{thread_id}.trajectory.json"))
    assert matches, f"no trajectory written for thread {thread_id} under {_traj_dir(flow)}"
    assert len(matches) == 1, f"expected one file per run, found {matches}"
    return json.loads(matches[0].read_text())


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


def test_trajectory_lands_under_screening_dir_and_survives_resume_from_another_cwd(flow, monkeypatch, tmp_path):
    """Under sbatch the run and the later login-node approve/reject happen in SEPARATE
    processes, and the screening dir is an absolute path. The resume must write the SAME
    absolute location regardless of the cwd it is invoked from (the login node only does
    `cd agents/action`, which is a different cwd than the compute node had)."""
    flow.install([scripted.recruit_proposal(
        helpers.record(flow.root, "p1"), fields={"Pathogen": "Influenza"})])

    key, entry = flow.run("p1")
    thread_id = entry["kb_thread_id"]

    expected_dir = (Path(flow.root).resolve() / "reports" / "action_trajectories")
    paused = _trajectory(flow, thread_id)
    paused_path = next(expected_dir.glob(f"*{thread_id}.trajectory.json"))
    assert paused_path.is_file(), "trajectory not under the screening run's reports folder"
    assert paused["status"] == "awaiting_review"

    # Resume from an unrelated cwd, like the separate approve process on a login node.
    elsewhere = tmp_path / "unrelated_cwd"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    flow.rm.resume(thread_id, "approve")

    # Same absolute file was extended; nothing was written relative to the new cwd.
    resumed = json.loads(paused_path.read_text())
    assert resumed["step_count"] > paused["step_count"]
    assert resumed["status"] in {"applied", "approved_manual"}
    assert not list((elsewhere).rglob("*.trajectory.json"))


def test_kb_trajectory_dir_override(flow, monkeypatch, tmp_path):
    """An explicit KB_TRAJECTORY_DIR (an HPC output dir) overrides the default location."""
    out = tmp_path / "hpc_outputs" / "trajectories"
    monkeypatch.setenv("KB_TRAJECTORY_DIR", str(out))
    flow.install([scripted.no_action_proposal()])

    key, entry = flow.run("p4", allow_demo=True)
    files = list(out.glob(f"*{entry['kb_thread_id']}.trajectory.json"))
    assert files, f"trajectory not written under KB_TRAJECTORY_DIR ({out})"
    # And NOT under the screening reports dir when the override is set.
    assert not list(_traj_dir(flow).glob("*.trajectory.json"))


def test_each_run_gets_its_own_trajectory_file(flow):
    """Separate runs must not overwrite each other's trajectory: each run gets its own file,
    keyed by its unique thread, so history is preserved per run."""
    flow.install([
        scripted.recruit_proposal(helpers.record(flow.root, "p1"), fields={"Pathogen": "Influenza"}),
        scripted.no_action_proposal(),
    ])

    _, first = flow.run("p1")                       # recruit: pauses for review
    _, second = flow.run("p4", allow_demo=True)     # no_action: a different run/paper

    assert first["kb_thread_id"] != second["kb_thread_id"]
    files = sorted(_traj_dir(flow).glob("*.trajectory.json"))
    assert len(files) == 2, f"expected one file per run, found {files}"
    threads = {json.loads(f.read_text())["thread_id"] for f in files}
    assert threads == {first["kb_thread_id"], second["kb_thread_id"]}
