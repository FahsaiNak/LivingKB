import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'agents' / 'retrieval'))
from KB.opkc import desk_layout  # noqa: E402
from core import validate  # noqa: E402
from core.preparation import _cached  # noqa: E402
from scripts import migrate_desk_layout as migrate  # noqa: E402

DONE_DOI, OPEN_DOI, CHAP_DOI = '10.1000/done', '10.1000/open', '10.1000/chap'
DONE, OPEN, CHAP = (desk_layout.paper_id_for(d) for d in (DONE_DOI, OPEN_DOI, CHAP_DOI))
PDF = {k: b'%PDF-1.4\n' + k.encode() + b'\n%%EOF\n' for k in ('accepted', 'rejected', 'unused', 'chapter', 'drop0', 'drop1')}
SHA = {k: hashlib.sha256(v).hexdigest() for k, v in PDF.items()}
BOOK_SHA = hashlib.sha256(b'whole book').hexdigest()
PAGES = [3, 4]


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2) + '\n')


def markdown(title):
    return ('# ' + title + '\n\n## Abstract\nHousehold cohorts with daily sampling are rare and valuable for '
            'kinetics. We measured viral RNA daily in 40 participants for 14 days after enrolment.\n\n'
            '## Results\n' + 'Results sentence. ' * 160 + '\n')


def human_paper(inbox, papers, pid, doi, title, sha, extracted_from=None):
    text = markdown(title)
    issues, fid = validate.check_markdown(text, 0)
    submission = {'provided_by': 'Rachel', 'provided_at': '2026-11-01T00:00:00Z', 'declared_version': 'published',
                  'filename': f'{pid}.pdf', 'source_hash': 'sha256:' + sha, 'validation_issues': [],
                  'source_pdf': f'human_submissions/{sha}/source.pdf'}
    if extracted_from:
        submission['extracted_from'] = extracted_from
    meta = {'paper_id': pid, 'doi': doi, 'title': title, 'is_preprint': False, 'version': 'published',
            'paper_md': 'paper.md', 'source_url': 'urn:sha256:' + sha, 'retrieved_at': '2026-11-01T00:00:00Z',
            'content_hash': 'sha256:' + hashlib.sha256(text.encode()).hexdigest(), 'supplement_urls': [],
            'authors': [], 'published_date': '',
            'retrieval': {'route': 'human_pdf', 'fidelity': fid, 'warnings': [],
                          'human_submission': submission, 'reference_dois': []}}
    assert not validate.check_meta(meta)
    put(inbox / pid / 'paper.md', text)
    put(inbox / pid / f'{pid}.meta.json', meta)
    papers[pid] = {**meta, 'file': f'{pid}/paper.md', 'meta': f'{pid}/{pid}.meta.json'}
    return submission


def entry(doi, title):
    return {'doi': doi, 'status': 'screened', 'preparation': {'doi': doi, 'paper_id': desk_layout.paper_id_for(doi),
            'requested_doi': doi}, 'record': {'paper': {'title': title}}, 'data_acquisition': None, 'error': None}


