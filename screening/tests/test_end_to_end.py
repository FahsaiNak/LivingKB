"""End-to-end tests in mock mode: LangGraph, every branch of the spec's flow."""
import pytest

from run_demo import run

EXPECT = {
    # paper: (final label, route, replans, escalated, critic debated)
    "p1": ("DE", "full", 0, False, True),     # Critic challenge, owner revises with new evidence
    "p2": ("DE-NEA", "fast", 0, False, False),  # unanimous Router -> fast path
    "p3": ("MO", "fast", 0, False, False),     # rejection label accepted only with Critic agreement
    "p4": ("DAI", "fast", 0, True, False),     # KB match -> always to the curator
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


def test_p1_revision_is_backed_by_new_tool_evidence(records):
    ev = records["p1"]["facts"]["access"]["evidence"]
    assert {e.get("tool_call_id") for e in ev} == {"locator-d-1", "locator-d-2"}


def test_p5_reflection_recorded(records):
    assert "pooling sentence" in records["p5"]["path"]["reflections"][0]


TIERS = {"p1": "small", "p2": "large", "p3": "small", "p4": "large", "p5": "large"}


def test_router_confidence_and_tiers(records):
    for pid, rec in records.items():
        assert rec["routing"]["mode"] == "confidence"
        assert rec["routing"]["tier"] == TIERS[pid]
        fast = rec["routing"]["confidence"] >= 0.8
        assert (rec["path"]["route"] == "fast") == fast


@pytest.mark.parametrize("router", ["vote", "off"])
def test_other_router_modes_keep_labels(router, tmp_path):
    from config import Config
    rows = run("mock", list(EXPECT), cfg=Config(router_mode=router), quiet=True, out_dir=tmp_path)
    assert all(r["label"]["status"] == EXPECT[r["paper_id"]][0] for r in rows)
    if router == "off":
        assert all(r["path"]["route"] == "full" for r in rows)


def test_ab_harness_shows_router_saves_cost(tmp_path):
    from evaluate import evaluate
    rows = {r["config"]: r for r in evaluate("mock", list(EXPECT), 1, tmp_path)}
    assert rows["A_confidence_router"]["units_med"] < rows["C_full_loop_large"]["units_med"]
    assert rows["A_confidence_router"]["calls_med"] <= rows["B_vote_router"]["calls_med"]
    assert all(r["accuracy"] == 1.0 for r in rows.values())


def test_confidence_router_falls_back_to_vote_without_logprobs(tmp_path, monkeypatch):
    from core.llm import MockLLM
    orig = MockLLM.complete

    def no_probs(self, *a, **k):
        out = orig(self, *a, **k)
        out.pop("_value_probs", None)
        return out
    monkeypatch.setattr(MockLLM, "complete", no_probs)
    rows = {r["paper_id"]: r for r in run("mock", ["p1", "p2"], quiet=True, out_dir=tmp_path)}
    assert rows["p2"]["path"]["route"] == "fast" and len(rows["p2"]["routing"]["router_labels"]) == 3
    assert rows["p1"]["path"]["route"] == "full"
    assert any("fell back to vote" in t for t in rows["p1"]["trace"])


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
