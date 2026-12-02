"""Cross-source corpus reference (retrieval + screening JSON/CSV) used by the agent.

Builds a tiny reference folder and points OPKC_CORPUS_DIR at it, so the test does not
depend on the sibling retrieval project being present.
"""
import json

import pytest

from agent import corpus


@pytest.fixture
def corpus_dir(tmp_path, monkeypatch):
    d = tmp_path / "ref"
    d.mkdir()
    (d / "kb_index.csv").write_text(
        "study_id,doi,title,cohort,status,date,pathogen,tags\n"
        "Doe2022,10.1/digested,A digested study,,DIGESTED,2022-01-01,SARS2,\n"
        "Roe2023,10.2/open,An open-data study,,DE,2023-01-01,Influenza,\n")
    (d / "data_manifest.json").write_text(json.dumps({"cases": [
        {"doi": "10.1/digested", "reference_status": "verified",
         "expected_repository": "https://zenodo.org/records/123",
         "artifacts": [{"filename": "vl.csv", "sha256": "abc123"}]}]}))
    (d / "corpus.json").write_text(json.dumps({"papers": [
        {"doi": "10.3/titleonly", "title": "Title only paper"}]}))
    monkeypatch.setenv("OPKC_CORPUS_DIR", str(d))
    corpus._load.cache_clear()
    yield d
    corpus._load.cache_clear()


def test_lookup_reports_digested_paper_as_already_in_kb(corpus_dir):
    info = corpus.lookup("10.1/digested")
    assert info["known"] and info["already_in_kb"]
    assert info["corpus_status"] == "DIGESTED"
    assert info["study_id"] == "Doe2022"
    assert info["expected_repository"] == "https://zenodo.org/records/123"
    assert info["verified_artifacts"][0]["sha256"] == "abc123"


def test_lookup_open_data_paper_is_known_but_not_in_kb(corpus_dir):
    info = corpus.lookup("10.2/open")
    assert info["known"] and not info["already_in_kb"]
    assert info["corpus_status"] == "DE" and info["study_id"] == "Roe2023"


def test_lookup_normalises_doi_form(corpus_dir):
    assert corpus.lookup("https://doi.org/10.1/DIGESTED")["study_id"] == "Doe2022"


def test_lookup_unknown_doi_is_safe(corpus_dir):
    assert corpus.lookup("10.9/missing") == {"doi": "10.9/missing", "known": False}


def test_recommendation_note_steers_to_no_action_not_a_no_op_revise(corpus_dir):
    note = corpus.recommendation_note("10.1/digested")
    assert "ALREADY represented" in note and "Doe2022" in note
    assert "Do NOT recruit" in note and "Default to no_action" in note
    assert "DIFFERS" in note                      # revise only when the value actually differs


def test_missing_corpus_dir_degrades_to_unknown(monkeypatch):
    monkeypatch.setenv("OPKC_CORPUS_DIR", "/no/such/dir")
    corpus._load.cache_clear()
    assert corpus.lookup("10.1/digested") == {"doi": "10.1/digested", "known": False}
    corpus._load.cache_clear()


def test_validate_rejects_recruiting_a_paper_the_corpus_has(corpus_dir, kb):
    """A recruit of a DOI the corpus marks DIGESTED is rejected and steered to no_action."""
    from types import SimpleNamespace as NS
    from agent import checks
    ev = NS(evidence_id="e1", claim="c", quote="Viral load was measured daily by RT-PCR in 40 participants.",
            tool_call_id=None)
    change = NS(field="Load", old_value=None, new_value="1", evidence_ids=["e1"])
    proposal = NS(action="recruit", evidence=[ev], changes=[change], target_rows=[],
                  source_doi="10.1/digested", study_id=None)
    record = {"label": {"status": "DE"}, "paper": {"doi": "10.1/digested"}}
    from conftest import PAPER
    errors, _ = checks.validate(proposal, PAPER, record)
    assert any("already represented" in e and "Doe2022" in e and "no_action" in e for e in errors)


def test_lookup_corpus_tool_uses_the_paper_under_review(corpus_dir):
    import json as _json
    from agent.tools import lookup_corpus
    out = _json.loads(lookup_corpus.invoke({"state": {
        "screening": {"paper": {"doi": "10.1/digested"}}}}))
    assert out["already_in_kb"] and out["study_id"] == "Doe2022"


def test_target_presence_does_not_claim_complete_source_coverage(corpus_dir):
    (corpus_dir / 'kb_index.csv').write_text(
        'study_id,doi,title,cohort,status\nA,10.1000/partial,,,IN_KB\n')
    corpus._load.cache_clear()
    note = corpus.recommendation_note('10.1000/partial')
    assert 'Inspect actual rows' in note and 'complete source coverage' in note
    assert 'Do NOT recruit' not in note
