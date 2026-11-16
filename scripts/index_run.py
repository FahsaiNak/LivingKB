#!/usr/bin/env python3
"""Write a human-readable index.csv for a screening desk run.

Read-only over the run and the inbox: it only creates <run>/index.csv (or prints to stdout).
Safe to run while a run is in progress; entries not yet written appear as `not_started`.

The index is for people. It is NOT a KB index: never pass it to `run_desk.py --kb-index`.
It contains no human reference labels; `name` is only a readable short name joined on DOI.
With --human-labels it writes a separate <run>/index_with_human.csv for review instead, adding
`human_label` and `derived_matches_human` (DIGESTED counts as DE, as in the run evaluation);
index.csv itself always stays label-free.

    .venv/bin/python scripts/index_run.py screening/outputs/desk/opkc_all
    .venv/bin/python scripts/index_run.py screening/outputs/desk/opkc_all --stdout | column -s, -t
    .venv/bin/python scripts/index_run.py screening/outputs/desk/opkc_all --human-labels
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
COLUMNS = ['entry', 'name', 'doi', 'paper_id', 'title', 'status', 'proposed_label', 'final_label',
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
    data = json.loads(path.read_text())
    rows = data['papers'] if isinstance(data, dict) else data
    return [{'doi': norm_doi(r.get('doi')), 'title': r.get('title', ''), 'url': r.get('url', '')} for r in rows]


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

    entry_files = sorted(run.glob('[0-9][0-9][0-9].json'))
    count = max(len(desk), len(entry_files))
    rows = []
    for i in range(count):
        path = run / f'{i:03d}.json'
        entry, err = read_json(path)
        desk_row = desk[i] if i < len(desk) else {}
        doi = norm_doi((entry or {}).get('doi')) or desk_row.get('doi', '')
        if entry and desk_row and desk_row.get('doi') and norm_doi(entry.get('doi')) != desk_row['doi']:
            err = (err + '; ' if err else '') + f"desk mismatch: desk has {desk_row['doi']}"

        prep = (entry or {}).get('preparation') or {}
        rec = (entry or {}).get('record') or {}
        acq = (entry or {}).get('data_acquisition') or {}
        meta = by_doi.get(doi, {})
        retrieval = meta.get('retrieval') or {}
        label = rec.get('label') or {}
        resolution = rec.get('verification_resolution') or {}
        paper_id = prep.get('paper_id') or meta.get('paper_id') or ''
        paper_md = inbox / meta['file'] if meta.get('file') else None

        status = 'unreadable' if err and err.startswith('unreadable') else (
            (entry or {}).get('status') or ('not_started' if not path.exists() else 'unknown'))
        error = (entry or {}).get('error') or err or ''
        rows.append({
            'entry': f'{i:03d}',
            'name': names.get(doi, ''),
            'doi': doi,
            'paper_id': paper_id,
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
    ap.add_argument('run', type=Path, help='desk run directory, e.g. screening/outputs/desk/opkc_all')
    ap.add_argument('--desk', default=str(REPO / 'screening/fixtures/opkc/desk.json'),
                    help="desk used for the run (gives order and not-yet-started entries); 'none' to skip")
    ap.add_argument('--inbox', type=Path, default=REPO / 'screening/outputs/inbox')
    ap.add_argument('--names', default=str(REPO / 'retrieval/fixtures/opkc/opkc_papers.csv'),
                    help="CSV with doi,name columns for readable short names; 'none' to skip")
    ap.add_argument('--output', type=Path, help='default: <run>/index.csv')
    ap.add_argument('--stdout', action='store_true', help='print CSV instead of writing a file')
    ap.add_argument('--human-labels', nargs='?', const=str(REPO / 'screening/fixtures/opkc/human_labels.json'),
                    help='review copy with human reference labels (JSON doi->label; default: the OPKC labels), '
                         'written to <run>/index_with_human.csv')
    args = ap.parse_args()

    run = args.run.resolve()
    if not run.is_dir():
        ap.error(f'not a run directory: {run}')
    desk_path, names_path = optional_file(args.desk, '--desk', ap), optional_file(args.names, '--names', ap)
    desk = load_desk(desk_path) if desk_path else []
    rows = build_rows(run, desk, args.inbox.resolve(), load_names(names_path))
    columns = COLUMNS
    if args.human_labels:
        labels = {norm_doi(k): v for k, v in json.loads(Path(args.human_labels).read_text()).items()}
        for row in rows:
            human = labels.get(norm_doi(row['doi']), '')
            row['human_label'] = human
            reference = 'DE' if human == 'DIGESTED' else human
            row['derived_matches_human'] = ('' if not human or not row['derived_label']
                                            else str(row['derived_label'] == reference).lower())
        columns = COLUMNS[:2] + ['human_label', 'derived_matches_human'] + COLUMNS[2:]

    if args.stdout:
        write_csv(rows, sys.stdout, columns)
    else:
        default = 'index_with_human.csv' if args.human_labels else 'index.csv'
        out = (args.output or run / default).resolve()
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
    if args.human_labels:
        scored = [r for r in rows if r['derived_matches_human']]
        print(f"derived label matches human: {sum(r['derived_matches_human'] == 'true' for r in scored)}"
              f"/{len(scored)} entries with both labels", file=sys.stderr)


if __name__ == '__main__':
    main()
