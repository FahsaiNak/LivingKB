"""Capture the action agent's step-by-step trajectory to an output file.

The maintenance agent runs as a LangGraph whose nodes (agent -> tools -> proposal ->
validate -> verify -> human_review -> apply/no_change/failed) each advance the run. The
graph normally executes silently through `graph.invoke`. This module reconstructs the
ordered node trajectory from the graph's checkpoint history after a run (including across
an interactive approve/reject resume, because history accumulates in the checkpointer) and
writes it as a single JSON file per thread.

The file records, for every node that executed, the node name, the keys it wrote, and a
compact human-readable summary of the salient state at that step (action, confidence,
validation/verification outcomes, status, failures). It is diagnostic output; it never
drives control flow.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def _trajectory_dir() -> Path:
    """Where trajectory files are written. Shares KB_TRAJECTORY_DIR when set, else sits
    next to the saved proposals (KB_PROPOSALS_DIR) so related run artifacts stay together."""
    override = os.environ.get("KB_TRAJECTORY_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("KB_PROPOSALS_DIR", "data/proposals")) / "trajectories"


def _summarize(node: str, writes: dict) -> dict:
    """A compact, serializable view of what a node produced, for the trajectory file."""
    summary: dict = {}
    proposal = writes.get("proposal")
    if proposal is not None:
        action = getattr(proposal, "action", None)
        confidence = getattr(proposal, "confidence", None)
        if action is None and isinstance(proposal, dict):
            action, confidence = proposal.get("action"), proposal.get("confidence")
        if action is not None:
            summary["action"] = action
        if confidence is not None:
            summary["confidence"] = confidence
    validation = writes.get("validation")
    if validation is not None:
        summary["validation_valid"] = getattr(validation, "valid", None)
        errors = getattr(validation, "errors", None) or []
        if errors:
            summary["validation_errors"] = list(errors)
    verification = writes.get("verification")
    if verification is not None:
        summary["verification_approved"] = getattr(verification, "approved", None)
        errors = getattr(verification, "errors", None) or []
        if errors:
            summary["verification_errors"] = list(errors)
    if "status" in writes:
        summary["status"] = writes["status"]
    if writes.get("failure"):
        summary["failure"] = list(writes["failure"])
    if writes.get("receipt_path"):
        summary["receipt_path"] = writes["receipt_path"]
    if "attempt" in writes:
        summary["attempt"] = writes["attempt"]
    return summary


_SUMMARY_KEYS = ("proposal", "validation", "verification", "status", "failure",
                 "receipt_path", "attempt")


def _steps_from_history(graph, config) -> list[dict]:
    """Reconstruct the ordered node trajectory from the graph's checkpoint history.

    get_state_history yields one snapshot per super-step, newest first. Each snapshot's
    `next` names the node(s) about to run; the snapshot's `values` is the accumulated
    state at that point (i.e. after the previous node ran). Walking the snapshots oldest
    first, the sequence of `next` entries is exactly the executed node path, and the state
    produced by a node is the `values` of the following snapshot."""
    snapshots = list(reversed(list(graph.get_state_history(config))))
    steps = []
    for index, snapshot in enumerate(snapshots):
        for node in (snapshot.next or ()):
            if node.startswith("__"):  # __start__ / internal
                continue
            # State after this node ran is captured in the next snapshot (if any).
            after = snapshots[index + 1].values if index + 1 < len(snapshots) else snapshot.values
            summary = _summarize(node, {k: after[k] for k in _SUMMARY_KEYS if k in after})
            steps.append({
                "step": len(steps) + 1,
                "node": node,
                "summary": summary,
            })
    return steps


def record(graph, config, result, thread_id, *, screening_key=None, doi=None) -> str | None:
    """Write the action agent's trajectory for one thread to a JSON file; return its path.

    Safe to call after every graph run (including each interactive resume): the file is
    rewritten each time from the full checkpoint history, so it always reflects the run so
    far. Any failure here is swallowed and reported; trajectory capture must never break a
    maintenance run."""
    try:
        steps = _steps_from_history(graph, config)
    except Exception as exc:  # diagnostics must not break the run
        print("trajectory not captured:", exc)
        return None

    pending = bool(result.get("__interrupt__"))
    payload = {
        "thread_id": thread_id,
        "screening_key": screening_key,
        "doi": doi,
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "awaiting_review" if pending else result.get("status"),
        "step_count": len(steps),
        "nodes": [step["node"] for step in steps],
        "steps": steps,
    }

    folder = _trajectory_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{thread_id}.trajectory.json"
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    except OSError as exc:
        print("trajectory not written:", exc)
        return None
    return str(path)
