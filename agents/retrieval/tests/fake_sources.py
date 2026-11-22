"""Offline fake literature sources and a ready retrieval setup, shared by the tests."""
from pathlib import Path

import pytest

from deps import make_deps
from core import sources

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).parent / "data"
KNOWN_DOI = "10.1000/already.in.kb"
NEW_DOI = "10.1000/new.paper"


def fake_record(doi, title, pmcid=None):
    return {"doi": doi, "title": title, "authors": ["Doe", "Roe", "Poe"], "journal": "J Test",
            "date": "2025-01-01", "is_preprint": False, "pmcid": pmcid, "epmc_id": "MED/1",
            "open_access": True, "pdf_urls": [],
            "abstract": "Household cohorts with daily sampling are rare and valuable for kinetics. "
                        "We measured viral RNA daily in 40 participants for 14 days after enrolment."}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Europe PMC returns one known and one new paper; the new one has PMC XML."""
    records = {KNOWN_DOI: fake_record(KNOWN_DOI, "Old study"),
               NEW_DOI: fake_record(NEW_DOI, "Daily viral load in a synthetic household cohort",
                                    pmcid="PMC0000001")}
    xml = (DATA / "mini_jats.xml").read_bytes().replace(
        b"</body>", b"<sec><title>Discussion</title><p>" + b"Padding sentence. " * 150 + b"</p></sec></body>")
    monkeypatch.setattr(sources, "epmc_search", lambda http, q, n=10: list(records.values()))
    monkeypatch.setattr(sources, "epmc_search_with_count",
                        lambda http, q, n=10: (len(records), list(records.values())))
    monkeypatch.setattr(sources, "epmc_by_doi", lambda http, doi: records.get(sources.normalize_doi(doi)))
    monkeypatch.setattr(sources, "epmc_fulltext_xml", lambda http, pmcid: xml)
    monkeypatch.setattr(sources, "pmc_oai_xml", lambda *a: None)
    monkeypatch.setattr(sources, "pmc_by_title", lambda *a: None)
    monkeypatch.setattr(sources, "openalex_work", lambda http, doi: (None, None))
    monkeypatch.setattr(sources, "preprint_versions", lambda http, doi: [])
    kb = tmp_path / "kb.csv"
    kb.write_text(f"study_id,doi,title,cohort,status\nOld2020,{KNOWN_DOI},Old study,,DIGESTED\n")
    deps = make_deps(ROOT / "domains/opkc.toml", tmp_path / "inbox", kb_index=kb,
                     gold_labels={NEW_DOI: "DE"})
    deps.domain.min_searches = 0
    return deps
