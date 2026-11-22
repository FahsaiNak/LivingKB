"""Data-first graph tests: acquisition decisions cannot be skipped by a model."""
import json
from pathlib import Path

import pytest

from data_graph import run_acquisition
from test_datasets import data_world, RAW, BODY, REPO
from fake_sources import world


def test_known_supplied_paper_acquires_data_without_model_or_survey(data_world):
    report = run_acquisition(data_world, paper_id="p1")
    assert report["data_files_downloaded"] == 1
    assert report["source_traversal_complete"]
    assert (data_world.inbox / report["artifacts"][0]["file"]).read_bytes() == BODY
    assert report["remaining_sources"] == []


def test_old_deposit_does_not_stop_following_latest_and_repository(data_world):
    record = "https://zenodo.org/records/42"
    latest = record + "/latest"
    (data_world.inbox / "p1/paper.md").write_text(f"# Study\n## Data availability\n{record}\n")
    data_world.http.responses["https://zenodo.org/api/records/42"] = (200,"application/json",json.dumps({
        "id":42,"files":[],"links":{"latest_html":latest}}).encode())
    data_world.http.responses["https://zenodo.org/api/records/42/versions/latest"] = (200,"application/json",json.dumps({
        "id":43,"files":[],"metadata":{"related_identifiers":[{"scheme":"url","identifier":REPO}]}}).encode())
    report = run_acquisition(data_world, paper_id="p1")
    assert report["data_files_downloaded"] == 1
    assert record in report["inspected_sources"] and latest in report["inspected_sources"]
    assert REPO in report["inspected_sources"]


def test_one_failed_source_does_not_hide_other_public_data(data_world):
    broken = "https://zenodo.org/records/404"
    (data_world.inbox / "p1/paper.md").write_text(f"# Study\n## Data availability\n{broken}\n{REPO}\n")
    data_world.http.responses["https://zenodo.org/api/records/404"] = (404,"application/json",b'{}')
    report = run_acquisition(data_world, paper_id="p1")
    assert report["data_files_downloaded"] == 1
    assert report["source_errors"]
    assert report["status"] == "partial"


def test_source_budget_is_reported_as_incomplete_not_success(data_world):
    data_world.domain.max_data_sources = 0
    report = run_acquisition(data_world, paper_id="p1")
    assert not report["source_traversal_complete"]
    assert report["remaining_sources"]
    assert report["status"] == "resource_limited"


def test_graph_keeps_original_downloads_and_reports_hashes(data_world):
    report = run_acquisition(data_world, paper_id="p1")
    saved = json.loads((data_world.inbox / "p1/acquisition.json").read_text())
    assert saved == report
    assert report["artifacts"][0]["sha256"]
    assert report["screening_handoff_ready"] is True


def test_desk_can_own_the_run_specific_acquisition_report(data_world):
    report=run_acquisition(data_world,paper_id='p1',write_report=False)
    assert report['artifacts'] and not (data_world.inbox/'p1/acquisition.json').exists()


def test_low_fidelity_text_can_supply_links_without_becoming_screening_handoff(world, monkeypatch):
    from core.acquisition import prepare_paper
    from core import retrieve
    from fake_sources import NEW_DOI
    monkeypatch.setattr(retrieve, 'retrieve', lambda *a, **k:{'delivered':False,'reason':'fidelity failed'})
    pid, ready = prepare_paper(world, doi=NEW_DOI)
    assert not ready
    assert (world.inbox/pid/'source-text.md').exists()
    assert not (world.inbox/'papers.json').exists()
    assert world.acquisition_papers[pid]['screening_handoff_ready'] is False


def test_data_deposit_metadata_can_resolve_when_paper_text_is_unavailable(world, monkeypatch):
    from core.acquisition import prepare_paper
    from core import retrieve,sources
    from fake_sources import NEW_DOI
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k:{'delivered':False,'reason':'no full text'})
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:None)
    monkeypatch.setattr('core.acquisition.find_related_deposits',lambda *a:['https://zenodo.org/records/12345'])
    pid,ready=prepare_paper(world,doi=NEW_DOI)
    assert not ready
    assert world.acquisition_papers[pid]['data_source_urls']==['https://zenodo.org/records/12345']


