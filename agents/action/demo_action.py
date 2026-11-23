"""Self-contained empty-KB action demo (no external model, no network).

Builds a small REAL verified handoff (paper + data CSV with matching sha256),
starts from an empty KB, then runs the maintenance agent twice:

  Run 1  auto-approved    (non-interactive run, then the thread is approved in code)
  Run 2  interactive      (you are prompted to approve/reject at the terminal)

Everything except the LLM calls is the real pipeline: intake, planning,
deterministic extraction, validation, the verifier gate, human-review interrupt,
the atomic KB write and the receipt.

By default the LLM calls are scripted (same mechanism as the shipped mock mode) so
the demo is deterministic. Pass --provider to drive the proposal and verifier with a
LIVE model instead; note a live model must produce a valid extraction_plan, which
smaller models may not do reliably.

Usage (from agents/action/):
    python demo_action.py                       # deterministic, scripted model
    python demo_action.py --keep                # keep the temp demo folder to inspect
    python demo_action.py --provider ollama --model qwen3:4b          # live, local
    python demo_action.py --provider openai --model gpt-4o            # live, cloud (needs a key)
    python demo_action.py --provider openai --verifier-provider anthropic   # split verifier

A cloud --provider needs an API key (OPENAI_API_KEY / ANTHROPIC_API_KEY, KB_API_KEY,
or agent/keys.py). The throwaway KB and checkpoints live in a temp folder; the tracked
central KB is never touched.
"""
import argparse
import copy
import hashlib
import importlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'tests'))          # reuse the scripted model stand-ins
sys.path.insert(0, str(HERE.parents[1]))         # repo root for KB.opkc

PAPER = ('Study Demo2026 measured Influenza in Ferret nasal swabs using RT-PCR. '
         'Viral load in copies/mL was sampled in hours since infection. '
         'Conversion: days = hours / 24. DOI 10.1234/demo.')
DATA = b'id,hours,load\na,0,12\na,24,15\nb,0,22\nb,24,25\n'


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


TEMPLATE = HERE / 'tests/fixtures/screening_outputs/10_1038_s41564_022_01105_z.json'


def _verified_source_template():
    envelope = json.loads(TEMPLATE.read_text(encoding='utf-8'))
    for s in envelope['record']['data_access']['sources']:
        if s.get('status') == 'verified' and s.get('extraction_method') == 'read_csv':
            return copy.deepcopy(s)
    return copy.deepcopy(envelope['record']['data_access']['sources'][0])


def build_run(root, doi, paper_id):
    """Create <root>/<paper_id>/screening.json (+ paper.md, data.csv) with a valid handoff.

    The record and its verified source are based on a known-good screening fixture
    (so they pass the full screening_record JSON schema); only the paper identity,
    the source columns/location and the handoff bytes are swapped for this demo."""
    folder = root / paper_id
    folder.mkdir(parents=True, exist_ok=True)
    (root / 'reports').mkdir(exist_ok=True)
    (folder / 'paper.md').write_text(PAPER, encoding='utf-8')
    (folder / 'data.csv').write_bytes(DATA)

    # A verified source object with every required field, pointing at our demo CSV.
    source = _verified_source_template()
    source['columns'] = {'individual_id': 'id', 'time': 'hours', 'measurement': 'load'}
    source['location'] = {'file': 'data.csv', 'sha256': _sha(DATA)}
    artifact = {'path': 'data.csv', 'sha256': _sha(DATA), 'source': copy.deepcopy(source)}

    envelope = json.loads(TEMPLATE.read_text(encoding='utf-8'))
    record = envelope['record']
    record['record_id'] = f'scr-{paper_id}'
    record['paper_id'] = paper_id
    record['paper'].update(doi=doi, content_hash='sha256:' + _sha(PAPER.encode()))
    record['label'] = {'status': 'DE', 'derived': 'DE', 'rule': 'R4'}
    record['kb_match'] = None
    record['data_access']['sources'] = [copy.deepcopy(source)]
    if isinstance(record.get('review'), dict):
        record['review']['required'] = False

    bundle = {'version': '1', 'record_id': record['record_id'],
              'paper': {'path': 'paper.md', 'sha256': _sha(PAPER.encode())},
              'artifacts': [artifact], 'unresolved': [],
              'extraction_readiness': {'status': 'needs_mapping', 'issues': []}}

    envelope.update(doi=doi, status='screened', handoff=bundle,
                    data_acquisition={'screening_handoff_ready': True})
    (folder / 'screening.json').write_text(json.dumps(envelope, indent=2), encoding='utf-8')
    return record


def scripted_plan(artifact_sha):
    """A complete, valid ExtractionPlan the scripted proposer will return."""
    constants = {'Pathogen': 'Influenza', 'IndivSpecies': 'Ferret', 'SampleSource': 'nasal',
                 'AssayType': 'RT-PCR', 'Biomarker': 'Viral load', 'Units': 'copies/mL'}
    fields = {k: {'value': v, 'quote': PAPER} for k, v in constants.items()}
    fields.update(IndivID={'column': 'id'}, TimeDays={'column': 'hours'},
                  BiomarkerQuantity={'column': 'load'})
    return {'artifact_sha256': artifact_sha, 'study_id': 'Demo2026', 'fields': fields,
            'time_unit': 'hours', 'time_anchor': 'infection', 'time_quote': PAPER}


