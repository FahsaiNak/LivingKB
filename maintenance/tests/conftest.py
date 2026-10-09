"""Shared fixtures: a fake screener output tree and a tiny OPKC CSV."""
import hashlib
import json

import pytest

PAPER = (
    "## Methods\nViral load was measured daily by RT-PCR in 40 participants.\n"
    "## Data availability\nData are available at https://zenodo.org/x.\n"
)
HASH = "sha256:" + hashlib.sha256(PAPER.encode()).hexdigest()


def make_record(pid, label, content_hash=HASH):
    return {
        "schema_version": "1.0", "record_id": f"scr-{pid}-1", "paper_id": pid,
        "paper": {"doi": f"10.0000/{pid}", "is_preprint": False, "version": "v1",
                  "content_hash": content_hash},
        "label": {"status": label, "derived": label, "rule": "R4"},
        "kb_match": None, "study_type": "cohort",
        "facts": {
            "data_exists": {"value": "yes", "evidence": [{"tool_call_id": "locator-0-1"}]},
            "empirical": {"value": "new_data", "evidence": [
                {"quote": "Viral load was measured daily by RT-PCR", "section": "Methods"}]},
        },
        "necessary_fields": {}, "open_questions": [],
        "tool_log": [
            {"id": "locator-0-1", "agent": "locator", "tool": "find_data_links",
             "args": {}, "result": {"links": []}},
            {"id": "locator-0-2", "agent": "locator", "tool": "list_repo_files",
             "args": {"url": "u"}, "result": {"error": "not found"}},
        ],
    }


@pytest.fixture
def screening_dir(tmp_path):
    root = tmp_path / "screening"
    (root / "outputs").mkdir(parents=True)
    (root / "fixtures" / "papers").mkdir(parents=True)
    (root / "fixtures" / "papers" / "p.md").write_text(PAPER)
    (root / "fixtures" / "papers.json").write_text(json.dumps({
        "p1": {"file": "papers/p.md"}, "p2": {"paper_md": "papers/p.md"},
        "p7": {"file": "papers/p.md"}}))

    cases = [  # pid, label, review_status, processing_status, hash
        ("p1", "DE", "auto_accepted", "screened", HASH),
        ("p2", "DAI", "curator_reviewed", "screened", HASH),
        ("p3", "NA", "auto_accepted", "screened", HASH),
        ("p4", "DE", "demo_auto_curator", "screened", HASH),
        ("p5", "DE", "pending_review", "screened", HASH),
        ("p6", "DE", "auto_accepted", "kb_updated", HASH),
        ("p7", "DE", "auto_accepted", "screened", "sha256:bad"),
    ]
    index = {}
    for pid, label, review, proc, h in cases:
        rec = make_record(pid, label, h)
        (root / "outputs" / f"{pid}.json").write_text(json.dumps(rec))
        index[f"10.0000/{pid}"] = {
            "paper_id": pid, "record_id": rec["record_id"], "screening_label": label,
            "review_status": review, "processing_status": proc,
            "record_path": f"{pid}.json", "updated_at": "x"}
    (root / "outputs" / "paper_status_index.json").write_text(json.dumps(index))
    return root


@pytest.fixture
def kb(tmp_path, monkeypatch):
    """Run inside a temp dir holding data/kb/opkc.csv (the KB path is relative)."""
    work = tmp_path / "work"
    (work / "data" / "kb").mkdir(parents=True)
    (work / "data" / "kb" / "opkc.csv").write_text(
        "StudyID,DOI,Patient Identifier,Time,Load\n"
        "A1,10.0000/p1,P1,0,3.2\nA1,10.0000/p1,P2,0,4.0\n")
    monkeypatch.chdir(work)
    return work
