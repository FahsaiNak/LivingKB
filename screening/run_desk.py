"""Screen a label-free desk after required paper preparation. Human review stays pending by default."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from config import Config
from core.llm import OllamaLLM
from core.retrieval_tools import RetrievalTools
from desk import evaluate_predictions
from desk_graph import run_desk
from screener_graph import screen_paper

ROOT = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--desk', type=Path, default=ROOT/'fixtures/opkc/desk.json')
    ap.add_argument('--inbox', type=Path, default=ROOT/'outputs/inbox')
    ap.add_argument('--output', type=Path, default=ROOT/'outputs/desk'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    ap.add_argument('--cache-dir', type=Path, default=ROOT.parent/'retrieval/.cache/http')
    ap.add_argument('--kb-index', type=Path, help='optional KB; empty by default to avoid benchmark self-matches')
    ap.add_argument('--offline', action='store_true', help='network acquisition uses only cached responses; Ollama is still required for screening')
    ap.add_argument('--prepare-only', action='store_true', help='build the validated inbox without making model calls')
    ap.add_argument('--reference-labels', type=Path, help='post-hoc evaluation only; never given to screening or curator')
    ap.add_argument('--interactive', action='store_true', help='answer new curator questions; otherwise keep them pending')
    args = ap.parse_args()
    tools = RetrievalTools(args.inbox, args.output/'data', args.cache_dir, args.offline, args.kb_index)

    backends = {}
    def data_for(pid):
        if pid not in backends:
            backends[pid] = tools.for_paper(pid)
        return backends[pid]

    def screen(pid):
        cfg = Config()
        ctx = SimpleNamespace(cfg=cfg, llm=OllamaLLM(cfg), papers_dir=args.inbox,
                              tool_backend=data_for(pid))
        curator = (lambda payload: input(payload['question'] + '\nAnswer: ')) if args.interactive else None
        return screen_paper(pid, ctx, curator)

    if args.prepare_only:
        # Same required graph node and validation, with no model or data-locator instantiation.
        screen_fn = None
    else:
        screen_fn = screen
    rows = run_desk(args.desk, args.inbox, args.output, tools.prepare, screen_fn,
                    acquire_fn=None if args.prepare_only else lambda pid:data_for(pid).acquire())
    if args.reference_labels:
        labels = json.loads(args.reference_labels.read_text())
        metrics = evaluate_predictions(rows, labels)
        (args.output/'evaluation.json').write_text(json.dumps(metrics, indent=2)+'\n')
        print(json.dumps(metrics))
    print(f"{len(rows)} desk entries processed. Results: {args.output}")


if __name__ == '__main__':
    main()
