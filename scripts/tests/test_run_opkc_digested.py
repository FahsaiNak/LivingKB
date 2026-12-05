import csv
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "run_opkc_digested", REPO / "scripts" / "run_opkc_digested.py")
rod = importlib.util.module_from_spec(_spec)
sys.modules["run_opkc_digested"] = rod
_spec.loader.exec_module(rod)


INDEX_FIELDS = ["paper_id", "resolved_paper_id", "doi", "status", "proposed_label",
                "final_label", "derived_label", "review_status", "acquisition_status", "error"]


def _write_index_csv(run, rows):
    reports = run / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    with (reports / "index.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=INDEX_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in INDEX_FIELDS})


def test_initial_summary_comes_from_screening_index_csv(tmp_path):
    run = tmp_path / "run"
    _write_index_csv(run, [
        {"paper_id": "p1", "doi": "10.1/a", "status": "screened", "final_label": "DE"},
        {"paper_id": "p2", "doi": "10.1/b", "status": "screened", "final_label": "DE"},
        {"paper_id": "p3", "doi": "10.1/c", "status": "pending_recovery"},
        {"paper_id": "p4", "doi": "10.1/d", "status": "pending_review"},
    ])
    total, statuses = rod.screening_statuses(run)
    assert total == 4
    assert statuses == {"screened": 2, "pending_recovery": 1, "pending_review": 1}


def test_final_summary_overlays_only_action_outcomes_on_the_screener_inventory(tmp_path):
    run = tmp_path / "run"
    _write_index_csv(run, [
        {"paper_id": "p1", "doi": "10.1/a", "status": "screened"},
        {"paper_id": "p2", "doi": "10.1/b", "status": "screened"},
        {"paper_id": "p3", "doi": "10.1/c", "status": "pending_review"},
    ])
    # The action overlay: p1 applied, p2 failed, and a STALE screening status for p3 that must be
    # ignored in favour of the screener's own index.csv.
    (run / "reports" / "paper_status_index.json").write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "p1", "processing_status": "kb_updated"},
        "10.1/b": {"doi": "10.1/b", "paper_id": "p2", "processing_status": "kb_agent_failed"},
        "10.1/c": {"doi": "10.1/c", "paper_id": "p3", "processing_status": "invalid"},
    }))
    total, status_map = rod.action_statuses(run)
    assert total == 3
    assert status_map["p1"] == "kb_updated"          # action outcome overlaid
    assert status_map["p2"] == "kb_agent_failed"     # action outcome overlaid
    assert status_map["p3"] == "pending_review"      # screener status kept, stale overlay ignored


def test_reset_statuses_tolerates_a_missing_overlay(tmp_path):
    run = tmp_path / "run"
    (run / "reports").mkdir(parents=True)
    missing = run / "reports" / "paper_status_index.json"
    assert rod.reset_statuses(missing) == 0   # no overlay yet: nothing to clear, no crash


def test_reset_statuses_clears_action_outcomes_back_to_screened(tmp_path):
    run = tmp_path / "run"
    (run / "reports").mkdir(parents=True)
    overlay = run / "reports" / "paper_status_index.json"
    overlay.write_text(json.dumps({
        "10.1/a": {"processing_status": "kb_updated", "kb_thread_id": "t1"},
        "10.1/b": {"processing_status": "kb_agent_failed"},
        "10.1/c": {"processing_status": "invalid"},   # a screening status: left untouched
    }))
    assert rod.reset_statuses(overlay) == 2
    after = json.loads(overlay.read_text())
    assert after["10.1/a"]["processing_status"] == "screened"
    assert "kb_thread_id" not in after["10.1/a"]
    assert after["10.1/b"]["processing_status"] == "screened"
    assert after["10.1/c"]["processing_status"] == "invalid"


