"""End-to-end tests in mock mode: LangGraph, every branch of the spec's flow."""
import pytest

from run_demo import run

EXPECT = {
    # paper: (final label, route, replans, escalated, critic debated)
    "p1": ("DE", "full", 0, False, False),    # Public source preview verifies individual kinetics
    "p2": ("DE", "full", 0, True, False),      # public figure; visual method review
    "p3": ("MO", "full", 0, False, False),     # rejection label accepted only with Critic agreement
    "p4": ("DAI", "full", 0, True, False),     # KB match -> always to the curator
    "p5": ("NA", "full", 1, False, False),     # fabricated quote -> re-plan -> NA
}


@pytest.fixture(scope="module")
def records(tmp_path_factory):
    rows = run("mock", list(EXPECT), out_dir=tmp_path_factory.mktemp("records"))
    return {r["paper_id"]: r for r in rows}


@pytest.mark.parametrize("pid", list(EXPECT))
def test_paths_and_labels(records, pid):
    label, route, replans, escalated, debated = EXPECT[pid]
    r = records[pid]
    assert r["label"]["status"] == label
    assert r["path"]["route"] == route
    assert r["path"]["replans"] == replans
    assert r["review"]["required"] == escalated
    assert any(d.get("round") == 1 for d in r["path"]["debate"]) == debated


def test_public_preview_is_handed_to_extraction_agent(records):
    access = records["p1"]["data_access"]
    assert access["status"] == "verified"
    source = access["sources"][0]
    assert source["location"]["file"] == "shedding_per_animal.csv"
    assert source["extraction_method"] == "read_csv"
    assert source["method_status"] == "preview_verified"
    assert source["evidence_tool_call_id"] == "locator-0-2"


def test_p5_reflection_recorded(records):
    assert "pooling sentence" in records["p5"]["path"]["reflections"][0]


TIERS = {"p1": "small", "p2": "large", "p3": "small", "p4": "large", "p5": "large"}


def test_router_tiers_and_full_path(records):
    for pid, rec in records.items():
        assert rec["routing"]["mode"] == "tier"
        assert rec["routing"]["tier"] == TIERS[pid]
        assert rec["routing"]["confidence"] is None
        assert rec["routing"]["router_labels"] == []
        assert rec["path"]["route"] == "full"
        assert all(any(t.startswith(owner + ":") for t in rec["trace"])
                   for owner in ("planner", "reader", "locator", "librarian"))


def test_fixed_tier_keeps_labels(tmp_path):
    from config import Config
    rows = run("mock", list(EXPECT), cfg=Config(router_mode="off", default_tier="large"),
               quiet=True, out_dir=tmp_path)
    assert all(r["label"]["status"] == EXPECT[r["paper_id"]][0] for r in rows)
    assert all(r["path"]["route"] == "full" for r in rows)
    assert all(r["routing"]["tier"] == "large" for r in rows)


def test_evaluation_compares_full_path_tiers(tmp_path):
    from evaluate import evaluate
    rows = {r["config"]: r for r in evaluate("mock", list(EXPECT), 1, tmp_path)}
    assert set(rows) == {"A_tier_router", "C_full_loop_large"}
    assert all(r["calls_med"] > 0 and r["units_med"] > 0 for r in rows.values())
    assert all(r["fast_path"] == 0 for r in rows.values())
    assert all(r["accuracy"] == 1.0 for r in rows.values())


def test_records_match_the_published_schema(records):
    import json
    from pathlib import Path
    import jsonschema
    schema = json.loads((Path(__file__).resolve().parents[1] / "schemas" / "screening_record.schema.json").read_text())
    for rec in records.values():
        assert rec["tags"] == []
        jsonschema.validate(rec, schema)


def test_kb_match_leads_and_open_questions(records):
    assert records["p4"]["kb_match"]["study_id"] == "Doe2025"
    assert records["p4"]["kb_match"]["relation"] == "same_cohort"
    assert records["p1"]["kb_match"] is None
    assert records["p3"]["leads"][0]["citation"] == "[12]"
    assert any("time_relative_to_day0" in q for q in records["p5"]["open_questions"])
    assert records["p1"]["agent_versions"]["framework"] == "langgraph"
