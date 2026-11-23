#!/usr/bin/env python3
"""Write a human-readable index.csv for a screening desk run.

Read-only over the run and the inbox: it only creates <run>/reports/index.csv (or prints to stdout).
Safe to run while a run is in progress; entries not yet written appear as `not_started`.

The index is for people. It is NOT a KB index: never pass it to `run_desk.py --kb-index`.
It contains no human reference labels; `name` is an optional readable short name joined on DOI.

    .venv/bin/python scripts/index_run.py desk/runs/opkc_all
    .venv/bin/python scripts/index_run.py desk/runs/opkc_all --stdout | column -s, -t
"""
import argparse
import collections
import csv
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from agents.common import desk_layout  # noqa: E402

COLUMNS = ['paper_id', 'resolved_paper_id', 'name', 'doi', 'title', 'status', 'proposed_label', 'final_label',
           'derived_label', 'review_status', 'resolution_route', 'full_text_route', 'fidelity',
           'acquisition_status', 'error', 'entry_file', 'paper_md']


def norm_doi(doi):
    doi = (doi or '').strip().lower()
    for prefix in ('https://doi.org/', 'http://doi.org/', 'https://dx.doi.org/', 'doi:'):
        if doi.startswith(prefix):
            doi = doi[len(prefix):].strip()
    return doi


def read_json(path):
    try:
        return json.loads(path.read_text()), None
    except FileNotFoundError:
        return None, None
    except (json.JSONDecodeError, OSError) as exc:  # e.g. being written right now
        return None, f'unreadable: {exc.__class__.__name__}'


def load_desk(path):
    if path.suffix.lower()=='.csv':
        from agents.screening.desk import load_desk as load_csv_desk
        return load_csv_desk(path)
    data = json.loads(path.read_text())
    rows = data['papers'] if isinstance(data, dict) else data
    return [{'doi': norm_doi(r.get('doi')), 'title': r.get('title', ''), 'url': r.get('url', ''),
             'paper_id': desk_layout.entry_id(r)} for r in rows]


def optional_file(value, flag, ap):
    if not value or value.lower() == 'none':
        return None
    path = Path(value)
    if not path.is_file():
        ap.error(f"{flag}: not a file: {value} (use 'none' to skip)")
    return path


def load_names(path):
    if not path:
        return {}
    with path.open(newline='') as fh:
        return {norm_doi(r.get('doi')): r.get('name', '') for r in csv.DictReader(fh) if r.get('doi')}


def short(text, n=200):
    text = ' '.join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + '…'


def build_rows(run, desk, inbox, names):
    papers, _ = read_json(inbox / 'papers.json')
    papers = papers or {}
    by_doi = {norm_doi(p.get('doi')): p for p in papers.values() if isinstance(p, dict)}

    # Desk order first (gives not_started papers), then entries the desk does not list.
    # Rows align to entries by paper_id, never by position.
    desk_by_id = {}
    for row in desk:
        desk_by_id.setdefault(row['paper_id'], row)
    on_disk = {}
    for path in desk_layout.entry_files(run):
        data, _ = read_json(path)
        if data is None or (isinstance(data, dict) and {'doi', 'status'} & data.keys()):
            on_disk[desk_layout.record_id(path)] = path  # skips stray non-entry JSON in older run roots
    ids = list(desk_by_id) + sorted(i for i in on_disk if i not in desk_by_id)
    rows = []
    for entry_key in ids:
        path = on_disk.get(entry_key) or desk_layout.record_file(run,entry_key)
        entry, err = read_json(path)
        desk_row = desk_by_id.get(entry_key, {})
        doi = norm_doi((entry or {}).get('doi')) or desk_row.get('doi', '')

        prep = (entry or {}).get('preparation') or {}
        rec = (entry or {}).get('record') or {}
        acq = (entry or {}).get('data_acquisition') or read_json(path.parent/'acquisition.json')[0] or {}
        meta = by_doi.get(doi, {})
        retrieval = meta.get('retrieval') or {}
        label = rec.get('label') or {}
        resolution = rec.get('verification_resolution') or {}
        resolved_paper_id = prep.get('paper_id') or meta.get('paper_id') or ''
        paper_md = inbox / meta['file'] if meta.get('file') else None

        status = 'unreadable' if err and err.startswith('unreadable') else (
            (entry or {}).get('status') or ('not_started' if not path.exists() else 'unknown'))
        error = (entry or {}).get('error') or err or ''
        rows.append({
            'paper_id': entry_key,
            'resolved_paper_id': resolved_paper_id,
            'name': names.get(doi, ''),
            'doi': doi,
            'title': short(meta.get('title') or prep.get('title') or desk_row.get('title', '')),
            'status': status,
            'proposed_label': rec.get('proposed_label') or '',
            'final_label': rec.get('final_label') or '',
            'derived_label': label.get('derived') or '',
            'review_status': rec.get('review_status') or '',
            'resolution_route': resolution.get('route') or '',
            'full_text_route': retrieval.get('route') or prep.get('route') or '',
            'fidelity': retrieval.get('fidelity', prep.get('fidelity', '')),
            'acquisition_status': acq.get('status') or '',
            'error': short(error if isinstance(error, str) else json.dumps(error)),
            'entry_file': str(path.relative_to(REPO)) if path.exists() and path.is_relative_to(REPO) else (str(path) if path.exists() else ''),
            'paper_md': str(paper_md.relative_to(REPO)) if paper_md and paper_md.exists() and paper_md.is_relative_to(REPO) else (str(paper_md) if paper_md and paper_md.exists() else ''),
        })
    return rows


def write_csv(rows, fh, columns=COLUMNS):
    writer = csv.DictWriter(fh, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run', type=Path, help='desk run directory, e.g. desk/runs/opkc_all')
    ap.add_argument('--desk', default=str(REPO / 'desk' / desk_layout.PAPERS),
                    help="desk used for the run (gives order and not-yet-started entries); 'none' to skip")
    ap.add_argument('--inbox', type=Path, default=REPO / 'desk/inbox')
    ap.add_argument('--names', default='none',
                    help="CSV with doi,name columns for readable short names (default: none)")
    ap.add_argument('--output', type=Path, help='default: <run>/reports/index.csv')
    ap.add_argument('--stdout', action='store_true', help='print CSV instead of writing a file')
    args = ap.parse_args()

    run = args.run.resolve()
    if not run.is_dir():
        ap.error(f'not a run directory: {run}')
    desk_path, names_path = optional_file(args.desk, '--desk', ap), optional_file(args.names, '--names', ap)
    desk = load_desk(desk_path) if desk_path else []
    rows = build_rows(run, desk, args.inbox.resolve(), load_names(names_path))
    columns = COLUMNS

    if args.stdout:
        write_csv(rows, sys.stdout, columns)
    else:
        out = (args.output or desk_layout.reports_dir(run) / 'index.csv').resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=out.parent, prefix='.index-', suffix='.csv')
        with os.fdopen(fd, 'w', newline='') as fh:
            write_csv(rows, fh, columns)
        os.replace(tmp, out)  # atomic: readers never see a half-written index
        print(f'Wrote {len(rows)} rows to {out}', file=sys.stderr)

    counts = collections.Counter(r['status'] for r in rows)
    labels = collections.Counter(r['proposed_label'] for r in rows if r['proposed_label'])
    print('status:', dict(counts), file=sys.stderr)
    if labels:
        print('proposed_label:', dict(labels), file=sys.stderr)


if __name__ == '__main__':
    main()
