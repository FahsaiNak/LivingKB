import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest

from core.datasets import discover_data_sources, retrieve_dataset
from core.http import Http
from test_agent import world

REPO = "https://github.com/example/kinetics"
SHA = "a" * 40
RAW = f"https://raw.githubusercontent.com/example/kinetics/{SHA}/data/measurements.csv"
BODY = b"subject,day,viral_load\np1,0,100\np1,1,10\n"


class DatasetHttp:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get_public(self, url, max_bytes):
        self.calls.append(url)
        status, ctype, body = self.responses[url]
        if len(body) > max_bytes:
            raise ValueError("download exceeds byte budget")
        return status, ctype, body


@pytest.fixture
def data_world(tmp_path):
    inbox = tmp_path / "inbox"
    (inbox / "p1").mkdir(parents=True)
    (inbox / "p1/paper.md").write_text(f"# Paper\n## Data availability\nData: {REPO}\n")
    meta = {"doi": "10.1000/test", "file": "p1/paper.md", "supplement_urls": []}
    (inbox / "papers.json").write_text(json.dumps({"p1": meta}))
    responses = {
        "https://api.github.com/repos/example/kinetics": (200, "application/json", b'{"default_branch":"main"}'),
        "https://api.github.com/repos/example/kinetics/commits/main": (200, "application/json", json.dumps({"sha": SHA}).encode()),
        f"https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1": (200, "application/json", json.dumps({
            "tree": [{"type": "blob", "path": "data/measurements.csv", "size": len(BODY)},
                     {"type": "blob", "path": "run.py", "size": 12}], "truncated": False}).encode()),
        RAW: (200, "text/csv", BODY),
        REPO: (200, "text/html", b"<html>Repository landing page</html>")}
    return SimpleNamespace(inbox=inbox, http=DatasetHttp(responses), data_candidates={}, data_sources={},
                           domain=SimpleNamespace(max_datasets=2, max_dataset_bytes=1024))


def discover(world):
    assert REPO in discover_data_sources(world, "p1")["sources"]
    return discover_data_sources(world, "p1", REPO)


def test_repository_to_original_dataset_and_manifest(data_world):
    listing = discover(data_world)
    assert [c["url"] for c in listing["candidates"]] == [RAW]
    rep = retrieve_dataset(data_world, "p1", RAW)
    assert rep["downloaded"]
    assert (data_world.inbox / rep["file"]).read_bytes() == BODY
    manifest = json.loads((data_world.inbox / "p1/datasets.json").read_text())
    assert manifest["datasets"][0]["sha256"] == hashlib.sha256(BODY).hexdigest()
    assert manifest["datasets"][0]["repository_revision"] == SHA
    assert manifest["datasets"][0]["discovered_from"] == REPO
    assert retrieve_dataset(data_world, "p1", RAW)["already_downloaded"]


def test_unlinked_urls_and_landing_pages_are_not_downloads(data_world):
    with pytest.raises(ValueError, match="discovered"):
        retrieve_dataset(data_world, "p1", RAW)
    discover_data_sources(data_world, "p1")
    with pytest.raises(ValueError, match="data file|candidate"):
        retrieve_dataset(data_world, "p1", REPO)
    assert not (data_world.inbox / "p1/datasets.json").exists()


def test_html_disguised_as_csv_rejected(data_world):
    discover(data_world)
    data_world.http.responses[RAW] = (200, "text/csv", b"<!DOCTYPE html><html>Sign in</html>")
    with pytest.raises(ValueError, match="HTML"):
        retrieve_dataset(data_world, "p1", RAW)


def test_missing_file_and_byte_budget_do_not_publish_manifest(data_world):
    discover(data_world)
    data_world.http.responses[RAW] = (404, "text/plain", b"Not found")
    with pytest.raises(ValueError, match="404"):
        retrieve_dataset(data_world, "p1", RAW)
    data_world.http.responses[RAW] = (200, "text/csv", BODY * 100)
    with pytest.raises(ValueError, match="budget"):
        retrieve_dataset(data_world, "p1", RAW)
    assert not (data_world.inbox / "p1/datasets.json").exists()


def test_total_file_budget_is_enforced(data_world):
    discover(data_world)
    data_world.domain.max_datasets = 0
    with pytest.raises(ValueError, match="budget"):
        retrieve_dataset(data_world, "p1", RAW)


@pytest.mark.parametrize("url", ["http://raw.githubusercontent.com/a", "https://127.0.0.1/file.csv",
    "https://169.254.169.254/latest/meta-data", "https://user:secret@github.com/a", "file:///etc/passwd"])
