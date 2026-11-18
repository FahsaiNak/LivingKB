"""The paper-reading tools: search_paper, get_field_evidence, get_verified_data_source.

They expose the screening record's already-verified evidence and data source to the
agent, so it can propose real values with citable evidence instead of guessing.
"""
import json

import pytest

from agent import paper_context
from agent.tools import get_field_evidence, get_verified_data_source, search_paper

PAPER = (
    "# A longitudinal SARS-CoV-2 study\n"
    "Viral load was measured daily by RT-PCR in 40 participants.\n"
    "Each participant was identified by a study code.\n"
)

RECORD = {
    "necessary_evidence": {
        "Pathogen": [{"quote": "A longitudinal SARS-CoV-2 study", "section": "Title"}],
        "BiomarkerQuantity": [{"tool_call_id": "reader-0-1"}],
        "AssayType": [{"quote": "Viral load was measured daily by RT-PCR in 40 participants."}],
    },
    "data_access": {"sources": [{
        "status": "verified", "extraction_method": "read_csv",
        "location": {"file": "vl.csv"},
        "columns": {"individual_id": "SubjectID", "time": "Day", "measurement": "Ct"},
        "preview": [["SubjectID", "Day", "Ct"], ["S01", "0", "35.2"], ["S01", "1", "33.0"]],
    }]},
}


@pytest.fixture(autouse=True)
def _ctx():
    paper_context.set_paper(PAPER, RECORD)
    yield
    paper_context.clear()


def test_search_paper_returns_exact_sentences_verbatim():
    out = json.loads(search_paper.invoke({"query": "RT-PCR"}))
    assert out["total"] == 1
    assert out["sentences"][0] == "Viral load was measured daily by RT-PCR in 40 participants."


def test_search_paper_handles_no_match_and_empty_query():
    assert json.loads(search_paper.invoke({"query": "ebola"}))["total"] == 0
    assert "error" in json.loads(search_paper.invoke({"query": "  "}))


def test_get_field_evidence_one_field_and_all():
    one = json.loads(get_field_evidence.invoke({"field": "Pathogen"}))
    assert one["Pathogen"][0]["quote"] == "A longitudinal SARS-CoV-2 study"
    all_ = json.loads(get_field_evidence.invoke({}))
    assert set(all_) == {"Pathogen", "BiomarkerQuantity", "AssayType"}
    assert all_["BiomarkerQuantity"][0]["tool_call_id"] == "reader-0-1"   # citable id, not a quote


def test_get_field_evidence_unknown_field_lists_whats_available():
    out = json.loads(get_field_evidence.invoke({"field": "Nope"}))
    assert "error" in out and "Pathogen" in out["available_fields"]


def test_get_verified_data_source_exposes_mapping_and_preview():
    out = json.loads(get_verified_data_source.invoke({}))
    src = out["sources"][0]
    assert src["column_mapping"] == {"individual_id": "SubjectID", "time": "Day", "measurement": "Ct"}
    assert src["preview"][0] == ["SubjectID", "Day", "Ct"]
    assert src["preview"][1] == ["S01", "0", "35.2"]


def test_tools_report_cleanly_when_no_paper_is_loaded():
    paper_context.clear()
    assert "error" in json.loads(search_paper.invoke({"query": "x"}))
    assert "error" in json.loads(get_field_evidence.invoke({}))
    assert "error" in json.loads(get_verified_data_source.invoke({}))
