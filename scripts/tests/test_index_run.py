import csv
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'index_run.py'


def make_run(tmp_path, entries, desk_dois=()):
    run = tmp_path / 'run'
    (run / 'reports').mkdir(parents=True)
    for name, entry in entries.items():
        (run / f'{name}.json').write_text(json.dumps(entry))
    (run / 'reports' / 'summary.json').write_text('[]')
    (run / 'reports' / 'run_configuration.json').write_text('{}')
    desk = tmp_path / 'desk.json'
    desk.write_text(json.dumps({'papers': [{'doi': d, 'title': f't {d}'} for d in desk_dois]}))
    return run, desk


def index(run, desk, tmp_path):
    inbox = tmp_path / 'inbox'
    inbox.mkdir(exist_ok=True)
    subprocess.run([sys.executable, str(SCRIPT), str(run), '--desk', str(desk), '--inbox', str(inbox)],
                   check=True, capture_output=True)
    out = run / 'reports' / 'index.csv'
    with out.open(newline='') as fh:
        return list(csv.DictReader(fh))


def test_index_rows_by_paper_id(tmp_path):
    entry = {'doi': '10.1/a', 'status': 'screened', 'preparation': {'paper_id': '10_1_a_resolved'}}
    run, desk = make_run(tmp_path, {'10_1_a': entry}, ['10.1/a'])
    rows = index(run, desk, tmp_path)
    assert rows[0]['paper_id'] == '10_1_a' and 'entry' not in rows[0]
    assert rows[0]['resolved_paper_id'] == '10_1_a_resolved'
    assert rows[0]['status'] == 'screened'
    assert not (run / 'index.csv').exists()                 # written to reports/ only
    assert len(rows) == 1                                   # reports/ files are not entries


def test_not_started_desk_entry_listed(tmp_path):
    entry = {'doi': '10.1/b', 'status': 'screened'}
    run, desk = make_run(tmp_path, {'10_1_b': entry}, ['10.1/a', '10.1/b'])
    rows = {r['paper_id']: r for r in index(run, desk, tmp_path)}
    assert rows['10_1_a']['status'] == 'not_started'
    assert rows['10_1_b']['status'] == 'screened'           # aligned by paper_id, not position


def test_entry_missing_from_desk_still_listed(tmp_path):
    run, desk = make_run(tmp_path, {'10_1_z': {'doi': '10.1/z', 'status': 'screened'}}, ['10.1/a'])
    ids = [r['paper_id'] for r in index(run, desk, tmp_path)]
    assert ids == ['10_1_a', '10_1_z']
