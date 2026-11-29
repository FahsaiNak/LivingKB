"""Hand-off tests: our agent consuming the screener's output.

Every test runs twice:
  snapshot  records built from the peer's real fixtures (fast, always runs)
  live      the peer's own mock-mode run, executed in a temp copy of its
            project (skipped if the project or langgraph is missing)
The snapshot keeps us honest day to day; the live run catches drift.
"""
import hashlib
import json
from pathlib import Path

import pytest

import helpers
import screening_project
from agent import checks, intake
from helpers import PIDS

# index keys are the papers' DOIs (p4 is a preprint with its own DOI)
P1, P2, P3 = "10.0000/synthetic.p1", "10.0000/synthetic.p2", "10.0000/synthetic.p3"
P4, P5 = "10.0000/synthetic.p4-preprint", "10.0000/synthetic.p5"


# ------------------------------------------------------------ the contract
def test_records_match_the_published_schema(screener_output):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(screening_project.schema_path().read_text())
    for pid in PIDS:
        jsonschema.validate(helpers.record(screener_output, pid), schema)


def test_index_and_records_agree(screener_output):
    idx = helpers.index(screener_output)
    assert len(idx) == 5
    for pid in PIDS:
        rec = helpers.record(screener_output, pid)
        entry = idx[rec["paper"]["doi"]]
        assert entry["record_id"] == rec["record_id"]
        final = rec.get("final_label") if "final_label" in rec else rec["label"]["status"]
        assert entry["screening_label"] == final
        assert entry["processing_status"] == "screened"
        assert (screener_output / "outputs" / entry["record_path"]).exists()


def test_labels_match_the_peers_gold_labels(screener_output):
    # The peer's gold labels are coarse. The screener now refines "data exists" into
    # DE (openly machine-readable) vs DE-NEA (exists, needs a request), so a DE-NEA
    # record satisfies a DE gold label. Everything else must match exactly.
    refines = {"DE": {"DE", "DE-NEA"}}
    for pid, meta in helpers.papers(screener_output).items():
        got = helpers.record(screener_output, pid)["label"]["status"]
        gold = meta["gold_label"]
        assert got in refines.get(gold, {gold}), f"{pid}: label {got!r} does not match gold {gold!r}"


def test_content_hash_matches_the_real_paper_text(screener_output):
    for pid in PIDS:
        text = helpers.paper_text(screener_output, pid)
        want = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
        assert helpers.record(screener_output, pid)["paper"]["content_hash"] == want


# ------------------------------------------------------------ who we act on
def test_queue_acts_on_de_and_trusted_dai_only(screener_output):
    ready, skipped = intake.list_ready(screener_output)
    assert ready == [P1]                                  # p4's label is a demo auto-curator answer
    why = dict(skipped)
    assert why[P4] == "review_status=demo_auto_curator"
    for key in (P2, P3, P5):
        record = helpers.record(screener_output, intake.load_index(screener_output)[key]["paper_id"])
        if record.get("review_status") == "pending":
            assert "pending" in why[key]
        else:
            assert "is not actioned here" in why[key]


def test_queue_with_allow_demo_adds_the_dai_paper(screener_output):
    assert sorted(intake.list_ready(screener_output, allow_demo=True)[0]) == sorted([P1, P4])


def test_intake_loads_the_real_paper_and_record(screener_output):
    p1 = intake.load_intake(screener_output, P1)
    assert p1.record["label"]["status"] == "DE"
    assert "Twelve adult ferrets" in p1.paper_text
    p4 = intake.load_intake(screener_output, P4, allow_demo=True)
    assert p4.record["label"]["status"] == "DAI" and "FICTCOHORT" in p4.paper_text


def test_skipped_papers_are_refused_with_a_reason(screener_output):
    with pytest.raises(ValueError, match="demo_auto_curator"):
        intake.load_intake(screener_output, P4)
    with pytest.raises(ValueError, match="not actioned"):
        intake.load_intake(screener_output, P5)


