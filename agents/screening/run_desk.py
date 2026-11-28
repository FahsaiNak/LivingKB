"""Screen a label-free desk after required paper preparation. Human review stays pending by default."""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from config import Config
from core.llm import create_llm
from core.retrieval_tools import RetrievalTools
from desk_graph import run_desk
from screener_graph import screen_paper
from core.steps import parse_curator_answer

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
DESK = REPO / 'desk'
sys.path.insert(0, str(REPO))
from agents.common import desk_layout, runtime, memory
from KB.opkc import store


def _remember_screening(memory_path, record):
    """Persist the curator's screening decision for this paper, when one was made."""
    if not isinstance(record, dict):
        return
    curator = ((record.get('review') or {}).get('curator')) or None
    if not curator:
        return   # review was auto-accepted or left pending; no human choice to remember
    doi = (record.get('paper') or {}).get('doi')
    if not doi:
        return
    prior = memory.last_screening(memory_path, doi)
    if prior and prior.get('decision') == curator.get('decision') and prior.get('label') == curator.get('label') \
            and (prior.get('note') or '') == (curator.get('note') or ''):
        return   # reused the same remembered decision; do not duplicate it
    paper_hash = (record.get('paper') or {}).get('content_hash')
    memory.remember_screening(memory_path, doi, decision=curator.get('decision'),
                              label=curator.get('label'), note=curator.get('note', ''),
                              paper_hash=paper_hash, record_id=record.get('record_id'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--config', type=Path, help='user configuration JSON (default: repository config.json)')
    ap.add_argument('--mode', choices=['ollama', 'openai'], default='ollama',
                    help='inference backend: local Ollama (default) or OpenAI (needs OPENAI_API_KEY / KB_API_KEY; model via $KB_MODEL)')
    ap.add_argument('--desk', type=Path, help='JSON or CSV paper list (default: execution.papers in config.json)')
    ap.add_argument('--inbox', type=Path, default=DESK/'inbox', help='prepared papers (default: %(default)s)')
    output = ap.add_mutually_exclusive_group()
    output.add_argument('--output', type=Path, help='custom run folder path')
    output.add_argument('--run-name', help=f"folder name under {DESK/'runs'} (default: UTC date-time)")
    ap.add_argument('--cache-dir', type=Path, default=ROOT.parent/'retrieval/.cache/http')
    target = ap.add_mutually_exclusive_group()
    target.add_argument('--kb-index', type=Path, help='target KB index (default: KB/opkc/kb_index.csv)')
    target.add_argument('--creation', action='store_true', default=None, help='skip KB coverage checks and DAI explicitly')
    ap.add_argument('--offline', action=argparse.BooleanOptionalAction, default=None, help='acquisition uses cached HTTP responses')
    ap.add_argument('--prepare-only', action='store_true', help='build the validated inbox without making model calls')
    ap.add_argument('--resume', action='store_true', help='resume the specified output run; preserve completed screening results')
    ap.add_argument('--reuse-preparation', type=Path, metavar='RUN_DIR',
                    help='take preparation results from an earlier run instead of preparing again')
    ap.add_argument('--interactive', action=argparse.BooleanOptionalAction, default=None, help='answer new curator questions; otherwise keep them pending')
    args = ap.parse_args()
    try:
        if args.config:
            os.environ['LIVINGKB_CONFIG'] = str(args.config.expanduser().resolve())
        user_config = runtime.load()
    except ValueError as exc:
        ap.error(str(exc))
    execution = user_config['execution']
    args.desk = args.desk or runtime.resolve_path(execution['papers'])
    args.run_name = args.run_name if args.run_name is not None or args.output else execution['run_name']
    args.interactive = execution['interactive'] if args.interactive is None else args.interactive
    args.offline = execution['offline'] if args.offline is None else args.offline
    if args.creation is None:
        args.creation = execution['creation'] if args.kb_index is None else False
    if args.run_name is not None and (not args.run_name.strip() or args.run_name in {'.','..'}
                                     or '/' in args.run_name or '\\' in args.run_name):
        ap.error('--run-name must be a single nonempty folder name; use --output for a path')
    if args.resume and args.output is None and args.run_name is None:
        ap.error('--resume requires --run-name or --output pointing to an existing run')
    args.output = args.output or DESK/'runs'/(args.run_name or datetime.now(timezone.utc).strftime('%Y-%m-%d_%H-%M-%S_UTC'))
    if args.creation:
        args.kb_index = None
    elif args.kb_index is None:
        args.kb_index = store.INDEX_PATH
    if args.kb_index is not None and args.kb_index.resolve() == store.INDEX_PATH:
        store.ensure_fresh()
    cfg = Config(backend=args.mode)
    if args.kb_index is not None:
        from core.kb import lookup
        result = lookup(args.kb_index, '')
        if result['status'] != 'available':ap.error(result['reason'])
    configuration = {'screening':asdict(cfg), 'retrieval':user_config['retrieval'],
                     'ollama_host':runtime.ollama_host(),
                     'execution':{'papers':str(args.desk.resolve()), 'run_name':args.output.name,
                                  'interactive':args.interactive, 'offline':args.offline},'kb_mode':'snapshot' if args.kb_index is not None else 'creation',
                     'kb_index':str(args.kb_index.resolve()) if args.kb_index is not None else None,
                     'kb_snapshot_sha256':result['snapshot_sha256'] if args.kb_index is not None else None}
    if args.output.is_dir() and (any((args.output/n).exists() for n in ('run_configuration.json','summary.json')) or any(args.output.glob('[0-9][0-9][0-9].json'))):
        ap.error(f'{args.output} uses the old run layout; choose a new run name or output directory')
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/desk_layout.REPORTS).mkdir(exist_ok=True)
    config_path = args.output/desk_layout.REPORTS/'run_configuration.json'
    if args.resume and not config_path.exists():
        ap.error('historical run has no saved configuration; use a new output directory')
    if args.resume and config_path.exists():
        saved = json.loads(config_path.read_text())
        # Execution options and the inference host may change between jobs (each Slurm job runs
        # its own Ollama server on a job-specific port); models, limits and the KB must not.
        volatile = {'execution', 'ollama_host'}
        if {k:v for k,v in saved.items() if k not in volatile} != {k:v for k,v in configuration.items() if k not in volatile}:
            ap.error('resume configuration or KB snapshot differs from the saved run')
    config_path.write_text(json.dumps(configuration,indent=2)+'\n')
    tools = RetrievalTools(args.inbox, args.cache_dir, args.offline, args.kb_index)

    backends = {}
    def data_for(pid):
        if pid not in backends:
            backends[pid] = tools.for_paper(pid)
        return backends[pid]

    memory_path = memory.store_path(user_config)

    def paper_doi(pid):
        try:
            from core.paper import load_paper
            return (load_paper(pid, fixtures=args.inbox)['meta'] or {}).get('doi')
        except (OSError, ValueError, KeyError):
            return None

    def make_curator(doi):
        """Curator callback that shows any remembered decision, and -- when no human is at the
        terminal -- reuses a remembered decision instead of leaving the review pending."""
        note = memory.screening_note(memory_path, doi) if memory_path else ''

        def curator(payload):
            question = payload['question'] + ('\n\n' + note if note else '')
            if args.interactive:
                return input(question + '\nAnswer: ')
            remembered = memory.last_screening(memory_path, doi) if memory_path else None
            if remembered:
                print(f"Reusing remembered curator decision for {doi}: "
                      f"{remembered['decision']} -> {remembered.get('label')}")
                return {'label': remembered.get('label'), 'note': remembered.get('note', '')}
            return None   # no human and nothing remembered: keep the review pending

        return curator

    def screen(pid):
        ctx = SimpleNamespace(cfg=cfg, llm=create_llm(cfg), papers_dir=args.inbox,
                              tool_backend=data_for(pid), kb_enabled=args.kb_index is not None)
        doi = paper_doi(pid)
        remembered = memory.last_screening(memory_path, doi) if memory_path and doi else None
        # Answer the curator interrupt from the terminal, or from memory when non-interactive.
        curator = make_curator(doi) if (args.interactive or remembered) else None
        record = screen_paper(pid, ctx, curator)
        if memory_path:
            _remember_screening(memory_path, record)
        return record

    if args.prepare_only:
        # Same required graph node and validation, with no model or data-locator instantiation.
        screen_fn = None
    else:
        screen_fn = screen
    rows = run_desk(args.desk, args.inbox, args.output, tools.prepare, screen_fn,
                    acquire_fn=None if args.prepare_only else lambda pid:data_for(pid).acquire(), resume=args.resume,
                    reuse_preparation=args.reuse_preparation,
                    acquisition_report_fn=lambda pid:backends[pid].result if pid in backends else None)
    print(f"{len(rows)} desk entries processed. Results: {args.output}")
    pending = sum(row['status'] == 'awaiting_full_text' for row in rows)
    if pending:
        print(f"{pending} papers need a human-supplied full-text PDF. "
              f"List requests with: python agents/retrieval/tool.py requests --inbox {args.inbox}")
    try:
        from scripts.desk_status import write_status
        write_status(args.inbox.parent)
    except Exception as exc:
        print(f"warning: desk status report not written: {exc}", file=sys.stderr)


if __name__ == '__main__':
    main()