def test_reports_index_resolves_to_the_nested_reports_path_before_the_overlay_exists(tmp_path):
    # The overlay does not exist before pass 1 runs, but the action agent writes it under reports/.
    # reports_index must resolve to that nested path anyway, so the pass-2 reset reads where the
    # agent wrote (the bug: it returned the flat run-dir path and reset nothing).
    run = tmp_path / "run"
    (run / "reports").mkdir(parents=True)   # reports/ exists (holds index.csv) but no overlay yet
    assert rod.reports_index(run) == run / "reports" / "paper_status_index.json"
    # Once the overlay exists nested, it is still returned.
    (run / "reports" / "paper_status_index.json").write_text("{}")
    assert rod.reports_index(run) == run / "reports" / "paper_status_index.json"


def test_reset_statuses_default_clears_every_action_outcome(tmp_path):
    # The default (no `statuses` argument) resets EVERY resettable action outcome -- applied papers
    # (with per-stream entries) and failed papers alike -- back to `screened`. This is the fresh-run
    # reset used before pass 1.
    run = tmp_path / "run"
    (run / "reports").mkdir(parents=True)
    overlay = rod.reports_index(run)   # resolves to the nested path even though it does not exist yet
    overlay.write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated",
                   "kb_thread_id": "t1", "streams": {"sid1": {"processing_status": "kb_updated"}}},
        "10.1/b": {"doi": "10.1/b", "paper_id": "pb", "processing_status": "kb_agent_failed"},
        "10.1/c": {"doi": "10.1/c", "paper_id": "pc", "processing_status": "invalid"},
    }))
    assert rod.reset_statuses(overlay) == 2
    after = json.loads(overlay.read_text())
    assert after["10.1/a"]["processing_status"] == "screened" and "streams" not in after["10.1/a"]
    assert after["10.1/b"]["processing_status"] == "screened"
    assert after["10.1/c"]["processing_status"] == "invalid"   # a screening status is left alone


def test_second_pass_reset_requeues_only_failed_papers(tmp_path):
    # The second pass retries ONLY the papers that failed pass 1. Passing statuses={"kb_agent_failed"}
    # resets just those to `screened`; every successful outcome (applied, no-change, review-pending)
    # is left in place so a later `--all` does not re-run it. This is what --second-pass does now.
    run = tmp_path / "run"
    (run / "reports").mkdir(parents=True)
    overlay = rod.reports_index(run)
    overlay.write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated",
                   "kb_thread_id": "t1", "streams": {"sid1": {"processing_status": "kb_updated"}}},
        "10.1/b": {"doi": "10.1/b", "paper_id": "pb", "processing_status": "kb_agent_failed"},
        "10.1/c": {"doi": "10.1/c", "paper_id": "pc", "processing_status": "kb_no_change"},
        "10.1/d": {"doi": "10.1/d", "paper_id": "pd", "processing_status": "kb_review_pending"},
        "10.1/e": {"doi": "10.1/e", "paper_id": "pe", "processing_status": "invalid"},
    }))
    assert rod.reset_statuses(overlay, statuses={"kb_agent_failed"}) == 1
    after = json.loads(overlay.read_text())
    assert after["10.1/b"]["processing_status"] == "screened"     # the failed paper is re-queued
    assert after["10.1/a"]["processing_status"] == "kb_updated"   # applied: kept, not re-run
    assert "streams" in after["10.1/a"]                           # its artifacts are preserved
    assert after["10.1/c"]["processing_status"] == "kb_no_change"
    assert after["10.1/d"]["processing_status"] == "kb_review_pending"
    assert after["10.1/e"]["processing_status"] == "invalid"