def test_public_fetch_rejects_unsafe_urls(tmp_path, url):
    client = Http(tmp_path)
    with pytest.raises(ValueError):
        client.get_public(url, max_bytes=100)


def test_public_fetch_checks_redirects_and_streams_with_limit(tmp_path, monkeypatch):
    monkeypatch.setattr("core.http.socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("8.8.8.8", 443))])
    def transport(req):
        if req.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "https://127.0.0.1/secret.csv"})
        return httpx.Response(200, content=BODY, headers={"content-type": "text/csv"})
    client = Http(tmp_path)
    client.client = httpx.Client(transport=httpx.MockTransport(transport))
    with pytest.raises(ValueError):
        client.get_public("https://raw.githubusercontent.com/redirect", max_bytes=100)
    with pytest.raises(ValueError, match="budget"):
        client.get_public("https://raw.githubusercontent.com/data.csv", max_bytes=5)


def test_langgraph_delivers_paper_then_downloads_its_linked_data(world, data_world, monkeypatch):
    from agent import run_agent
    from core import sources
    from test_agent import ScriptedModel, NEW_DOI
    world.with_data = True
    world.http.get_public = data_world.http.get_public
    original = sources.epmc_fulltext_xml
    monkeypatch.setattr(sources, "epmc_fulltext_xml", lambda h, p: original(h, p).replace(
        b"https://github.com/example/cohort", REPO.encode()))
    pid = "10_1000_new_paper"
    model = ScriptedModel(steps=[[("retrieve_paper", {"doi": NEW_DOI})],
        [("discover_data_sources", {"paper_id": pid})],
        [("discover_data_sources", {"paper_id": pid, "url": REPO})],
        [("retrieve_dataset", {"paper_id": pid, "url": RAW})]])
    result = run_agent("retrieve paper and data", world, model)
    assert result.output.data_acquisition["source_artifacts_downloaded"] == 1
    assert result.output.data_acquisition["empirical_contents_verified"] is False
    manifest = json.loads((world.inbox / pid / "datasets.json").read_text())
    assert (world.inbox / manifest["datasets"][0]["file"]).read_bytes() == BODY


def test_zenodo_doi_in_paper_resolves_to_record_and_archive(data_world):
    paper = data_world.inbox / "p1/paper.md"
    paper.write_text("# Paper\n## Data availability\nhttps://doi.org/10.5281/zenodo.12345\n")
    record = "https://zenodo.org/records/12345"
    archive = "https://zenodo.org/api/records/12345/files/data.zip/content"
    data_world.http.responses["https://zenodo.org/api/records/12345"] = (200, "application/json", json.dumps({
        "id": 12345, "files": [{"key": "data.zip", "links": {"self": archive}}]}).encode())
    assert record in discover_data_sources(data_world, "p1")["sources"]
    listing = discover_data_sources(data_world, "p1", record)
    assert listing["candidates"][0]["url"] == archive


def test_zenodo_returns_related_repository_and_latest_version(data_world):
    record = "https://zenodo.org/records/12345"
    latest = "https://zenodo.org/records/12345/latest"
    (data_world.inbox / "p1/paper.md").write_text(f"# Study\n## Data availability\n{record}\n")
    data_world.http.responses["https://zenodo.org/api/records/12345"] = (200, "application/json", json.dumps({
        "id": 12345, "files": [], "links": {"latest_html": latest},
        "metadata": {"related_identifiers": [{"identifier": REPO, "scheme": "url"}]}}).encode())
    data_world.http.responses["https://zenodo.org/api/records/12345/versions/latest"] = (
        200, "application/json", b'{"id":12346,"files":[]}')
    discover_data_sources(data_world, "p1")
    links = discover_data_sources(data_world, "p1", record)
    assert {REPO, latest} <= set(links["related_sources"])
    assert discover_data_sources(data_world, "p1", latest)["record_id"] == "12346"


def test_code_only_archive_is_not_marked_as_data_candidate(data_world):
    import io
    import zipfile
    discover(data_world)
    url = RAW.removesuffix('data/measurements.csv') + 'release.zip'
    body = io.BytesIO()
    with zipfile.ZipFile(body, 'w') as z:
        z.writestr('release/README.md', 'Data will be released later.')
        z.writestr('release/analysis.py', 'print("analysis")')
    data_world.data_candidates['p1'][url] = {'url':url, 'filename':'release.zip',
        'discovered_from':REPO, 'repository_revision':SHA}
    data_world.http.responses[url] = (200, 'application/zip', body.getvalue())
    result = retrieve_dataset(data_world, 'p1', url)
    assert result['downloaded']
    assert result['data_candidate'] is False
    assert result['warnings']
