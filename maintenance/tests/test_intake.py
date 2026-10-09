import json

import pytest

from agent import intake


def test_queue_filters(screening_dir):
    ready, skipped = intake.list_ready(screening_dir)
    reasons = dict(skipped)
    assert "10.0000/p1" in ready and "10.0000/p2" in ready
    assert "NA" in reasons["10.0000/p3"]
    assert reasons["10.0000/p4"] == "review_status=demo_auto_curator"
    assert reasons["10.0000/p5"] == "review_status=pending_review"
    assert reasons["10.0000/p6"] == "processing_status=kb_updated"


def test_allow_demo(screening_dir):
    assert "10.0000/p4" in intake.list_ready(screening_dir, allow_demo=True)[0]


def test_load_ok_and_both_meta_keys(screening_dir):
    item = intake.load_intake(screening_dir, "10.0000/p1")
    assert "RT-PCR" in item.paper_text
    assert intake.load_intake(screening_dir, "10.0000/p2").record["paper_id"] == "p2"  # paper_md


def test_hash_mismatch_refused(screening_dir):
    with pytest.raises(ValueError, match="hash mismatch"):
        intake.load_intake(screening_dir, "10.0000/p7")


def test_not_ready_refused(screening_dir):
    with pytest.raises(ValueError, match="pending_review"):
        intake.load_intake(screening_dir, "10.0000/p5")


def test_mark_status_and_stale_guard(screening_dir):
    intake.mark_status(screening_dir, "10.0000/p1", "scr-p1-1", "kb_updated", thread_id="t1")
    entry = json.loads((screening_dir / "outputs/paper_status_index.json").read_text())["10.0000/p1"]
    assert entry["processing_status"] == "kb_updated" and entry["kb_thread_id"] == "t1"
    assert entry["screening_label"] == "DE"            # peer's fields untouched
    with pytest.raises(RuntimeError, match="changed since intake"):
        intake.mark_status(screening_dir, "10.0000/p1", "OTHER-RECORD", "kb_updated")


def test_context_lists_tool_ids(screening_dir):
    ctx = intake.screening_context(intake.load_intake(screening_dir, "10.0000/p1").record)
    assert "[locator-0-1]" in ctx and "label: DE" in ctx
