#!/usr/bin/env python3
"""Write desk/status.csv and desk/status.md: one row per listed paper with its retrieval stage.

Reads only opkc_papers.json, inbox/papers.json, inbox/<id>/ (file existence) and uploads/. Never reads runs.
The outputs are generated and Git-ignored.

    .venv/bin/python scripts/desk_status.py [--desk desk]
"""
import argparse
import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from agents.common import desk_layout  # noqa: E402

COLUMNS = ['paper_id', 'doi', 'title', 'stage', 'full_text_route', 'resolved_paper_id',
           'request_file', 'reason', 'updated_at']
STAGES = ['retrieved', 'awaiting_upload', 'not_retrieved']


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _retrieved_rows(inbox):
    """Map requested/resolved DOI -> papers.json row whose full text file exists."""
    found = {}
    for row in (_load(inbox / 'papers.json') or {}).values():
        if not row.get('file') or not (inbox / row['file']).is_file():
            continue
        for key in ('doi', 'requested_doi'):
            if row.get(key):
                found.setdefault(desk_layout.paper_id_for(row[key]), row)
    return found


def build_status(desk):
    desk = Path(desk)
    inbox = desk / 'inbox'
    retrieved = _retrieved_rows(inbox)
    rows = []
    for entry in (_load(desk / desk_layout.PAPERS) or {}).get('papers',[]):
        pid = desk_layout.entry_id(entry)
        doi = entry.get('doi', '')
        row = {c: '' for c in COLUMNS}
        row.update(paper_id=pid, doi=doi, title=entry.get('title', ''))
        found = retrieved.get(desk_layout.paper_id_for(doi)) if doi else retrieved.get(pid)
        request = desk_layout.find_request(inbox, pid)
        req = (_load(request) or {}) if request else {}
        if request:
            row['request_file'] = request.relative_to(desk).as_posix()
        if found:
            route = (found.get('retrieval') or {}).get('route')
            row.update(stage='retrieved', resolved_paper_id=found.get('paper_id', ''),
                       full_text_route='human_pdf' if route == 'human_pdf' else 'automatic',
                       updated_at=found.get('retrieved_at', ''))
        elif request and request.parent.name == 'open':
            row.update(stage='awaiting_upload', reason=req.get('reason', ''),
                       updated_at=req.get('updated_at', ''))
        else:
            row['stage'] = 'not_retrieved'
        rows.append(row)
    return rows


def _rejected_drops(desk):
    out = []
    uploads = desk / 'uploads'
    for pdf in sorted(uploads.glob('*.pdf')):
        request = _load(uploads / 'open' / f'{pdf.stem}.json') or {}
        last = request.get('last_submission') or {}
        if last.get('filename') != pdf.name:
            continue
        errors = [i.get('message', '') for i in last.get('validation_issues', []) if i.get('severity') == 'error']
        if errors:
            out.append((pdf.name, errors[0]))
    return out


def _cell(text):
    return str(text).replace('|', '\\|').replace('\n', ' ')


def write_status(desk):
    desk = Path(desk)
    rows = build_status(desk)
    csv_path, md_path = desk / 'status.csv', desk / 'status.md'
    with csv_path.open('w', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    counts = {s: sum(r['stage'] == s for r in rows) for s in STAGES}
    lines = ['# Desk status', '', f'{len(rows)} listed papers: ' + ', '.join(f'{n} {s}' for s, n in counts.items()),
             '', '## Awaiting upload', '']
    owed = [r for r in rows if r['stage'] == 'awaiting_upload']
    if owed:
        lines += ['| DOI | Title | Drop as |', '| --- | --- | --- |']
        lines += [f"| {_cell(r['doi'])} | {_cell(r['title'])} | uploads/{r['paper_id']}.pdf |" for r in owed]
    else:
        lines.append('none')
    lines += ['', '## Rejected drops', '']
    rejected = _rejected_drops(desk)
    if rejected:
        lines += ['| File | Reason |', '| --- | --- |']
        lines += [f'| uploads/{_cell(n)} | {_cell(m)} |' for n, m in rejected]
    else:
        lines.append('none')
    md_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return csv_path, md_path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--desk', type=Path, default=REPO / 'desk')
    csv_path, md_path = write_status(ap.parse_args().desk)
    print(f'wrote {csv_path} and {md_path}')


if __name__ == '__main__':
    main()