def build(root):
    desk = root / 'desk'
    inbox = desk / 'inbox'
    reqs = inbox / 'full_text_requests'
    papers = {}
    accepted = human_paper(inbox, papers, DONE, DONE_DOI, 'Done paper', SHA['accepted'])
    extracted = {'method': 'printed_page_numbers', 'source_hash': 'sha256:' + BOOK_SHA, 'pdf_pages': PAGES}
    chapter = human_paper(inbox, papers, CHAP, CHAP_DOI, 'Chapter paper', SHA['chapter'], extracted)
    put(inbox / 'papers.json', papers)
    put(reqs / f'{DONE}.json', {'requested_doi': DONE_DOI, 'doi': DONE_DOI, 'title': 'Done paper',
        'status': 'resolved', 'last_submission': accepted,
        'prepared': {'paper_id': DONE, 'human_request_file': str(reqs / f'{DONE}.json')}})
    put(reqs / f'{CHAP}.json', {'requested_doi': CHAP_DOI, 'doi': CHAP_DOI, 'title': 'Chapter paper',
        'status': 'resolved', 'last_submission': chapter, 'prepared': {'paper_id': CHAP}})
    put(reqs / f'{OPEN}.json', {'requested_doi': OPEN_DOI, 'doi': OPEN_DOI, 'title': 'Open paper',
        'status': 'awaiting_full_text', 'last_submission': {
            'source_hash': 'sha256:' + SHA['rejected'],
            'source_pdf': f"human_submissions/{SHA['rejected']}/source.pdf"}})
    put(reqs / 'pdfs' / 'README.txt', 'old drop folder')
    put(reqs / 'pdfs' / '000.pdf', PDF['drop0'])
    put(reqs / 'pdfs' / '001.pdf', PDF['drop1'])
    for key in ('accepted', 'rejected', 'unused', 'chapter'):
        put(inbox / 'human_submissions' / SHA[key] / 'source.pdf', PDF[key])
    put(inbox / 'human_submissions' / 'chapters' / f'{BOOK_SHA[:16]}_p3-4.pdf', PDF['chapter'])
    put(desk / 'upload' / '.gitkeep', '')
    for doi in (DONE_DOI, OPEN_DOI, CHAP_DOI):
        put(desk / 'queue' / f'{desk_layout.paper_id_for(doi)}.json', {'doi': doi, 'title': doi})
    order = root / 'opkc_desk.json'
    put(order, {'schema_version': '1.0', 'papers': [{'doi': DONE_DOI, 'title': 'Done paper'},
                                                     {'doi': OPEN_DOI, 'title': 'Open paper'}]})
    run = desk / 'runs' / 'r1'
    rows = [entry(DONE_DOI, 'Done paper'), entry(OPEN_DOI, 'Open paper')]
    for i, row in enumerate(rows):
        put(run / f'{i:03d}.json', row)
    put(run / 'summary.json', rows)
    put(run / 'run_configuration.json', {'screening': {}})
    put(run / 'human_tasks.md', '# Human tasks: r1\n\n## Contents\n\n'
        '- [000 · Done paper](#000--done-paper): curator review\n\n---\n\n'
        '## 000 · Done paper\n\npaper `10_1000_done` · entry `000.json`\n\n- [x] Decide the label\n')
    put(run / 'recovery_tasks.md', '# Recovery tasks: r1\n\n## 001 · Open paper\n\n- [ ] Retry\n')
    put(run / 'action_queue.txt', 'READY: (none)\n')
    put(run / 'paper_status_index.json', {DONE_DOI: {
        'paper_id': DONE, 'record_path': '000.json', 'file_path': '/scratch/x/runs/r1/000.json',
        'processing_status': 'screened'}})
    put(run / 'data' / DONE / 'x.csv', 'a,b\n')
    put(desk / 'runs' / 'legacy' / 'p1.json', {'paper_id': 'p1'})
    put(desk / 'runs' / 'legacy' / 'paper_status_index.json', {'k': {'record_path': 'p1.json'}})
    return desk, order


@pytest.fixture
def fixture_desk(tmp_path, monkeypatch):
    monkeypatch.setattr(migrate, 'run_desk_processes', lambda: '')
    return build(tmp_path)


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file()}


def run(desk, order, *flags):
    return migrate.main(['--desk', str(desk), '--desk-order', str(order), *flags])


def action_lines(out):
    return [l for l in out.splitlines() if l.split(' ')[0] in {'MOVE', 'REWRITE', 'REMOVE', 'RMDIR'}]


def test_dry_run_changes_nothing(fixture_desk, capsys):
    desk, order = fixture_desk
    before = snapshot(desk)
    assert run(desk, order) == 0
    assert snapshot(desk) == before
    out = capsys.readouterr().out
    assert 'MOVE ' in out and 'REWRITE ' in out and '--apply' in out


