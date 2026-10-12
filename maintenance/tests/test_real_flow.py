"""The whole agent on the REAL OPKC KB and schema, with a scripted LLM (no Ollama).

Same machinery as test_graph_flow.py (intake, LangGraph, checkpointer, validation,
tools, CSV, write-back) but over 89k real rows. Every test edits a private COPY
of the KB, on both screener variants (snapshot, live). Skipped when the real KB /
schema, langgraph, or the screener project are missing.
"""
import json
from pathlib import Path

import pytest

for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "langchain_ollama", "pydantic"):
    pytest.importorskip(_mod)

from langchain_core.messages import ToolMessage

import helpers
from agent import database as db, scripted
from flowkit import make_flow


@pytest.fixture
def flow(monkeypatch, tmp_path, kb_copy, screener_output):
    f = make_flow(monkeypatch, tmp_path, screener_output)
    f.kb = kb_copy
    return f


def repoint_p4(root, row):
    """The peer's p4 is matched to a synthetic study that is not in the real KB.
    Re-point the (private copy of the) record at a real study so a revise has real rows to hit."""
    path = Path(root) / "outputs" / "p4.json"
    rec = json.loads(path.read_text())
    rec["kb_match"].update(study_id=row["StudyID"], doi=row["DOI"], cohort=None,
                           title=f"{row['StudyID']} (a real KB study)")
    path.write_text(json.dumps(rec))
    return rec


def real_revise(flow, real_df):
    row = db.find_unique_row(real_df)
    rec = repoint_p4(flow.root, row)
    new = db.bump(row["BiomarkerQuantity"])
    proposal = scripted.revise_proposal(rec, match=db.identity_match(row), field="Biomarker Quantity",
                                        old=row["BiomarkerQuantity"], new=new)
    return row, new, proposal


# ------------------------------------------------------------ recruit / DAI
def test_p1_recruit_is_flagged_for_missing_essential_columns_and_never_applied(flow):
    flow.install([scripted.recruit_proposal(helpers.record(flow.root, "p1"))])
    before = flow.kb.sha()

    key, entry = flow.run("p1")
    assert entry["processing_status"] == "kb_review_pending"
    flow.rm.resume(entry["kb_thread_id"], "approve")

    entry = helpers.index(flow.root)[key]
    assert entry["processing_status"] == "kb_proposal_approved"
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    assert [c["field"] for c in saved["proposal"]["changes"]] == ["Pathogen", "PathogenSubtype"]  # schema -> CSV names
    assert any("essential" in w for w in saved["warnings"])
    assert flow.kb.sha() == before


def test_a_dai_paper_whose_kb_study_is_not_in_the_csv_is_escalated(flow):
    """The peer's synthetic KB index names Doe2025; the real OPKC CSV has no such study."""
    flow.install([scripted.no_action_proposal()])
    before = flow.kb.sha()

    key, entry = flow.run("p4", allow_demo=True)
    assert entry["processing_status"] == "kb_review_pending"     # a clean no_action would have skipped review
    flow.rm.resume(entry["kb_thread_id"], "approve")

    entry = helpers.index(flow.root)[key]
    assert entry["processing_status"] == "kb_no_change"
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    assert any("Doe2025" in w and "no rows" in w for w in saved["warnings"])
    assert flow.kb.sha() == before


# ------------------------------------------------------------ revise a real row
def test_a_revise_of_a_real_row_changes_exactly_one_cell(flow, real_df):
    row, new, proposal = real_revise(flow, real_df)
    flow.install([proposal])

    key, entry = flow.run("p4", allow_demo=True)
    assert entry["processing_status"] == "kb_review_pending"
    flow.rm.resume(entry["kb_thread_id"], "approve")

    entry = helpers.index(flow.root)[key]
    assert entry["processing_status"] == "kb_updated"
    diff = db.diff_kb(flow.kb.original, flow.kb.path)
    assert diff["changed_cells"] == 1 and diff["rows_before"] == diff["rows_after"] == len(real_df)
    assert (diff["examples"][0]["column"], diff["examples"][0]["new"]) == ("BiomarkerQuantity", new)
    before, after = flow.kb.original.read_bytes().split(b"\n"), flow.kb.path.read_bytes().split(b"\n")
    assert sum(a != b for a, b in zip(before, after)) == 1       # a one-line git diff
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    assert saved["proposal"]["study_id"] == row["StudyID"]       # stamped from kb_match


def test_a_change_made_while_review_was_pending_is_not_overwritten(flow, real_df):
    row, new, proposal = real_revise(flow, real_df)
    flow.install([proposal])
    key, entry = flow.run("p4", allow_demo=True)

    df = db.load_kb()                                            # someone else edits the same cell meanwhile
    mask = (df["GlobalIndivID"] == row["GlobalIndivID"]) & (df["TimeDays"] == row["TimeDays"])
    df.loc[mask, "BiomarkerQuantity"] = "0.5"
    db.save_kb(df)
    edited = flow.kb.sha()

    flow.rm.resume(entry["kb_thread_id"], "approve")
    entry = helpers.index(flow.root)[key]
    assert entry["processing_status"] == "kb_proposal_approved"  # saved for manual apply, not applied
    assert Path(entry["kb_proposal_path"]).exists()
    assert flow.kb.sha() == edited                               # their edit survives


# ------------------------------------------------------------ what the model actually sees
def test_search_results_reach_the_model_as_a_compact_summary(flow, real_df):
    study = real_df["StudyID"].value_counts().idxmax()
    expected = int((real_df["StudyID"] == study).sum())
    call = {"name": "search_opkc", "args": {"query": study}, "id": "call-1", "type": "tool_call"}
    agent, _ = flow.install([scripted.no_action_proposal()], tool_call=call)

    flow.run("p4", allow_demo=True)
    tool_messages = [m for m in agent.seen[1] if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1
    payload = json.loads(tool_messages[0].content)
    assert payload["total_matches"] >= expected
    assert len(tool_messages[0].content) < 8000                  # not 20k+ rows


def test_all_four_tools_work_on_the_real_kb(real_df, real_env):
    from agent.tools import find_opkc_duplicates, get_opkc_record, get_opkc_schema, search_opkc
    row = db.find_unique_row(real_df)

    schema = json.loads(get_opkc_schema.invoke({}))
    assert schema["fields"]["Time"]["csv_columns"] == ["TimeDays"]

    found = json.loads(search_opkc.invoke({"query": row["StudyID"]}))
    assert found["total_matches"] >= int((real_df["StudyID"] == row["StudyID"]).sum())

    rec = json.loads(get_opkc_record.invoke({"study_id": row["StudyID"], "patient_id": row["GlobalIndivID"],
                                             "time": db.identity_match(row)["Time"]}))
    assert rec["total_matches"] == 1 and rec["rows"][0]["BiomarkerQuantity"] == row["BiomarkerQuantity"]

    dup = json.loads(find_opkc_duplicates.invoke({"doi": row["DOI"]}))
    assert dup["total_matches"] == int((real_df["DOI"] == row["DOI"]).sum())
    assert all(len(json.dumps(x)) < 8000 for x in (schema, found, rec, dup))
