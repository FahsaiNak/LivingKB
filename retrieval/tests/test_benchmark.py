from pathlib import Path

from core.benchmark import split_corpus, discovery_metrics, compare_artifact


def test_time_split_hides_targets_and_curator_labels():
    rows = [{"doi": "10.1/old", "date": "2023-12-31", "title": "Old", "label": "DIGESTED", "name": "Old2023"},
            {"doi": "10.1/new", "date": "2024-01-01", "title": "Secret title", "label": "DE"},
            {"doi": "10.1/missing", "date": "", "title": "Unknown", "label": "DME"}]
    kb, targets, missing = split_corpus(rows, "2024-01-01")
    assert [r["doi"] for r in kb] == ["10.1/old"]
    assert "label" not in kb[0] and kb[0]["status"] == "KNOWN"
    assert [r["doi"] for r in targets] == ["10.1/new"]
    assert len(missing) == 1


def test_discovery_metrics_separate_stages_and_unjudged_candidates():
    targets = [{"doi": "10.1/a", "label": "DE"}, {"doi": "10.1/b", "label": "DME"}]
    metrics = discovery_metrics(targets, seen={"10.1/a", "10.1/b"}, read={"10.1/a"},
        attempted={"10.1/a"}, delivered={"10.1/a", "10.1/unjudged"})
    assert metrics["all"]["seen"] == 2
    assert metrics["all"]["read"] == 1
    assert metrics["all"]["delivered_recall"] == .5
    assert metrics["confirmed"]["delivered_recall"] == 1
    assert metrics["uncertain"]["delivered_recall"] == 0
    assert metrics["unjudged_delivered"] == ["10.1/unjudged"]
    assert "precision" not in metrics


def test_semantic_table_match_accepts_serialization_and_order_changes(tmp_path):
    expected = tmp_path / "expected.csv"
    actual = tmp_path / "actual.csv"
    expected.write_bytes(b"subject,day,load\r\np1,0,100\r\np1,1,10\r\n")
    actual.write_text('load,subject,day\n"10","p1","1"\n"100","p1","0"\n')
    assert compare_artifact(actual, {"match": "table_rows", "reference_file": "expected.csv"}, tmp_path)["matched"]
    actual.write_text("load,subject,day\n999,p1,0\n")
    assert not compare_artifact(actual, {"match": "table_rows", "reference_file": "expected.csv"}, tmp_path)["matched"]


def test_raw_file_must_match_frozen_hash(tmp_path):
    actual = tmp_path / "data.csv"
    actual.write_bytes(b"a,b\n1,2\n")
    result = compare_artifact(actual, {"match": "sha256", "sha256": "0" * 64})
    assert not result["matched"]
    assert result["reason"] == "hash_mismatch"


def test_reference_raw_file_can_be_verified_inside_downloaded_archive(tmp_path):
    import hashlib
    import zipfile
    archive = tmp_path / "dataset.zip"
    raw = b"a,b\n1,2\n"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("repository-v0.1/data/values.csv", raw)
    expected = {"match": "sha256", "sha256": hashlib.sha256(raw).hexdigest(),
                "archive_member_suffix": "data/values.csv"}
    assert compare_artifact(archive, expected)["matched"]
    expected["archive_member_suffix"] = "wrong.csv"
    assert not compare_artifact(archive, expected)["matched"]


def test_failed_pdf_comparison_does_not_erase_successful_xml_delivery(tmp_path, monkeypatch):
    import evaluate
    from types import SimpleNamespace
    monkeypatch.setattr(evaluate, "dependencies", lambda *a, **k: object())
    monkeypatch.setattr(evaluate, "load_opkc", lambda: [{"doi": "10.1/example", "label": "DE"}])
    def retrieve(deps, doi, route="auto"):
        if route == "pdf":
            raise ImportError("PDF converter unavailable")
        return {"delivered": True, "route": "jats_pmc", "routes_available": ["jats_pmc", "pdf"]}
    monkeypatch.setattr(evaluate.retrieve, "retrieve", retrieve)
    result = evaluate.conversion(SimpleNamespace(limit=None), tmp_path)
    assert result["delivered"] == 1
    assert result["papers"][0]["pdf_comparison"]["delivered"] is False


def test_semantic_table_reference_inside_archive(tmp_path):
    import zipfile
    reference = tmp_path / "reference.csv"
    reference.write_text("id,value\np1,100\n")
    actual = tmp_path / "data.zip"
    with zipfile.ZipFile(actual, "w") as z:
        z.writestr("release/raw.csv", 'value,id\n"100",p1\n')
    expected = {"match": "table_rows", "reference_file": "reference.csv", "archive_member_suffix": "raw.csv"}
    assert compare_artifact(actual, expected, tmp_path)["matched"]


def test_public_acquisition_failures_remain_in_denominator():
    from core.benchmark import acquisition_metrics
    result=acquisition_metrics([
      {'eligibility':'confirmed_public','artifacts':[{'matched':True}]},
      {'eligibility':'confirmed_public','artifacts':[{'matched':False}]},
      {'eligibility':'unresolved','artifacts':[]}])
    assert result['eligible_papers']==2
    assert result['artifact_recall']==.5
    assert result['paper_success_rate']==.5
    assert result['unresolved_papers']==1
    assert not result['all_public_data_acquired']
