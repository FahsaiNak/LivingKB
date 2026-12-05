import json
from pathlib import Path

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


def test_prior_failure_is_surfaced_for_an_informed_retry(screening_dir):
    """A `prior_failure` recorded on the overlay (by the second-pass reset) reaches the Intake, so
    run_maintenance can feed the pass-1 failure reasons into the retry prompt."""
    overlay = screening_dir / "outputs" / "paper_status_index.json"
    index = json.loads(overlay.read_text())
    index["10.0000/p1"]["prior_failure"] = ["Duplicate or conflicting measurement identity; 36 keys"]
    overlay.write_text(json.dumps(index))
    item = intake.load_intake(screening_dir, "10.0000/p1")
    assert item.prior_failure == ["Duplicate or conflicting measurement identity; 36 keys"]


def test_prior_failure_absent_leaves_it_none(screening_dir):
    assert intake.load_intake(screening_dir, "10.0000/p2").prior_failure is None


# ------------------------------------------------------------ Screened paper output envelope tests
FIXTURES_OUTPUTS = Path(__file__).parent / "fixtures" / "screening_outputs"


def test_nested_run_records_are_found_and_status_stays_at_run_level(tmp_path):
    (tmp_path/'reports').mkdir()
    source=FIXTURES_OUTPUTS/'10_1038_s41564_022_01105_z.json'
    paper=tmp_path/'submission';paper.mkdir()
    record_path=paper/'screening.json';record_path.write_bytes(source.read_bytes())
    item=intake.load_intake(tmp_path,'10.1038/s41564-022-01105-z')
    assert item.record_path==record_path
    assert intake.load_intake(tmp_path,'submission').record_path==record_path
    assert intake.load_intake(record_path).record['record_id']==item.record['record_id']
    relative=f'{paper.name}/screening.json'
    assert intake.load_intake(tmp_path,relative).record_path==record_path
    intake.mark_status(tmp_path,item.key,item.record['record_id'],'kb_updated')
    index=json.loads((tmp_path/'reports/paper_status_index.json').read_text())
    assert index[item.key]['record_path']==relative
    assert not intake.list_ready(record_path)[0]


def test_load_screened_paper_envelope_direct_file():
    path = FIXTURES_OUTPUTS / "10_1038_s41564_022_01105_z.json"
    item = intake.load_intake(path)
    assert item.doi == "10.1038/s41564-022-01105-z"
    assert item.record["schema_version"] == "1.4"
    assert item.record["record_id"] == "scr-10_1038_s41564_022_01105_z-d7aca998"
    assert item.record["label"]["status"] == "DE"
    assert item.envelope is not None
    assert item.envelope["status"] == "screened"
    assert item.data_acquisition is not None
    assert item.data_acquisition["screening_handoff_ready"] is True
    assert len(item.data_sources) == 2
    assert item.data_sources[0]["columns"]["measurement"] == "Saliva_Ct"
    assert len(item.artifacts) == 79
    assert item.paper_id == "10_1038_s41564_022_01105_z"
    assert len(item.paper_text) > 0
    assert "Daily longitudinal sampling of SARS-CoV-2 infection" in item.paper_text


def test_load_all_three_attached_screened_papers():
    expected = [
        ("10_1038_s41564_022_01105_z.json", "10.1038/s41564-022-01105-z", "scr-10_1038_s41564_022_01105_z-d7aca998", "Saliva_Ct"),
        ("10_1038_s41467_023_41941_z.json", "10.1038/s41467-023-41941-z", "scr-10_1038_s41467_023_41941_z-2eb662ad", "CtT1"),
        ("10_1128_jcm_01785_21.json", "10.1128/jcm.01785-21", "scr-10_1128_jcm_01785_21-bd099d7c", "Adjusted Viral Load N1 (copies/mL)"),
    ]
    for fname, doi, rid, meas in expected:
        path = FIXTURES_OUTPUTS / fname
        item = intake.load_intake(path)
        assert item.doi == doi
        assert item.record["record_id"] == rid
        assert item.record["schema_version"] == "1.4"
        assert item.record["label"]["status"] == "DE"
        assert item.envelope["status"] == "screened"
        assert item.data_sources[0]["columns"]["measurement"] == meas


def test_auto_indexing_folder_of_screened_outputs(tmp_path):
    import shutil
    outputs_dir = tmp_path / "screening_run"
    outputs_dir.mkdir()
    for fname in ("10_1038_s41564_022_01105_z.json", "10_1038_s41467_023_41941_z.json", "10_1128_jcm_01785_21.json"):
        shutil.copyfile(FIXTURES_OUTPUTS / fname, outputs_dir / fname)

    ready, skipped = intake.list_ready(outputs_dir)
    assert skipped == []
    assert len(ready) == 3
    assert "10.1038/s41564-022-01105-z" in ready
    assert "10.1038/s41467-023-41941-z" in ready
    assert "10.1128/jcm.01785-21" in ready

    # Load by DOI
    item1 = intake.load_intake(outputs_dir, "10.1038/s41564-022-01105-z")
    assert item1.paper_id == "10_1038_s41564_022_01105_z"

    # Load by paper_id
    item2 = intake.load_intake(outputs_dir, "10_1038_s41467_023_41941_z")
    assert item2.doi == "10.1038/s41467-023-41941-z"

    # Load by filename
    item3 = intake.load_intake(outputs_dir, "10_1128_jcm_01785_21.json")
    assert item3.doi == "10.1128/jcm.01785-21"