def test_apply_produces_target_layout(fixture_desk, capsys):
    desk, order = fixture_desk
    assert run(desk, order, '--apply') == 0
    up = desk / 'uploads'
    assert (up / 'open' / f'{OPEN}.json').exists() and (up / 'done' / f'{DONE}.json').exists()
    assert (up / 'done' / f'{DONE}.pdf').read_bytes() == PDF['drop0']
    assert (up / f'{OPEN}.pdf').read_bytes() == PDF['drop1']
    assert (up / 'rejected' / f"{OPEN}-{SHA['rejected'][:16]}.pdf").read_bytes() == PDF['rejected']
    assert (up / 'rejected' / f"{SHA['unused'][:16]}.pdf").read_bytes() == PDF['unused']
    for old in ('inbox/human_submissions', 'inbox/full_text_requests', 'upload'):
        assert not (desk / old).exists()
    inbox = desk / 'inbox'
    papers = json.loads((inbox / 'papers.json').read_text())
    new_rel = desk_layout.human_pdf_rel(DONE, SHA['accepted'])
    meta = json.loads((inbox / DONE / f'{DONE}.meta.json').read_text())
    assert papers[DONE]['retrieval']['human_submission']['source_pdf'] == new_rel
    assert meta['retrieval']['human_submission']['source_pdf'] == new_rel
    assert (inbox / new_rel).read_bytes() == PDF['accepted']
    chap_rel = desk_layout.human_pdf_rel(CHAP, SHA['chapter'], PAGES)
    assert (inbox / chap_rel).read_bytes() == PDF['chapter']
    done_req = json.loads((up / 'done' / f'{DONE}.json').read_text())
    assert done_req['last_submission']['source_pdf'] == new_rel
    assert done_req['prepared']['human_request_file'] == str((up / 'done' / f'{DONE}.json').resolve())
    open_req = json.loads((up / 'open' / f'{OPEN}.json').read_text())
    assert open_req['last_submission']['source_pdf'] == f"uploads/rejected/{OPEN}-{SHA['rejected'][:16]}.pdf"
    assert (up / 'done' / f'{DONE}.json').read_text().endswith('}\n')

    run_dir = desk / 'runs' / 'r1'
    assert (run_dir / f'{DONE}.json').exists() and (run_dir / f'{OPEN}.json').exists()
    assert not list(run_dir.glob('[0-9][0-9][0-9].json'))
    reports = run_dir / 'reports'
    for name in ('summary.json', 'run_configuration.json', 'action_queue.txt', 'recovery_tasks.md'):
        assert (reports / name).exists() and not (run_dir / name).exists()
    assert [r['paper_id'] for r in json.loads((reports / 'summary.json').read_text())] == [DONE, OPEN]
    tasks = (reports / 'human_tasks.md').read_text()
    assert '- [x] Decide the label' in tasks and f'## {DONE} · Done paper' in tasks
    assert f'- [{DONE} · Done paper](#{DONE}--done-paper)' in tasks and f'entry `{DONE}.json`' in tasks
    assert f'## {OPEN} · Open paper' in (reports / 'recovery_tasks.md').read_text()
    index = json.loads((reports / 'paper_status_index.json').read_text())[DONE_DOI]
    assert index['record_path'] == f'{DONE}.json' and index['file_path'] == f'/scratch/x/runs/r1/{DONE}.json'
    assert (run_dir / 'data' / DONE / 'x.csv').exists()
    assert (desk / 'status.csv').exists()


def test_human_pdf_cache_check_passes_after_migration(fixture_desk, capsys):
    desk, order = fixture_desk
    assert run(desk, order, '--apply') == 0
    inbox = desk / 'inbox'
    papers = json.loads((inbox / 'papers.json').read_text())
    for pid in (DONE, CHAP):
        _cached(inbox, pid, papers[pid], papers[pid]['doi'])


def test_verification_failure_exits_nonzero(fixture_desk, capsys):
    desk, order = fixture_desk
    (desk / 'inbox' / DONE / 'paper.md').write_text('tampered')   # passes the planned check, fails _cached
    assert run(desk, order, '--apply') != 0
    assert f'VERIFY FAIL {DONE}' in capsys.readouterr().out


def test_apply_refuses_when_planned_check_fails(fixture_desk, capsys):
    desk, order = fixture_desk
    inbox = desk / 'inbox'
    papers = json.loads((inbox / 'papers.json').read_text())
    human_paper(inbox, papers, '10_1000_twin', '10.1000/twin', 'Twin paper', SHA['accepted'])   # shares a sha
    put(inbox / 'papers.json', papers)
    before = snapshot(desk)
    assert run(desk, order, '--apply') != 0
    assert snapshot(desk) == before
    out = capsys.readouterr().out
    assert 'CHECK FAIL 10_1000_twin' in out and 'REFUSE' in out


