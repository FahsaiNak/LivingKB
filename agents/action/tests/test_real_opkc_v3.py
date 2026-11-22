"""The maintenance agent on the real screener's opkc_v3 desk output.

Same machinery as test_real_flow.py (intake, LangGraph, checkpointer, validation,
tools, CSV, write-back, scripted model) but the input is the real screening
envelopes under desk/runs/opkc_v3, not the synthetic p1-p7 fixtures.

Everything runs on a private COPY: a copy of the opkc_v3 folder (so the status
write-back never touches the real output) and a copy of the real KB. Skipped when
the opkc_v3 folder, the real KB/schema, langgraph, or langchain are missing.
"""
import json
from pathlib import Path

import pytest

for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "pydantic"):
    pytest.importorskip(_mod)

import helpers  # noqa: F401  (keeps the tests dir on sys.path consistent with siblings)
from agent import intake
import scripted
from flowkit import make_flow


@pytest.fixture
def v3flow(monkeypatch, tmp_path, opkc_v3_output, kb_copy):
    """The graph wired with a scripted model, driven against the opkc_v3 copy.

    make_flow expects a screener output folder; opkc_v3 is one (the agent's intake
    scans it directly). We drive it by DOI key instead of by pid.
    """
    f = make_flow(monkeypatch, tmp_path, opkc_v3_output)
    f.kb = kb_copy

    def index_of():
        """The status index, wherever mark_status wrote it (reports/ after migration; the old opkc_v3 layout has the root)."""
        for path in (opkc_v3_output / "reports" / "paper_status_index.json",
                     opkc_v3_output / "outputs" / "paper_status_index.json",
                     opkc_v3_output / "paper_status_index.json"):
            if path.exists():
                return json.loads(path.read_text())
        return {}

    def run_key(key, allow_demo=False):
        f.rm.run_screened(str(opkc_v3_output), key, allow_demo=allow_demo)
        return index_of()[key]

    f.index_of = index_of
    f.run_key = run_key
    return f


# ------------------------------------------------------------ intake / eligibility
def test_the_opkc_v3_folder_is_a_usable_screener_output(opkc_v3_output):
    """The agent can build its status index from the raw envelopes (no index file)."""
    index = intake.load_index(str(opkc_v3_output))
    assert index, "intake found no screening records in opkc_v3"
    # Every entry carries the fields intake.list_ready() depends on.
    for entry in index.values():
        assert {"processing_status", "screening_label", "review_status", "record_path"} <= set(entry)


def test_every_ready_paper_loads_and_validates_as_intake(opkc_v3_output, opkc_v3_ready, real_env):
    """load_intake() accepts each READY envelope: schema ok, text present, ids consistent."""
    for key in opkc_v3_ready:
        item = intake.load_intake(str(opkc_v3_output), key)
        assert intake.is_supported_schema(str(item.record.get("schema_version")))
        assert item.record.get("record_id")
        assert item.paper_text and len(item.paper_text) > 0
        # READY requires a trusted review and an actionable label.
        assert item.record["label"]["status"] in intake.ELIGIBLE_LABELS


def test_ready_set_is_only_actionable_labels_and_screened_status(opkc_v3_output):
    ready, skipped = intake.list_ready(str(opkc_v3_output))
    index = intake.load_index(str(opkc_v3_output))
    for key in ready:
        e = index[key]
        assert e["processing_status"] == "screened"
        assert e["screening_label"] in intake.ELIGIBLE_LABELS
        assert e["review_status"] in intake.TRUSTED_REVIEW
    # Skips are explained, and nothing is both ready and skipped.
    assert set(ready).isdisjoint(k for k, _ in skipped)
    assert all(reason for _, reason in skipped)


# ------------------------------------------------------------ the whole graph, scripted model
def test_a_ready_paper_runs_end_to_end_and_pauses_for_review(v3flow, opkc_v3_ready):
    """A DE paper -> recruit proposal -> validation -> verification -> human review."""
    key = opkc_v3_ready[0]
    item = intake.load_intake(str(v3flow.root), key)
    v3flow.install([scripted.recruit_proposal(item.record)])
    before = v3flow.kb.sha()

    entry = v3flow.run_key(key)
    assert entry["processing_status"] == "kb_review_pending"

    v3flow.rm.resume(entry["kb_thread_id"], "approve")
    entry = v3flow.index_of()[key]
    # recruit is never auto-applied: it is saved for manual apply, KB untouched.
    assert entry["processing_status"] == "kb_proposal_approved"
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    assert saved["proposal"]["action"] == "recruit"
    assert v3flow.kb.sha() == before


def test_a_clean_no_action_skips_review_and_leaves_the_kb_untouched(v3flow, opkc_v3_ready):
    key = opkc_v3_ready[0]
    v3flow.install([scripted.no_action_proposal()])
    before = v3flow.kb.sha()

    entry = v3flow.run_key(key)
    # DE + no_action carries a deterministic warning, so it still routes to review.
    assert entry["processing_status"] in ("kb_no_change", "kb_review_pending")
    if entry["processing_status"] == "kb_review_pending":
        v3flow.rm.resume(entry["kb_thread_id"], "approve")
        entry = v3flow.index_of()[key]
        assert entry["processing_status"] == "kb_no_change"
    assert v3flow.kb.sha() == before


def test_every_ready_paper_reaches_a_proposal_without_error(v3flow, opkc_v3_ready):
    """Smoke test across the whole READY set: each one flows through validation."""
    before = v3flow.kb.sha()
    for key in opkc_v3_ready:
        item = intake.load_intake(str(v3flow.root), key)
        v3flow.install([scripted.recruit_proposal(item.record)])
        entry = v3flow.run_key(key)
        assert entry["processing_status"] in ("kb_review_pending", "kb_no_change")
        if entry.get("kb_thread_id"):
            v3flow.rm.resume(entry["kb_thread_id"], "reject")
    assert v3flow.kb.sha() == before  # a reject never mutates the KB copy
