import json
from core.preparation import prepare_for_screening
from core import retrieve
from test_agent import world, NEW_DOI


def test_preparation_ignores_novelty_and_keeps_labels_out_of_handoff(world):
    world.known.rows[NEW_DOI] = {'doi':NEW_DOI}
    report=prepare_for_screening(world,NEW_DOI)
    assert report['delivered']
    row=json.loads((world.inbox/'papers.json').read_text())[report['paper_id']]
    assert 'gold_label' not in row
    assert row['content_hash'].startswith('sha256:')


def test_valid_cache_is_checked_and_reused_without_fetch(world,monkeypatch):
    first=prepare_for_screening(world,NEW_DOI)
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k: (_ for _ in ()).throw(AssertionError('must reuse valid cache')))
    second=prepare_for_screening(world,NEW_DOI)
    assert second['delivered'] and second['cached']
    assert second['paper_id']==first['paper_id']


def test_tampered_cache_is_not_published_when_retry_fails(world,monkeypatch):
    first=prepare_for_screening(world,NEW_DOI)
    (world.inbox/first['paper_id']/'paper.md').write_text('# Wrong paper\n')
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k:{'delivered':False,'reason':'no full text','paper_id':first['paper_id']})
    result=prepare_for_screening(world,NEW_DOI)
    assert not result['delivered']
    assert first['paper_id'] not in json.loads((world.inbox/'papers.json').read_text())


def test_cached_metadata_cannot_escape_inbox(world,monkeypatch):
    first=prepare_for_screening(world,NEW_DOI)
    index=world.inbox/'papers.json';rows=json.loads(index.read_text())
    rows[first['paper_id']]['file']='../outside.md';index.write_text(json.dumps(rows))
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k:{'delivered':False,'reason':'unavailable','paper_id':first['paper_id']})
    assert not prepare_for_screening(world,NEW_DOI)['delivered']


def test_json_tool_works_from_screening_without_core_import_collision(world):
    import subprocess,sys
    from pathlib import Path
    prepare_for_screening(world,NEW_DOI)
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([sys.executable,str(root/'retrieval/tool.py'),'prepare','--doi',NEW_DOI,
      '--inbox',str(world.inbox),'--offline'],cwd=root/'screening',capture_output=True,text=True,check=True)
    report=json.loads(result.stdout)
    assert report['delivered'] and report['cached']


PUBLISHER = 'https://www.nature.com/articles/example'


def publisher_page(world, monkeypatch, doi=NEW_DOI):
    monkeypatch.setattr(world.http, 'get_public', lambda url, **kw:
        (200, 'text/html', f'<meta content="{doi}" name="citation_doi">'.encode()))


def test_publisher_url_resolves_doi_and_survives_cached_preparation(world, monkeypatch):
    publisher_page(world, monkeypatch)
    first = prepare_for_screening(world, url=PUBLISHER)
    assert first['delivered'] and first['doi'] == NEW_DOI
    row = json.loads((world.inbox/'papers.json').read_text())[first['paper_id']]
    assert row['publisher_url'] == PUBLISHER
    assert row['source_url'] != PUBLISHER  # actual full-text conversion provenance stays intact
    assert prepare_for_screening(world, NEW_DOI)['cached']


def test_publisher_url_can_enrich_existing_cached_paper(world, monkeypatch):
    first = prepare_for_screening(world, NEW_DOI)
    publisher_page(world, monkeypatch)
    second = prepare_for_screening(world, NEW_DOI, url=PUBLISHER)
    assert second['cached']
    row = json.loads((world.inbox/'papers.json').read_text())[first['paper_id']]
    assert row['publisher_url'] == PUBLISHER
    assert prepare_for_screening(world, NEW_DOI)['cached']


def test_publisher_doi_mismatch_is_rejected(world, monkeypatch):
    import pytest
    publisher_page(world, monkeypatch, doi='10.1000/different')
    with pytest.raises(ValueError, match='DOI.*match'):
        prepare_for_screening(world, NEW_DOI, url=PUBLISHER)
    assert not (world.inbox/'papers.json').exists()


def test_url_only_without_article_doi_fails_explicitly(world, monkeypatch):
    import pytest
    publisher_page(world, monkeypatch, doi='')
    with pytest.raises(ValueError, match='DOI'):
        prepare_for_screening(world, url=PUBLISHER)


def test_private_publisher_url_rejected_before_fetch(world, monkeypatch):
    import pytest
    monkeypatch.setattr(world.http, 'get_public', lambda *a, **kw: pytest.fail('must not fetch'))
    with pytest.raises(ValueError):
        prepare_for_screening(world, NEW_DOI, url='https://127.0.0.1/paper')


def test_json_tool_accepts_url_and_reuses_validated_handoff(world):
    import gzip
    import subprocess
    import sys
    from pathlib import Path
    prepare_for_screening(world, NEW_DOI)
    world.http.cache_dir = world.inbox.parent/'cache'
    path = world.http._path('public:' + PUBLISHER)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps({'status':200, 'content_type':'text/html'}).encode()
        + b'\n' + f'<meta name="citation_doi" content="{NEW_DOI}">'.encode()))
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([sys.executable, str(root/'retrieval/tool.py'), 'prepare', '--url', PUBLISHER,
        '--inbox', str(world.inbox), '--cache-dir', str(world.http.cache_dir), '--offline'],
        cwd=root/'screening', capture_output=True, text=True, check=True)
    report = json.loads(result.stdout)
    assert report['delivered'] and report['cached'] and report['doi'] == NEW_DOI