def test_refuses_summary_out_of_entry_order(fixture_desk, capsys):
    desk, order = fixture_desk
    summary = desk / 'runs' / 'r1' / 'summary.json'
    put(summary, list(reversed(json.loads(summary.read_text()))))
    before = snapshot(desk)
    assert run(desk, order, '--apply') != 0
    assert snapshot(desk) == before
    assert 'REFUSE runs/r1: summary.json row 0' in capsys.readouterr().out


def test_refuses_pending_approval_in_nested_outputs_index(fixture_desk, capsys):
    desk, order = fixture_desk
    put(desk / 'runs' / 'r1' / 'outputs' / 'paper_status_index.json', {DONE_DOI: {
        'record_path': '000.json', 'processing_status': 'kb_review_pending'}})
    before = snapshot(desk)
    assert run(desk, order, '--apply') != 0
    assert snapshot(desk) == before
    assert 'kb_review_pending' in capsys.readouterr().out


def test_migration_idempotent_and_half_migrated(fixture_desk, tmp_path, capsys):
    desk, order = fixture_desk
    assert run(desk, order, '--apply') == 0
    capsys.readouterr()
    assert run(desk, order, '--apply') == 0
    out = capsys.readouterr().out
    assert action_lines(out) == [] and 'SKIP' in out

    # Cluster after `git pull`: tracked requests, meta and papers.json are migrated; untracked PDFs are not.
    cluster, cluster_order = build(tmp_path / 'cluster')
    (cluster / 'inbox' / 'full_text_requests' / 'pdfs' / 'README.txt').unlink()
    for old in (cluster / 'inbox' / 'full_text_requests').glob('*.json'):
        old.unlink()
    (cluster / 'upload' / '.gitkeep').unlink()
    tracked = [p.relative_to(desk) for p in (desk / 'uploads').rglob('*.json')]
    tracked += [Path('inbox/papers.json')] + [p.relative_to(desk) for p in (desk / 'inbox').glob('*/*.meta.json')]
    for rel in tracked:
        put(cluster / rel, (desk / rel).read_bytes())
    assert run(cluster, cluster_order, '--apply') == 0
    out = capsys.readouterr().out
    assert 'MOVE ' in out and not (cluster / 'inbox' / 'human_submissions').exists()
    inbox = cluster / 'inbox'
    papers = json.loads((inbox / 'papers.json').read_text())
    for pid in (DONE, CHAP):
        _cached(inbox, pid, papers[pid], papers[pid]['doi'])
    assert (cluster / 'uploads' / 'rejected' / f"{OPEN}-{SHA['rejected'][:16]}.pdf").exists()
    assert (cluster / 'uploads' / 'done' / f'{DONE}.pdf').exists()


def test_refuses_pending_approval(fixture_desk, capsys):
    desk, order = fixture_desk
    index = desk / 'runs' / 'r1' / 'paper_status_index.json'
    data = json.loads(index.read_text())
    data[DONE_DOI]['processing_status'] = 'kb_review_pending'
    put(index, data)
    before = snapshot(desk)
    assert run(desk, order, '--apply') != 0
    assert snapshot(desk) == before
    assert 'REFUSE' in capsys.readouterr().out


def test_refuses_id_collision(fixture_desk, capsys):
    desk, order = fixture_desk
    put(desk / 'runs' / 'r1' / '001.json', entry(DONE_DOI, 'Done again'))
    before = snapshot(desk)
    assert run(desk, order, '--apply') != 0
    assert snapshot(desk) == before
    assert 'REFUSE' in capsys.readouterr().out


def test_refuses_while_run_desk_is_running(fixture_desk, monkeypatch, capsys):
    desk, order = fixture_desk
    monkeypatch.setattr(migrate, 'run_desk_processes', lambda: '4242 python run_desk.py')
    before = snapshot(desk)
    assert run(desk, order, '--apply') != 0
    assert snapshot(desk) == before
    assert 'REFUSE' in capsys.readouterr().out


def test_legacy_run_untouched(fixture_desk, capsys):
    desk, order = fixture_desk
    legacy = desk / 'runs' / 'legacy'
    before = snapshot(legacy)
    assert run(desk, order, '--apply') == 0
    assert snapshot(legacy) == before and not (legacy / 'reports').exists()