def test_final_summary_prefers_the_better_of_pass1_and_pass2(tmp_path):
    run = tmp_path / "run"
    _write_index_csv(run, [
        {"paper_id": "pa", "doi": "10.1/a", "status": "screened"},   # applied p1, flips failed p2
        {"paper_id": "pb", "doi": "10.1/b", "status": "screened"},   # failed p1, applied p2
        {"paper_id": "pc", "doi": "10.1/c", "status": "screened"},   # failed both passes
        {"paper_id": "pd", "doi": "10.1/d", "status": "pending_review"},  # never actioned
    ])
    # Pass-1 snapshot (captured before the pass-2 reset).
    pass1 = {
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated"},
        "10.1/b": {"doi": "10.1/b", "paper_id": "pb", "processing_status": "kb_agent_failed"},
        "10.1/c": {"doi": "10.1/c", "paper_id": "pc", "processing_status": "kb_agent_failed"},
    }
    # Final overlay the action agent wrote during pass 2 (nested path).
    (run / "reports" / "paper_status_index.json").write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_agent_failed"},
        "10.1/b": {"doi": "10.1/b", "paper_id": "pb", "processing_status": "kb_updated"},
        "10.1/c": {"doi": "10.1/c", "paper_id": "pc", "processing_status": "kb_agent_failed"},
    }))
    total, status_map = rod.action_statuses(run, prior_overlays=[pass1])
    assert total == 4
    assert status_map["pa"] == "kb_updated"        # pass-1 success beats pass-2 failure
    assert status_map["pb"] == "kb_updated"        # pass-2 success beats pass-1 failure
    assert status_map["pc"] == "kb_agent_failed"   # failed in both
    assert status_map["pd"] == "pending_review"    # screener status when never actioned


def test_merge_best_outcomes_restores_the_better_pass1_entry_with_its_artifacts(tmp_path):
    run = tmp_path / "run"
    _write_index_csv(run, [
        {"paper_id": "pa", "doi": "10.1/a", "status": "screened"},
        {"paper_id": "pb", "doi": "10.1/b", "status": "screened"},
    ])
    # Pass-1 snapshot: pa applied with its artifacts/streams; pb failed.
    pass1 = {
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated",
                   "kb_thread_id": "t-a", "kb_proposal_path": "p-a.json", "kb_application_id": "app-a",
                   "streams": {"sid1": {"processing_status": "kb_updated"}}},
        "10.1/b": {"doi": "10.1/b", "paper_id": "pb", "processing_status": "kb_agent_failed"},
    }
    overlay = run / "reports" / "paper_status_index.json"
    # Pass-2 last write: pa flipped to failed (already in KB); pb now applied. Current entries also
    # carry screener identity fields that must be preserved.
    overlay.write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_agent_failed",
                   "record_id": "rec-a", "record_path": "x/a.json"},
        "10.1/b": {"doi": "10.1/b", "paper_id": "pb", "processing_status": "kb_updated",
                   "kb_thread_id": "t-b2", "record_id": "rec-b"},
    }))
    restored = rod.merge_best_outcomes(run, prior_overlays=[pass1])
    assert restored == 1   # only pa improves
    after = json.loads(overlay.read_text())
    # pa restored to the applied pass-1 result, carrying its artifacts and streams...
    assert after["10.1/a"]["processing_status"] == "kb_updated"
    assert after["10.1/a"]["kb_thread_id"] == "t-a"
    assert after["10.1/a"]["kb_proposal_path"] == "p-a.json"
    assert after["10.1/a"]["streams"] == {"sid1": {"processing_status": "kb_updated"}}
    # ...while keeping the current entry's screener identity fields so intake still resolves it.
    assert after["10.1/a"]["record_id"] == "rec-a" and after["10.1/a"]["record_path"] == "x/a.json"
    # pb was already the best (pass-2 applied); left untouched, never downgraded.
    assert after["10.1/b"]["processing_status"] == "kb_updated" and after["10.1/b"]["kb_thread_id"] == "t-b2"


