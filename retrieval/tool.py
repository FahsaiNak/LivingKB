"""JSON tool protocol for paper preparation and public-data acquisition; no chat model."""
import argparse
import contextlib
import io
import json

from agent import ROOT, make_deps
from core.preparation import prepare_for_screening


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['prepare', 'acquire', 'submit-pdf', 'requests'])
    ap.add_argument('--doi')
    ap.add_argument('--url', help='publisher HTML URL for preparation and data discovery')
    ap.add_argument('--paper-id')
    ap.add_argument('--inbox', required=True)
    ap.add_argument('--cache-dir', default=str(ROOT / '.cache/http'))
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--pdf', help='local full-text PDF supplied by a human')
    ap.add_argument('--provided-by', help='name of the person supplying the PDF')
    ap.add_argument('--version', help='published, author_manuscript, or preprint revision vN')
    args = ap.parse_args()
    if args.action == 'prepare' and not (args.doi or args.url):
        ap.error('prepare requires --doi or --url')
    if args.action == 'acquire' and not (args.doi or args.paper_id):
        ap.error('acquire requires --doi or --paper-id')
    if args.action == 'submit-pdf' and not (args.doi and args.pdf and args.provided_by and args.version):
        ap.error('submit-pdf requires --doi, --pdf, --provided-by and --version')
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            deps = make_deps(ROOT / 'domains/opkc.toml', args.inbox,
                cache_dir=args.cache_dir, offline=args.offline, verbose=False)
            if args.action == 'prepare':
                result = prepare_for_screening(deps, args.doi, url=args.url)
            elif args.action == 'submit-pdf':
                from core.human_fulltext import submit_pdf
                result = submit_pdf(deps, args.doi, args.pdf, args.provided_by, args.version)
            elif args.action == 'requests':
                result = {'requests':[r for p in sorted((deps.inbox/'full_text_requests').glob('*.json'))
                                      if (r := json.loads(p.read_text()))['status'] == 'awaiting_full_text']}
            else:
                from data_graph import run_acquisition
                result = run_acquisition(deps, doi=args.doi, paper_id=args.paper_id)
        print(json.dumps(result))
    except Exception as exc:
        print(json.dumps({'error':type(exc).__name__, 'message':str(exc), 'delivered':False}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
