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
    responses = {"https://doi.org/10.1000/test":(200,"text/html",b"<html>No additional links</html>"),
        "https://api.github.com/repos/example/kinetics": (200, "application/json", b'{"default_branch":"main"}'),
        "https://api.github.com/repos/example/kinetics/commits/main": (200, "application/json", json.dumps({"sha": SHA}).encode()),
        f"https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1": (200, "application/json", json.dumps({
            "tree": [{"type": "blob", "path": "data/measurements.csv", "size": len(BODY)},
                     {"type": "blob", "path": "run.py", "size": 12}], "truncated": False}).encode()),
        RAW: (200, "text/csv", BODY),
        REPO: (200, "text/html", b"<html>Repository landing page</html>")}
    from urllib.parse import quote
    query=quote('relatedIdentifiers.relatedIdentifier:"10.1000/test"')
    responses[f'https://api.datacite.org/dois?query={query}&page[size]=100']=(200,'application/json',b'{"data":[]}')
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


def test_zenodo_alternate_doi_url_and_git_suffix(data_world):
    (data_world.inbox / 'p1/paper.md').write_text('# Study\n## Data availability\nhttps://zenodo.org/doi/10.5281/zenodo.12345\nhttps://github.com/example/kinetics.git\n')
    data_world.http.responses['https://zenodo.org/api/records/12345']=(200,'application/json',b'{"id":12345,"files":[]}')
    links=discover_data_sources(data_world,'p1')
    assert 'https://zenodo.org/records/12345' in links['sources']
    assert discover_data_sources(data_world,'p1','https://github.com/example/kinetics.git')['candidates']


def test_github_pages_site_yields_linked_repository(data_world):
    site='https://example.github.io/kinetics/'
    (data_world.inbox/'p1/paper.md').write_text(f'# Paper\n## Data availability\n{site}\n')
    data_world.http.responses[site]=(200,'text/html',f'<a href="{REPO}/tree/main">Download raw data</a>'.encode())
    links=discover_data_sources(data_world,'p1')
    assert site in links['sources']
    assert REPO+'/tree/main' in discover_data_sources(data_world,'p1',site)['related_sources']


def test_repository_readme_links_are_traversable(data_world):
    tree_url=f'https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1'
    tree=json.loads(data_world.http.responses[tree_url][2]);tree['tree'].append({'type':'blob','path':'README.md'})
    data_world.http.responses[tree_url]=(200,'application/json',json.dumps(tree).encode())
    readme=f'https://raw.githubusercontent.com/example/kinetics/{SHA}/README.md'
    data_world.http.responses[readme]=(200,'text/plain',b'Data are deposited at https://zenodo.org/records/12345.')
    discover_data_sources(data_world,'p1')
    assert readme in discover_data_sources(data_world,'p1',REPO)['related_sources']
    assert 'https://zenodo.org/records/12345' in discover_data_sources(data_world,'p1',readme)['related_sources']


def test_source_pages_do_not_crawl_github_navigation_or_html_previews(data_world):
    site='https://example.github.io/data/'
    (data_world.inbox/'p1/paper.md').write_text(f'# Study\n## Data availability\n{site}\n')
    data_world.http.responses[site]=(200,'text/html',f'''<a href="https://github.com">GitHub</a>
      <a href="https://github.com/someuser">Author</a>
      <a href="https://htmlpreview.github.io/?https://github.com/user/repo/blob/main/index.html">Preview code</a>
      <a href="{REPO}">Data repository</a>'''.encode())
    discover_data_sources(data_world,'p1')
    assert discover_data_sources(data_world,'p1',site)['related_sources']==[REPO]


def test_repository_data_files_are_not_crowded_out_by_plot_pdfs(data_world):
    tree_url=f'https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1'
    tree=json.loads(data_world.http.responses[tree_url][2]);tree['tree'] += [
        {'type':'blob','path':f'figures/posterior_{i}.pdf'} for i in range(70)]
    data_world.http.responses[tree_url]=(200,'application/json',json.dumps(tree).encode())
    discover_data_sources(data_world,'p1')
    listing=discover_data_sources(data_world,'p1',REPO)
    assert [c['filename'] for c in listing['candidates']]==['measurements.csv']
    assert not listing['truncated']


