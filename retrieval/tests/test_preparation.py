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
