"""Retrieval setup: DOI normalization, known papers and the central KB target."""
from pathlib import Path

from deps import make_deps
from core import sources
from core.kb import KnownPapers, title_similarity

ROOT = Path(__file__).resolve().parents[1]
from fake_sources import KNOWN_DOI, NEW_DOI




def test_normalize_doi():
    assert sources.normalize_doi("https://doi.org/10.1101/2025.02.01.636082v1") == "10.1101/2025.02.01.636082"
    assert sources.normalize_doi("DOI:10.1038/S41591-020-0877-5") == "10.1038/s41591-020-0877-5"
    assert sources.doi_version("10.1101/2025.02.01.636082v2") == "v2"
    assert sources.normalize_doi("10.64898/2026.07.24.26358855v1") == "10.64898/2026.07.24.26358855"
    assert sources.is_rxiv("10.64898/2026.07.24.26358855") and not sources.is_rxiv("10.1038/x")


def test_known_papers(tmp_path):
    kb = tmp_path / "kb.csv"
    kb.write_text("study_id,doi,title,cohort,status\n"
                  f"Doe2025,{KNOWN_DOI},Household viral load kinetics in FICTCOHORT,FICT,DIGESTED\n")
    known = KnownPapers(kb, None, tmp_path)
    assert known.lookup("https://doi.org/" + KNOWN_DOI.upper())["study_id"] == "Doe2025"
    assert known.lookup(NEW_DOI) is None
    assert known.similar_titles("Viral load kinetics in the FICTCOHORT household study")[0]["doi"] == KNOWN_DOI
    assert title_similarity("A B C", "") == 0.0


def test_default_known_papers_use_the_central_target_from_any_directory(tmp_path, monkeypatch):
    import csv
    from KB.opkc import store
    monkeypatch.chdir(tmp_path)
    deps = make_deps(ROOT / 'domains/opkc.toml', tmp_path / 'inbox', verbose=False)
    with store.INDEX_PATH.open() as stream:
        expected = {sources.normalize_doi(row['doi']): row for row in csv.DictReader(stream)}
    actual = {doi: row for doi, row in deps.known.rows.items() if row['where'] == 'kb_index'}
    assert set(actual) == set(expected)
    for doi, row in expected.items():
        assert actual[doi]['study_id'] == row['study_id']
        assert actual[doi]['status'] == 'IN_KB'
    if '10.1038/s41564-022-01105-z' not in expected:
        assert deps.known.lookup('10.1038/s41564-022-01105-z') is None


def test_explicit_empty_target_does_not_inherit_central_coverage(tmp_path):
    kb = tmp_path / 'empty.csv'
    kb.write_text('study_id,doi,title,cohort,status\n')
    deps = make_deps(ROOT / 'domains/opkc.toml', tmp_path / 'inbox', kb_index=kb, verbose=False)
    assert deps.known.lookup('10.1038/s41564-022-01105-z') is None



def test_user_config_applies_download_caps_before_creating_inbox(tmp_path,monkeypatch):
    import json
    import pytest
    config=tmp_path/'config.json'
    config.write_text(json.dumps({'retrieval':{'max_datasets':3,'max_dataset_bytes':12345}}))
    monkeypatch.setenv('LIVINGKB_CONFIG',str(config))
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,status\n')
    deps=make_deps(ROOT/'domains/opkc.toml',tmp_path/'inbox',kb_index=kb)
    assert deps.domain.max_datasets==3 and deps.domain.max_dataset_bytes==12345
    config.write_text('{"retrieval":{"max_datasets":0}}')
    with pytest.raises(ValueError,match='Invalid workflow configuration'):
        make_deps(ROOT/'domains/opkc.toml',tmp_path/'not-created',kb_index=kb)
    assert not (tmp_path/'not-created').exists()
