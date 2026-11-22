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


def test_index_accepts_curator_csv_list(tmp_path):
    run,_=make_run(tmp_path,{})
    desk=tmp_path/'papers.csv'
    desk.write_text(' DOI ,Title\nhttps://doi.org/10.1000/ONE,"A paper, with a comma"\n\n10.1000/two,Second paper\n',
                    encoding='utf-8-sig')
    rows=index(run,desk,tmp_path)
    assert [r['paper_id'] for r in rows]==['10_1000_one','10_1000_two']
    assert rows[0]['title']=='A paper, with a comma'
    assert all(r['status']=='not_started' for r in rows)


def test_index_defaults_to_shared_opkc_batch(tmp_path):
    run,_=make_run(tmp_path,{})
    repo=SCRIPT.parents[1]
    subprocess.run([sys.executable,str(SCRIPT),str(run),'--inbox',str(tmp_path/'inbox')],
                   check=True,capture_output=True)
    batch=json.loads((repo/'desk/opkc_papers.json').read_text())['papers']
    with (run/'reports/index.csv').open(newline='') as fh:
        rows=list(csv.DictReader(fh))
    assert [r['doi'] for r in rows]==[p['doi'] for p in batch]
    assert all(r['status']=='not_started' for r in rows)


def test_index_reads_paper_scoped_screening_result(tmp_path):
    run,desk=make_run(tmp_path,{'10_1_a':{'doi':'10.1/a','status':'screened'}},['10.1/a'])
    folder=run/'10_1_a';folder.mkdir()
    (run/'10_1_a.json').replace(folder/'screening.json')
    rows=index(run,desk,tmp_path)
    assert len(rows)==1 and rows[0]['paper_id']=='10_1_a'
    assert rows[0]['status']=='screened'
    assert rows[0]['entry_file'].endswith('/10_1_a/screening.json')