def test_tampered_paper_is_refused(screener_output):
    path = screener_output / "fixtures" / helpers.papers(screener_output)["p1"]["file"]
    path.write_text(path.read_text() + "\nAn extra sentence added after screening.\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        intake.load_intake(screener_output, P1)


# ------------------------------------------------------------ evidence
def test_every_cited_quote_and_tool_id_verifies_with_our_checks(screener_output):
    """Their verifier and our checks must agree on what counts as evidence."""
    for pid in PIDS:
        rec, text = helpers.record(screener_output, pid), helpers.paper_text(screener_output, pid)
        ok_tools = checks.valid_tool_ids(rec)
        for name, fact in rec["facts"].items():
            for ev in fact["evidence"]:
                if ev.get("quote"):
                    assert checks.quote_in_paper(ev["quote"], text), f"{pid}.{name}: {ev['quote']!r}"
                else:
                    assert ev["tool_call_id"] in ok_tools, f"{pid}.{name}: {ev['tool_call_id']}"


def test_p1_access_is_backed_by_the_locators_source_observations(screener_output):
    rec = helpers.record(screener_output, "p1")
    ids = helpers.tool_ids(rec, "access")
    log = {e["id"]: e for e in rec["tool_log"]}
    assert ids and all(tid in log for tid in ids)
    proof = [log[tid] for tid in ids]
    assert all(c["tool"] in {"list_repo_files", "peek_table", "verify_data_access"} for c in proof)
    source = json.dumps([c["result"] for c in proof])
    assert "shedding_per_animal.csv" in source and "animal_id" in source and "day" in source
    assert any((c["tool"] == "peek_table" and c["result"].get("head")) or
               (c["tool"] == "verify_data_access" and c["result"].get("status") == "verified")
               for c in proof)


# ------------------------------------------------------------ prompt context
def test_context_for_p1_lists_citable_tool_ids(screener_output):
    record = helpers.record(screener_output, "p1")
    ctx = intake.screening_context(record)
    ids = helpers.tool_ids(record, "access")
    assert "label: DE" in ctx and "shedding_per_animal.csv" in ctx
    assert ids and all(f"[{tid}]" in ctx for tid in ids)


def test_context_for_p4_points_at_the_kb_study(screener_output):
    ctx = intake.screening_context(helpers.record(screener_output, "p4"))
    assert "label: DAI" in ctx and "Doe2025" in ctx and "doe2025-journal" in ctx
    assert "kb_match.study_id" in ctx          # the hint to look the study up, not the preprint DOI


def test_proposal_links_use_the_kb_match_for_dai(screener_output):
    p4 = helpers.record(screener_output, "p4")
    links = intake.proposal_links(p4)
    assert links == {"screening_record_id": p4["record_id"],
                     "source_doi": "10.0000/synthetic.p4-preprint",   # the preprint
                     "study_id": "Doe2025"}                            # what the KB rows carry
    assert "study_id" not in intake.proposal_links(helpers.record(screener_output, "p1"))


# ------------------------------------------------------------ write-back
def test_status_writeback_preserves_existing_peer_metadata(screener_output):
    before = helpers.index(screener_output)
    rid = before[P1]["record_id"]
    intake.mark_status(screener_output, P1, rid, "kb_proposal_approved", thread_id="t-1")
    after = helpers.index(screener_output)
    assert after[P1]["processing_status"] == "kb_proposal_approved" and after[P1]["kb_thread_id"] == "t-1"
    for k in ("paper_id", "record_id", "screening_label", "review_status", "record_path"):
        assert after[P1][k] == before[P1][k]
    for key, old_entry in before.items():
        if key != P1:
            assert {field: after[key][field] for field in old_entry} == old_entry
    assert intake.list_ready(screener_output)[0] == []        # done papers leave the queue


def test_writeback_refuses_after_a_rescreen(screener_output):
    with pytest.raises(RuntimeError, match="changed since intake"):
        intake.mark_status(screener_output, P1, "scr-p1-someone-else", "kb_updated")


# ------------------------------------------------------------ proposals vs the real records
def _prop(action, evidence, **kw):
    from types import SimpleNamespace as NS
    return NS(**{"action": action, "evidence": evidence, "changes": [], "target_rows": [],
                 "source_doi": None, "study_id": None, **kw})


def _ev(i, quote=None, tool=None):
    from types import SimpleNamespace as NS
    return NS(evidence_id=i, claim="c", quote=quote, tool_call_id=tool)


def _ch(field, old, new, ids):
    from types import SimpleNamespace as NS
    return NS(field=field, old_value=old, new_value=new, evidence_ids=ids)


def _validate(root, pid, proposal):
    return checks.validate(proposal, helpers.paper_text(root, pid), helpers.record(root, pid))


def test_p1_recruit_with_real_evidence_still_reports_missing_essential_fields(screener_output, opkc_kb):
    rec = helpers.record(screener_output, "p1")
    p = _prop("recruit", [_ev("e1", helpers.quotes(rec)[0]), _ev("e2", tool=helpers.tool_ids(rec, "access")[0])],
              changes=[_ch("Pathogen", None, "influenza A(H3N2)", ["e1"]), _ch("Units", None, "log10 copies/mL", ["e2"])],
              source_doi=helpers.doi(screener_output, "p1"))
    errors, warnings = _validate(screener_output, "p1", p)
    assert not errors
    assert len(warnings) == 1 and "essential" in warnings[0] and "IndivID" in warnings[0]


def test_p1_rejects_a_fabricated_quote_and_a_made_up_tool_id(screener_output, opkc_kb):
    p = _prop("recruit", [_ev("e1", "All twelve ferrets were sampled hourly for a month."),
                          _ev("e2", tool="locator-9-9")],
              changes=[_ch("Pathogen", None, "x", ["e1", "e2"])])
    errors, _ = _validate(screener_output, "p1", p)
    assert sum("not verifiable" in e for e in errors) == 2


def test_p4_recruit_is_rejected_because_the_study_is_already_in_the_kb(screener_output, opkc_kb):
    rec = helpers.record(screener_output, "p4")
    links = intake.proposal_links(rec)                          # what the graph stamps on the proposal
    p = _prop("recruit", [_ev("e1", helpers.quotes(rec)[0])],
              changes=[_ch("Pathogen", None, "SARS-CoV-2", ["e1"])],
              source_doi=links["source_doi"], study_id=links["study_id"])
    errors, _ = _validate(screener_output, "p4", p)
    # Already represented (DAI label and rows under the matched study): recruit is rejected
    # and steered to no_action, so the data is not duplicated.
    assert any("DAI" in e and "no_action" in e for e in errors)
    assert any("already holds 3 row" in e for e in errors)      # found via study_id, not the preprint DOI


def test_p4_revise_of_an_existing_row_validates_against_the_live_kb(screener_output, opkc_kb):
    from types import SimpleNamespace as NS
    rec = helpers.record(screener_output, "p4")
    # addressed with the schema's names; the agent resolves them to GlobalIndivID / TimeDays / BiomarkerQuantity
    target = [NS(match={"StudyID": "Doe2025", "Patient Identifier": "Doe2025_FC001", "Time": "1"})]
    good = _prop("revise", [_ev("e1", helpers.quotes(rec)[0])], target_rows=target,
                 changes=[_ch("Biomarker Quantity", "7.0", "7.1", ["e1"])])
    assert _validate(screener_output, "p4", good) == ([], [])
    stale = _prop("revise", [_ev("e1", helpers.quotes(rec)[0])], target_rows=target,
                  changes=[_ch("Biomarker Quantity", "6.9", "7.1", ["e1"])])
    errors, _ = _validate(screener_output, "p4", stale)
    assert any("does not match the KB value '7.0'" in e for e in errors)


# ------------------------------------------------------------ Screened paper output envelope handoff
def test_handoff_with_screened_paper_envelope_fixture(opkc_kb):
    fixture_path = Path(__file__).parent / "fixtures" / "screening_outputs" / "10_1038_s41564_022_01105_z.json"
    item = intake.load_intake(fixture_path)

    # 1. Proposal links populated from screening envelope
    links = intake.proposal_links(item.envelope)
    assert links["screening_record_id"] == "scr-10_1038_s41564_022_01105_z-d7aca998"
    assert links["source_doi"] == "10.1038/s41564-022-01105-z"

    # 2. Screening context contains sources and previews
    ctx = intake.screening_context(item.envelope)
    assert "Saliva_Ct" in ctx
    assert "VERIFIED DATA SOURCES:" in ctx

    # 3. Validation with evidence from the screened paper's necessary_evidence and tool log
    ev_quote = item.record["necessary_evidence"]["Pathogen"][0]["quote"]
    tool_id = item.record["necessary_evidence"]["BiomarkerQuantity"][0]["tool_call_id"]
    p = _prop("recruit",
              [_ev("e1", ev_quote), _ev("e2", tool=tool_id)],
              changes=[_ch("Pathogen", None, "SARS-CoV-2", ["e1"]),
                       _ch("Units", None, "Ct", ["e2"])],
              source_doi=links["source_doi"])

    errors, warnings = checks.validate(p, item.paper_text, item.record)
    assert errors == []