def make_empty_kb(path):
    """Write a header-only KB (the schema columns) at `path`; never touch the central KB."""
    from agent import settings
    header = ','.join(json.loads(settings.schema_path().read_text())['fields'])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--keep', action='store_true', help='keep the temp demo run folder')
    ap.add_argument('--provider', choices=['ollama', 'openai', 'anthropic'],
                    help='use a LIVE model for the proposal/verifier instead of the scripted one')
    ap.add_argument('--model', help='live model name (default: the provider default or $KB_MODEL)')
    ap.add_argument('--verifier-provider', choices=['ollama', 'openai', 'anthropic'],
                    help='optional: a different provider for the independent verifier')
    ap.add_argument('--verifier-model', help='optional: a different model for the verifier')
    args = ap.parse_args()

    live = args.provider is not None

    work = Path(tempfile.mkdtemp(prefix='opkc_action_demo_'))
    # Checkpoints, proposals and the KB all live inside the temp folder: the tracked
    # central KB is never touched. Model env vars must be set BEFORE maintain_graph is
    # imported, because the model is built at import time.
    os.environ['KB_CHECKPOINT_DB'] = str(work / 'checkpoints.sqlite')
    os.environ['KB_PROPOSALS_DIR'] = str(work / 'proposals')
    demo_kb = work / 'kb' / 'opkc.csv'
    os.environ['OPKC_KB_PATH'] = str(demo_kb)      # a throwaway KB, not the tracked central one
    if live:
        os.environ['KB_PROVIDER'] = args.provider
        if args.model:
            os.environ['KB_MODEL'] = args.model
        if args.verifier_provider:
            os.environ['KB_VERIFIER_PROVIDER'] = args.verifier_provider
        if args.verifier_model:
            os.environ['KB_VERIFIER_MODEL'] = args.verifier_model

    import scripted
    from agent.models import KBChangeProposal
    from agent import llm, settings
    import maintain_graph, run_maintenance
    importlib.reload(maintain_graph)
    importlib.reload(run_maintenance)

    if live:
        # Fail early with a clear message if a cloud provider has no key (same rule as the CLI).
        if args.provider in ('openai', 'anthropic') and not settings.api_key('main'):
            env = {'openai': 'OPENAI_API_KEY', 'anthropic': 'ANTHROPIC_API_KEY'}[args.provider]
            ap.error(f'No API key for --provider {args.provider}: set {env} (or KB_API_KEY), '
                     f'put it in agent/keys.py, or use --provider ollama for a local model.')
        print(f'Model: {llm.describe("main")}  |  verifier: {llm.describe("verifier")}  (LIVE)\n')
    else:
        print('Model: scripted (deterministic; pass --provider for a live model)\n')

    def propose(mg, study_id, reason):
        """Install the scripted proposal unless a live model is driving the run."""
        if live:
            return
        plan = scripted_plan(_sha(DATA))
        plan['study_id'] = study_id
        scripted.install(mg, [KBChangeProposal(action='recruit', extraction_plan=plan,
                                               reasoning_summary=reason, confidence=0.9)])

    make_empty_kb(demo_kb)
    from agent import database
    print(f'KB starts empty: {len(database.load_kb())} rows\n')

    run1 = work / 'run1'
    build_run(run1, '10.1234/demo', '10_1234_demo')
    propose(maintain_graph, 'Demo2026', 'New individual-level viral-load observations.')

    print('=' * 70, '\nRUN 1  (auto-approved)\n', '=' * 70, sep='')
    result = run_maintenance.run_screened(str(run1), '10.1234/demo', interactive=False)
    if result.get('__interrupt__'):
        thread = json.loads((run1 / 'reports' / 'paper_status_index.json').read_text())['10.1234/demo']['kb_thread_id']
        print(f'\n[auto-approving thread {thread}]')
        run_maintenance.resume(thread, 'approve')
    print(f'\nKB after run 1: {len(database.load_kb())} rows\n')

    run2 = work / 'run2'
    build_run(run2, '10.1234/demo2', '10_1234_demo2')
    propose(maintain_graph, 'Demo2026b', 'A second study with new observations.')

    print('=' * 70, '\nRUN 2  (interactive - you will be prompted)\n', '=' * 70, sep='')
    run_maintenance.run_screened(str(run2), '10.1234/demo2', interactive=True)
    print(f'\nKB after run 2: {len(database.load_kb())} rows')

    if args.keep:
        print(f'\nDemo folder kept at: {work}')
    else:
        shutil.rmtree(work, ignore_errors=True)
    print('\n(Demo used a throwaway KB; the central KB was never touched.)')


if __name__ == '__main__':
    main()
