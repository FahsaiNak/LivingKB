"""Run the real figure_inspector on figures cited by recovery papers that have a retained PDF.

    python screening/scripts/figure_inspection_trial.py <ollama host> <output.json> [run dir]
"""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from config import Config  # noqa: E402
from core import figures  # noqa: E402
from core.llm import OllamaLLM  # noqa: E402
from core.paper import load_paper  # noqa: E402

host, out = sys.argv[1], Path(sys.argv[2])
run = Path(sys.argv[3]) if len(sys.argv) > 3 else REPO.parent / 'desk/runs/opkc_all'
inbox = REPO.parent / 'desk/inbox'
cfg = Config()
ctx = SimpleNamespace(cfg=cfg, llm=OllamaLLM(cfg, host=host), papers_dir=inbox)
results = []
for path in sorted(run.glob('[0-9][0-9][0-9].json')):
    entry = json.loads(path.read_text())
    rec = entry.get('record') or {}
    if not any(t['type'] == 'inspect_figure' for t in (rec.get('verification_resolution') or {}).get('tasks') or []):
        continue
    paper = load_paper(entry['preparation']['paper_id'], inbox, verify=True)
    for src in (rec.get('data_access') or {}).get('sources') or []:
        fig = (src.get('location') or {}).get('figure')
        if not fig:
            continue
        t0 = time.time()
        try:
            record = figures.inspect(paper, ctx, fig, src.get('preview', ''), 'small')
        except Exception as exc:  # report and continue
            record = {'status': 'error', 'reasons': [f'{type(exc).__name__}: {exc}']}
        if record['status'] == 'no_image':
            continue
        row = {'entry': path.stem, 'doi': entry['doi'], 'figure': fig, 'seconds': round(time.time() - t0),
               'status': record['status'], 'reasons': record.get('reasons'), 'answer': record.get('answer'),
               'image': record.get('image')}
        results.append(row)
        print(json.dumps({k: row[k] for k in ('entry', 'figure', 'status', 'reasons', 'seconds')}), flush=True)
out.write_text(json.dumps(results, indent=1))
print('usage', json.dumps(ctx.llm.usage))