def test_github_api_quota_falls_back_to_public_archive(data_world):
    data_world.http.responses['https://api.github.com/repos/example/kinetics']=(403,'application/json',b'{}')
    listing=discover(data_world)
    assert listing['listing_fallback']=='codeload'
    assert listing['candidates'][0]['url']=='https://codeload.github.com/example/kinetics/zip/main'


def test_single_column_csv_preserves_original_bytes(data_world):
    discover(data_world)
    body=b'viral_load\n100\n10\n'
    data_world.http.responses[RAW]=(200,'text/csv',body)
    result=retrieve_dataset(data_world,'p1',RAW)
    assert (data_world.inbox/result['file']).read_bytes()==body


def test_pmc_html_download_uses_exact_file_in_official_cloud_metadata(data_world):
    url='https://pmc.ncbi.nlm.nih.gov/articles/PMC123/bin/raw.xlsx'
    listing='https://pmc-oa-opendata.s3.amazonaws.com/?list-type=2&prefix=PMC123.&delimiter=/'
    meta='https://pmc-oa-opendata.s3.amazonaws.com/PMC123.2/PMC123.2.json'
    cloud='https://pmc-oa-opendata.s3.amazonaws.com/PMC123.2/raw.xlsx?md5=abc'
    import io,zipfile
    content=io.BytesIO()
    with zipfile.ZipFile(content,'w') as z:z.writestr('[Content_Types].xml','<Types/>')
    data_world.data_candidates['p1']={url:{'url':url,'filename':'raw.xlsx','discovered_from':url,'repository_revision':None}}
    data_world.http.responses.update({url:(200,'text/html',b'<html>Download page</html>'),
      listing:(200,'application/xml',b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><CommonPrefixes><Prefix>PMC123.2/</Prefix></CommonPrefixes></ListBucketResult>'),
      meta:(200,'application/json',json.dumps({'doi':'10.1000/test','media_urls':['s3://pmc-oa-opendata/PMC123.2/raw.xlsx?md5=abc']}).encode()),
      cloud:(200,'application/octet-stream',content.getvalue())})
    result=retrieve_dataset(data_world,'p1',url)
    assert result['download_url']==cloud
    assert result['source_url']==url
    assert (data_world.inbox/result['file']).read_bytes()==content.getvalue()


def test_codeload_unknown_default_branch_tries_master_after_main_404(data_world):
    import io,zipfile
    data_world.http.responses['https://api.github.com/repos/example/kinetics']=(403,'application/json',b'{}')
    listing=discover(data_world)
    main=listing['candidates'][0]['url']
    master=main.removesuffix('/main')+'/master'
    content=io.BytesIO()
    with zipfile.ZipFile(content,'w') as z:z.writestr('kinetics-master/data/raw.csv',BODY)
    data_world.http.responses[main]=(404,'text/plain',b'Not found')
    data_world.http.responses[master]=(200,'application/zip',content.getvalue())
    result=retrieve_dataset(data_world,'p1',main)
    assert result['download_url']==master
    assert result['repository_revision']=='master'


def test_github_blob_paper_link_resolves_original_file_bytes(data_world):
    blob=f'https://github.com/example/kinetics/blob/{SHA}/data/measurements.csv'
    (data_world.inbox/'p1/paper.md').write_text(f'# Study\n## Data availability\n{blob}\n')
    links=discover_data_sources(data_world,'p1')
    assert RAW in links['sources']
    result=retrieve_dataset(data_world,'p1',RAW)
    assert (data_world.inbox/result['file']).read_bytes()==BODY


def test_caltech_legacy_page_exposes_api_content_downloads(data_world):
    site='https://data.caltech.edu/records/1942'
    file='https://data.caltech.edu/api/records/abcd-12345/files/raw.csv/content'
    (data_world.inbox/'p1/paper.md').write_text(f'# Study\n## Data availability\n{site}\n')
    data_world.http.responses['https://data.caltech.edu/api/records/1942']=(404,'application/json',b'{}')
    data_world.http.responses[site]=(200,'text/html',f'<a href="{file}">Raw measurements</a>'.encode())
    discover_data_sources(data_world,'p1')
    listing=discover_data_sources(data_world,'p1',site)
    assert listing['candidates'][0]['url']==file
    assert listing['candidates'][0]['filename']=='raw.csv'


def test_raw_data_directories_take_priority_over_simulation_output_budget(data_world):
    tree=f'https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1'
    data_world.domain.max_data_candidates=2
    entries=[{'type':'blob','path':f'1_model/simulation_outputs/simulation_{i}.csv'} for i in range(20)]
    entries.append({'type':'blob','path':'3_analysis/data/observations.csv'})
    data_world.http.responses[tree]=(200,'application/json',json.dumps({'tree':entries}).encode())
    listing=discover(data_world)
    assert listing['candidates'][0]['filename']=='observations.csv'
    assert listing['truncated']


def test_public_fetch_follows_nature_article_identity_redirect(tmp_path, monkeypatch):
    article = 'https://www.nature.com/articles/s41467-023-41941-z'
    transit = 'https://idp.nature.com/transit'
    import core.http as net
    monkeypatch.setattr(net.socket, 'getaddrinfo', lambda *a, **kw:
        [(2, 1, 6, '', ('93.184.216.34', 443))])
    visited = []
    def respond(request):
        visited.append(str(request.url))
        if str(request.url) == article and len(visited) == 1:
            return httpx.Response(303, headers={'location':transit})
        if str(request.url) == transit:
            return httpx.Response(302, headers={'location':article})
        return httpx.Response(200, headers={'content-type':'text/html'}, content=b'<html>Article content</html>')
    client = Http(tmp_path/'cache')
    client.client = httpx.Client(transport=httpx.MockTransport(respond))
    assert client.get_public(article, max_bytes=100)[2] == b'<html>Article content</html>'
    assert visited == [article, transit, article]


def test_unsupported_html_file_link_does_not_hide_supported_supplement(data_world):
    publisher = 'https://www.nature.com/articles/paper'
    source = 'https://static-content.springer.com/esm/raw.csv'
    index = data_world.inbox/'papers.json'
    rows = json.loads(index.read_text()); rows['p1']['supplement_urls'] = [publisher]
    index.write_text(json.dumps(rows))
    data_world.http.responses[publisher] = (200, 'text/html',
        f'<a href="https://unsupported.example/raw.csv">Other</a><a href="{source}">Data</a>'.encode())
    discover_data_sources(data_world, 'p1')
    listing = discover_data_sources(data_world, 'p1', publisher)
    assert [c['url'] for c in listing['candidates']] == [source]
    assert listing['source_errors'][0]['url'] == 'https://unsupported.example/raw.csv'
def test_public_fetch_upgrades_publisher_redirect_without_sending_http(tmp_path, monkeypatch):
    import httpx
    from core.http import Http
    monkeypatch.setattr('core.http.socket.getaddrinfo', lambda *a, **kw:
        [(2, 1, 6, '', ('8.8.8.8', 443))])
    requests = []
    def respond(request):
        requests.append(str(request.url))
        if request.url.host == 'doi.org':
            return httpx.Response(302, headers={'location': 'http://www.jstatsoft.org/article'})
        return httpx.Response(200, content=b'Publisher content')
    client = Http(tmp_path)
    client.client = httpx.Client(transport=httpx.MockTransport(respond))
    assert client.get_public('https://doi.org/10.18637/example')[2] == b'Publisher content'
    assert requests == ['https://doi.org/10.18637/example', 'https://www.jstatsoft.org/article']
