import json
import stat
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from scripts.desk_status import build_status, write_status  # noqa: E402


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)


def make_desk(tmp_path):
    desk = tmp_path / 'desk'
    put(desk / 'opkc_papers.json', {'schema_version':'1.0','papers':[
        {'doi':doi,'title':title} for doi,title in [('10.1/a','A'),('10.1/b','B'),('10.1/c','C')]]})
    put(desk / 'inbox' / '10_1_a' / 'paper.md', 'text')
    put(desk / 'inbox' / 'papers.json', {'10_1_a': {
        'paper_id': '10_1_a', 'doi': '10.1/a', 'title': 'A', 'file': '10_1_a/paper.md',
        'retrieved_at': '2026-01-01T00:00:00Z', 'retrieval': {'route': 'pdf'}}})
    put(desk / 'uploads' / 'open' / '10_1_b.json', {
        'doi': '10.1/b', 'status': 'awaiting_full_text', 'reason': 'routes exhausted',
        'updated_at': '2026-02-02T00:00:00Z'})
    return desk


def test_three_stages(tmp_path):
    rows = build_status(make_desk(tmp_path))
    assert [r['stage'] for r in rows] == ['retrieved', 'awaiting_upload', 'not_retrieved']
    assert list(rows[0]) == ['paper_id', 'doi', 'title', 'stage', 'full_text_route',
                             'resolved_paper_id', 'request_file', 'reason', 'updated_at']
    assert rows[0]['full_text_route'] == 'automatic' and rows[0]['updated_at'] == '2026-01-01T00:00:00Z'
    assert rows[1]['request_file'] == 'uploads/open/10_1_b.json'
    assert rows[1]['reason'] == 'routes exhausted' and rows[1]['updated_at'] == '2026-02-02T00:00:00Z'
    assert rows[2]['request_file'] == '' and rows[2]['reason'] == ''


def test_resolved_preprint_counts_as_retrieved(tmp_path):
    desk = make_desk(tmp_path)
    path=desk/'opkc_papers.json'
    batch=json.loads(path.read_text());batch['papers'].append({'doi':'10.1/p','title':'P'})
    put(path,batch)
    put(desk / 'inbox' / '10_1_pub' / 'paper.md', 'text')
    papers = json.loads((desk / 'inbox' / 'papers.json').read_text())
    papers['10_1_pub'] = {'paper_id': '10_1_pub', 'doi': '10.1/pub', 'requested_doi': '10.1/p',
                          'file': '10_1_pub/paper.md', 'retrieval': {'route': 'human_pdf'}}
    put(desk / 'inbox' / 'papers.json', papers)
    row = next(r for r in build_status(desk) if r['paper_id'] == '10_1_p')
    assert row['stage'] == 'retrieved' and row['resolved_paper_id'] == '10_1_pub'
    assert row['full_text_route'] == 'human_pdf'


def test_missing_file_is_not_retrieved(tmp_path):
    desk = make_desk(tmp_path)
    (desk / 'inbox' / '10_1_a' / 'paper.md').unlink()
    assert build_status(desk)[0]['stage'] == 'not_retrieved'


def test_status_md_lists_owed_pdfs(tmp_path):
    desk = make_desk(tmp_path)
    put(desk / 'uploads' / 'open' / '10_1_c.json', {
        'doi': '10.1/c', 'status': 'awaiting_full_text', 'updated_at': 'x',
        'last_submission': {'filename': '10_1_c.pdf', 'validation_issues': [
            {'code': 'R1', 'severity': 'warning', 'message': 'meh'},
            {'code': 'R2', 'severity': 'error', 'message': 'no abstract found'}]}})
    (desk / 'uploads' / '10_1_c.pdf').write_bytes(b'%PDF')
    csv_path, md_path = write_status(desk)
    md = md_path.read_text()
    assert '10_1_b.pdf' in md and '2 awaiting_upload' in md and '1 retrieved' in md
    assert 'no abstract found' in md and 'meh' not in md
    assert csv_path.read_text().splitlines()[0] == (
        'paper_id,doi,title,stage,full_text_route,resolved_paper_id,request_file,reason,updated_at')


def test_does_not_read_runs(tmp_path):
    desk = make_desk(tmp_path)
    expected = build_status(desk)
    runs = desk / 'runs'
    put(runs / 'r' / 'x.json', '{')
    runs.chmod(0)
    try:
        assert build_status(desk) == expected
        write_status(desk)
    finally:
        runs.chmod(stat.S_IRWXU)