def test_api_quota_archive_readme_is_followed_to_actual_deposit(data_world):
    import io,zipfile
    data_world.http.responses['https://api.github.com/repos/example/kinetics']=(403,'application/json',b'{}')
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('kinetics-main/README.md','Raw data: https://zenodo.org/records/42')
        z.writestr('kinetics-main/analysis.py','print(1)')
    url='https://codeload.github.com/example/kinetics/zip/main'
    data_world.http.responses[url]=(200,'application/zip',archive.getvalue())
    data_world.http.responses['https://zenodo.org/api/records/42']=(200,'application/json',json.dumps({
        'id':42,'files':[{'key':'raw.csv','links':{'content':RAW}}]}).encode())
    report=run_acquisition(data_world,paper_id='p1')
    assert 'https://zenodo.org/records/42' in report['inspected_sources']
    assert any(a['filename']=='raw.csv' for a in report['artifacts'])


def test_readable_paper_still_checks_exact_doi_deposit_metadata(data_world):
    from urllib.parse import quote
    (data_world.inbox/'p1/paper.md').write_text('# Study\n## Data availability\nData have been deposited.\n')
    query=quote('relatedIdentifiers.relatedIdentifier:"10.1000/test"')
    data_world.http.responses[f'https://api.datacite.org/dois?query={query}&page[size]=100']=(200,'application/json',json.dumps({'data':[{'attributes':{
      'url':REPO,'relatedIdentifiers':[{'relatedIdentifier':'10.1000/test','relationType':'IsSupplementTo'}]}}]}).encode())
    report=run_acquisition(data_world,paper_id='p1')
    assert report['data_files_downloaded']==1
    assert REPO in report['inspected_sources']


def test_readme_direct_file_link_is_downloaded_not_inspected_as_html(data_world):
    from test_datasets import SHA
    readme=f'https://raw.githubusercontent.com/example/kinetics/{SHA}/README.md'
    tree=f'https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1'
    data_world.http.responses[tree]=(200,'application/json',b'{"tree":[{"type":"blob","path":"README.md"}]}')
    external='https://raw.githubusercontent.com/example/deposit/main/raw.csv'
    data_world.http.responses[readme]=(200,'text/plain',f'Data available at {external}'.encode())
    data_world.http.responses[external]=(200,'text/csv',BODY)
    report=run_acquisition(data_world,paper_id='p1')
    assert any(a['source_url']==external for a in report['artifacts'])
    assert external not in report['inspected_sources']


def test_readme_txt_is_documentation_and_its_deposit_is_followed(data_world):
    from test_datasets import SHA
    tree=f'https://api.github.com/repos/example/kinetics/git/trees/{SHA}?recursive=1'
    readme=f'https://raw.githubusercontent.com/example/kinetics/{SHA}/README.txt'
    data_world.http.responses[tree]=(200,'application/json',b'{"tree":[{"type":"blob","path":"README.txt"}]}')
    data_world.http.responses[readme]=(200,'text/plain',b'Data are available at https://zenodo.org/records/42')
    data_world.http.responses['https://zenodo.org/api/records/42']=(200,'application/json',json.dumps({
        'id':42,'files':[{'key':'raw.csv','links':{'content':RAW}}]}).encode())
    report=run_acquisition(data_world,paper_id='p1')
    assert readme in report['inspected_sources']
    assert 'https://zenodo.org/records/42' in report['inspected_sources']
    assert [a['filename'] for a in report['artifacts']]==['raw.csv']


def test_publisher_html_supplies_relative_supplement_and_repository(data_world):
    publisher = 'https://www.nature.com/articles/example'
    supplement = 'https://www.nature.com/articles/data/raw.csv'
    index = data_world.inbox/'papers.json'
    rows = json.loads(index.read_text()); rows['p1']['publisher_url'] = publisher
    index.write_text(json.dumps(rows))
    (data_world.inbox/'p1/paper.md').write_text('# Paper\n## Data availability\nSee publisher website.\n')
    data_world.domain.max_datasets = 3
    data_world.http.responses[publisher] = (200, 'text/html',
        f'<a href="data/raw.csv">Supplement</a><a href="{REPO}">Data repository</a>'.encode())
    data_world.http.responses[supplement] = (200, 'text/csv', BODY)
    report = run_acquisition(data_world, paper_id='p1')
    assert publisher in report['inspected_sources']
    assert REPO in report['inspected_sources']
    assert report['data_files_downloaded'] == 2
    item = next(a for a in report['artifacts'] if a['source_url'] == supplement)
    assert item['discovered_from'] == publisher