def test_screening_context_includes_verified_sources_and_evidence():
    item = intake.load_intake(FIXTURES_OUTPUTS / "10_1038_s41564_022_01105_z.json")
    ctx = intake.screening_context(item.envelope)

    assert "SCREENING RESULT" in ctx
    assert "label: DE" in ctx
    assert "VERIFIED DATA SOURCES:" in ctx
    assert "columns: individual_id=Ind time=Time measurement=Saliva_Ct" in ctx
    assert "IDENTIFIER ASSIGNMENTS:" in ctx
    assert "NECESSARY EVIDENCE:" in ctx
    assert "DATA ACQUISITION:" in ctx
    assert "Saliva_Ct" in ctx


def test_proposal_links_with_envelope():
    item = intake.load_intake(FIXTURES_OUTPUTS / "10_1038_s41564_022_01105_z.json")
    links = intake.proposal_links(item.envelope)
    assert links == {
        "screening_record_id": "scr-10_1038_s41564_022_01105_z-d7aca998",
        "source_doi": "10.1038/s41564-022-01105-z",
    }


def test_mark_status_on_auto_indexed_dir(tmp_path):
    import shutil
    outputs_dir = tmp_path / "screening_run"
    outputs_dir.mkdir()
    shutil.copyfile(FIXTURES_OUTPUTS / "10_1038_s41564_022_01105_z.json", outputs_dir / "10_1038_s41564_022_01105_z.json")

    doi = "10.1038/s41564-022-01105-z"
    rid = "scr-10_1038_s41564_022_01105_z-d7aca998"
    intake.mark_status(outputs_dir, doi, rid, "kb_updated", thread_id="t-abc")

    idx = intake.load_index(outputs_dir)
    assert idx[doi]["processing_status"] == "kb_updated"
    assert idx[doi]["kb_thread_id"] == "t-abc"



# ------------------------------------------------------------ run layout: <paper_id>.json + reports/
PAPER_ID = "10_1038_s41564_022_01105_z"
DOI = "10.1038/s41564-022-01105-z"
RID = "scr-10_1038_s41564_022_01105_z-d7aca998"


def _run_with_entry(tmp_path):
    import shutil
    run = tmp_path / "run"
    run.mkdir()
    shutil.copyfile(FIXTURES_OUTPUTS / f"{PAPER_ID}.json", run / f"{PAPER_ID}.json")
    return run


def test_paper_named_entries_load(tmp_path):
    run = _run_with_entry(tmp_path)
    (run / "reports").mkdir()
    (run / "reports" / "summary.json").write_text("[]")     # reports/ is not an entry source
    index = intake.load_index(run)
    assert list(index) == [DOI]
    assert index[DOI]["record_path"] == f"{PAPER_ID}.json"


def test_status_index_found_in_reports(tmp_path):
    run = _run_with_entry(tmp_path)
    (run / "reports").mkdir()
    intake.mark_status(run, DOI, RID, "kb_updated", thread_id="t1")
    written = run / "reports" / "paper_status_index.json"
    assert written.exists() and not (run / "paper_status_index.json").exists()
    assert intake.load_index(run)[DOI]["processing_status"] == "kb_updated"
    assert len(intake.load_index(run)) == 1                 # status index is never read as an entry


def test_old_outputs_index_still_found(tmp_path):
    run = _run_with_entry(tmp_path)
    (run / "outputs").mkdir()
    intake.mark_status(run, DOI, RID, "kb_updated")
    assert (run / "outputs" / "paper_status_index.json").exists()
    assert intake.load_index(run)[DOI]["processing_status"] == "kb_updated"


def test_reports_index_wins_over_outputs(tmp_path):
    run = _run_with_entry(tmp_path)
    (run / "outputs").mkdir()
    (run / "reports").mkdir()
    (run / "outputs" / "paper_status_index.json").write_text("{}")
    (run / "reports" / "paper_status_index.json").write_text("{}")
    assert intake._index_path(run) == run / "reports" / "paper_status_index.json"


def test_nested_invalid_records_keep_distinct_paper_ids(tmp_path):
    run=tmp_path/'run'
    (run/'reports').mkdir(parents=True)
    for pid in ['paper-a','paper-b']:
        folder=run/pid
        folder.mkdir()
        (folder/'screening.json').write_text(json.dumps({'status':'screening_failed','record':None}))
    index=intake.load_index(run)
    assert set(index)=={'paper-a','paper-b'}
    for pid,entry in index.items():
        assert entry['paper_id']==pid
        assert entry['processing_status']=='invalid'
        # Fix #2: a failed-screening envelope now reports the real reason, not the
        # misleading 'unsupported schema_version'.
        assert 'screening failed' in entry['input_error']
