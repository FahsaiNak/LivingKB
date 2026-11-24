"""JSON tool protocol for paper preparation and public-data acquisition; no chat model."""
import argparse
import contextlib
import io
import json
import os
import re
import sys
from pathlib import Path

from deps import REPO, ROOT, make_deps

DESK = REPO / 'desk'
from core.preparation import prepare_for_screening
from agents.common import runtime


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['prepare', 'acquire', 'submit-pdf', 'submit-dir', 'requests',
                                        'request-data', 'submit-data', 'data-requests'])
    ap.add_argument('--config', type=Path, help='user configuration JSON')
    ap.add_argument('--doi')
    ap.add_argument('--url', help='publisher HTML URL for preparation and data discovery')
    ap.add_argument('--paper-id')
    ap.add_argument('--inbox', default=str(DESK / 'inbox'), help='prepared papers (default: %(default)s)')
    ap.add_argument('--cache-dir', default=str(ROOT / '.cache/http'))
    ap.add_argument('--offline', action=argparse.BooleanOptionalAction, default=None)
    ap.add_argument('--no-report-file',action='store_true',help='acquire: return the report for the caller to save in its run')
    ap.add_argument('--pdf', help='local full-text PDF supplied by a human')
    ap.add_argument('--provided-by', help='name of the person supplying the PDF')
    ap.add_argument('--version', help='published, author_manuscript, or preprint revision vN')
    ap.add_argument('--dir', default=str(DESK / 'uploads'), help='submit-dir: folder of PDFs to match to pending requests (default: %(default)s)')
    ap.add_argument('--file', help='submit-data: supplementary data file (xlsx/csv/tsv/rds/zip) a person downloaded')
    ap.add_argument('--name', default='', help='submit-data: the requested file name it answers (e.g. "Data file S1")')
    ap.add_argument('--names', help='request-data: JSON list of named supplementary data files')
    ap.add_argument('--statement', default='', help='request-data: the paper sentence naming the files')
    ap.add_argument('--version-override', action='append', default=[], metavar='KEY=VERSION',
                    help='submit-dir: per-PDF version; KEY is a filename, filename stem or DOI (repeatable)')
    ap.add_argument('--chapter-pages', action='append', default=[], metavar='KEY=START-END',
                    help='submit-dir: PDF pages of the requested chapter inside a whole-book PDF; '
                         'KEY is a filename, filename stem or DOI (repeatable). Default: located '
                         'from the chapter\'s printed page range')
    args = ap.parse_args()
    try:
        if args.config:
            os.environ['LIVINGKB_CONFIG'] = str(args.config.expanduser().resolve())
        config = runtime.load()
    except ValueError as exc:
        ap.error(str(exc))
    if args.offline is None:
        args.offline = config['execution']['offline']
    if args.action == 'prepare' and not (args.doi or args.url):
        ap.error('prepare requires --doi or --url')
    if args.action == 'acquire' and not (args.doi or args.paper_id):
        ap.error('acquire requires --doi or --paper-id')
    if args.action == 'submit-pdf' and not (args.doi and args.pdf and args.provided_by and args.version):
        ap.error('submit-pdf requires --doi, --pdf, --provided-by and --version')
    if args.action == 'request-data' and not (args.paper_id and args.doi and args.names):
        ap.error('request-data requires --paper-id, --doi and --names')
    if args.action == 'submit-data' and not (args.paper_id and args.file and args.provided_by):
        ap.error('submit-data requires --paper-id, --file and --provided-by')
    if args.action == 'submit-dir' and not (args.provided_by and args.version):
        ap.error('submit-dir requires --provided-by and --version')
    overrides = {}
    for item in args.version_override:
        key, sep, value = item.rpartition('=')
        if not sep or not key or not value:
            ap.error(f'--version-override expects KEY=VERSION, got {item!r}')
        overrides[key] = value
    chapter_pages = {}
    for item in args.chapter_pages:
        key, sep, value = item.rpartition('=')
        bounds = re.fullmatch(r'(\d+)-(\d+)', value)
        if not sep or not key or not bounds:
            ap.error(f'--chapter-pages expects KEY=START-END, got {item!r}')
        chapter_pages[key] = (int(bounds[1]), int(bounds[2]))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            deps = make_deps(ROOT / 'domains/opkc.toml', args.inbox,
                cache_dir=args.cache_dir, offline=args.offline, verbose=False)
            if args.action == 'prepare':
                result = prepare_for_screening(deps, args.doi, url=args.url)
            elif args.action == 'submit-pdf':
                from core.human_fulltext import submit_pdf
                result = submit_pdf(deps, args.doi, args.pdf, args.provided_by, args.version)
            elif args.action == 'submit-dir':
                from core.human_fulltext import submit_dir
                result = submit_dir(deps, args.dir, args.provided_by, args.version,
                                    overrides=overrides, chapter_pages=chapter_pages)
            elif args.action == 'request-data':
                from core.human_data import request_data_files
                result = request_data_files(deps.inbox, args.paper_id, args.doi, json.loads(args.names), args.statement)
            elif args.action == 'submit-data':
                from core.human_data import submit_data_file
                result = submit_data_file(deps.inbox, args.paper_id, args.file, args.provided_by, args.name)
            elif args.action == 'data-requests':
                from core.human_data import open_requests
                result = {'requests': open_requests(deps.inbox)}
            elif args.action == 'requests':
                result = {'requests':[r for p in sorted((deps.inbox.parent/'uploads'/'open').glob('*.json'))
                                      if (r := json.loads(p.read_text()))['status'] == 'awaiting_full_text']}
            else:
                from data_graph import run_acquisition
                result = run_acquisition(deps, doi=args.doi, paper_id=args.paper_id,write_report=not args.no_report_file)
        print(json.dumps(result))
        if args.action == 'submit-dir':
            try:
                sys.path.insert(0, str(REPO))
                from scripts.desk_status import write_status
                write_status(Path(args.inbox).parent)
            except Exception as exc:
                print(f'warning: desk status report not written: {exc}', file=sys.stderr)
    except Exception as exc:
        print(json.dumps({'error':type(exc).__name__, 'message':str(exc), 'delivered':False}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