def test_merge_best_outcomes_unions_streams_from_both_passes(tmp_path):
    # Pass 1 applied the primary stream; pass 2 (re-running the paper) applied an ADDITIONAL stream.
    # Restoring the better pass-1 status must not drop the extra stream the later pass recorded.
    run = tmp_path / "run"
    _write_index_csv(run, [{"paper_id": "pa", "doi": "10.1/a", "status": "screened"}])
    pass1 = {"10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated",
                        "kb_thread_id": "t-a", "streams": {"sid1": {"processing_status": "kb_updated"}}}}
    overlay = run / "reports" / "paper_status_index.json"
    overlay.write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_agent_failed",
                   "streams": {"sid2": {"processing_status": "kb_updated"}}}}))
    assert rod.merge_best_outcomes(run, prior_overlays=[pass1]) == 1
    after = json.loads(overlay.read_text())["10.1/a"]
    assert after["processing_status"] == "kb_updated"
    assert set(after["streams"]) == {"sid1", "sid2"}   # both passes' applied streams kept
    assert after["streams"]["sid1"]["processing_status"] == "kb_updated"
    assert after["streams"]["sid2"]["processing_status"] == "kb_updated"


def test_merge_best_outcomes_is_a_no_op_without_a_prior_or_improvement(tmp_path):
    run = tmp_path / "run"
    _write_index_csv(run, [{"paper_id": "pa", "doi": "10.1/a", "status": "screened"}])
    overlay = run / "reports" / "paper_status_index.json"
    overlay.write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated"}}))
    before = overlay.read_text()
    assert rod.merge_best_outcomes(run, prior_overlays=[]) == 0           # no prior snapshot
    # A prior snapshot that is WORSE must not downgrade the current applied entry.
    worse = {"10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_agent_failed"}}
    assert rod.merge_best_outcomes(run, prior_overlays=[worse]) == 0
    assert overlay.read_text() == before   # index untouched


def test_final_summary_with_no_prior_overlay_uses_the_single_overlay(tmp_path):
    run = tmp_path / "run"
    _write_index_csv(run, [{"paper_id": "pa", "doi": "10.1/a", "status": "screened"}])
    (run / "reports" / "paper_status_index.json").write_text(json.dumps({
        "10.1/a": {"doi": "10.1/a", "paper_id": "pa", "processing_status": "kb_updated"}}))
    total, status_map = rod.action_statuses(run)   # no prior_overlays
    assert total == 1 and status_map["pa"] == "kb_updated"


def test_load_token_usage_sums_streams_per_paper_and_overall(tmp_path):
    log = tmp_path / "tok.jsonl"
    log.write_text("\n".join([
        json.dumps({"doi": "10.1/a", "input_tokens": 100, "output_tokens": 20,
                    "total_tokens": 120, "model_calls": 3}),
        json.dumps({"doi": "10.1/a", "input_tokens": 40, "output_tokens": 10,
                    "total_tokens": 50, "model_calls": 1}),   # a second stream of the same paper
        json.dumps({"doi": "10.1/b", "input_tokens": 200, "output_tokens": 50,
                    "total_tokens": 250, "model_calls": 5}),
        "", "not-json",   # blank and malformed lines are skipped, not fatal
    ]))
    per_paper, totals = rod.load_token_usage(log)
    assert per_paper["10.1/a"] == {"input_tokens": 140, "output_tokens": 30,
                                   "total_tokens": 170, "model_calls": 4, "runs": 2}
    assert totals["total_tokens"] == 420 and totals["runs"] == 3 and totals["model_calls"] == 9


def test_load_token_usage_is_empty_without_a_log(tmp_path):
    per_paper, totals = rod.load_token_usage(tmp_path / "missing.jsonl")
    assert per_paper == {} and totals["total_tokens"] == 0


def test_falls_back_to_summary_json_when_index_csv_absent(tmp_path):
    run = tmp_path / "run"
    (run / "reports").mkdir(parents=True)
    (run / "reports" / "summary.json").write_text(json.dumps([
        {"paper_id": "p1", "doi": "10.1/a", "status": "screened"},
        {"paper_id": "p2", "doi": "10.1/b", "status": "pending_recovery"},
    ]))
    total, statuses = rod.screening_statuses(run)
    assert total == 2 and statuses == {"screened": 1, "pending_recovery": 1}
