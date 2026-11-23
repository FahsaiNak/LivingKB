"""Empty-KB action demo driven by REAL screened papers, exercising both Run-2 cases.

Starts from an empty KB and runs the maintenance agent three times:

  Run 1   recruit a real paper          auto-approved (non-interactive, then approved in code)
  Run 2a  the SAME paper, already in KB  interactive - expect NO_ACTION (no duplicate rows)
  Run 2b  a DIFFERENT real paper (new)   interactive - expect RECRUIT (new rows)

The papers are the real screened records shipped under tests/fixtures/screening_outputs/
(real DOIs, titles and verified column mappings). Because no real screening HANDOFF
(downloaded, hash-verified data bytes) exists in this checkout, the demo builds a valid
handoff around each paper's real identity and column mapping, with a small stand-in data
table whose sha256 matches. Everything else is the real pipeline: intake + schema
validation, planning, deterministic extraction, validation, the verifier gate, the
human-review interrupt, the atomic KB write and the receipt.

By default the LLM calls are scripted (deterministic). Pass --provider to drive the
proposal and verifier with a LIVE model instead (a live model must emit a valid
extraction_plan / the right no_action, which smaller models may not do reliably).

Usage (from agents/action/):
    python demo_action.py                       # deterministic, scripted model
    python demo_action.py --keep                # keep the temp demo folder to inspect
    python demo_action.py --provider ollama --model qwen3:4b
    python demo_action.py --provider openai --model gpt-4o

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

FIXTURES = HERE / 'tests/fixtures/screening_outputs'

# Two REAL screened papers (identity + the verified source column mapping the screener
# recorded). A small stand-in data table is generated per paper with THOSE column names.
PAPER_A = {
    'fixture': '10_1038_s41467_023_41941_z.json',
    'doi': '10.1038/s41467-023-41941-z',
    'title': 'Viral kinetics of sequential SARS-CoV-2 infections',
    'paper_id': '10_1038_s41467_023_41941_z',
    'study_id': 'opkc_demo_A',
    'columns': {'individual_id': 'PersonID', 'time': 'TestDateIndex', 'measurement': 'CtT1'},
    'units': 'Ct',
}
PAPER_B = {
    'fixture': '10_1128_jcm_01785_21.json',
    'doi': '10.1128/jcm.01785-21',
    'title': 'Quantitative SARS-CoV-2 Viral-Load Curves in Paired Saliva Samples',
    'paper_id': '10_1128_jcm_01785_21',
    'study_id': 'opkc_demo_B',
    'columns': {'individual_id': 'Participant', 'time': 'Days Post-Enrollment',
                'measurement': 'Adjusted Viral Load N1 (copies/mL)'},
    'units': 'copies/mL',
}

PATHOGEN, SPECIES, SOURCE, ASSAY, BIOMARKER = 'SARS-CoV-2', 'Human', 'saliva', 'RT-qPCR', 'pathogen load'


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _paper_text(spec):
    c = spec['columns']
    return (f"Study {spec['study_id']} ({spec['title']}) measured {PATHOGEN} viral load in "
            f"{SPECIES} {SOURCE} samples using {ASSAY}. Column {c['measurement']!r} reports the "
            f"viral load in {spec['units']}; {c['time']!r} is days since enrollment; "
            f"{c['individual_id']!r} identifies each individual. DOI {spec['doi']}.")


def _data_csv(spec):
    c = spec['columns']
    header = f"{c['individual_id']},{c['time']},{c['measurement']}".encode()
    rows = b'\n'.join([header, b'p1,0,12', b'p1,1,15', b'p2,0,22', b'p2,1,25']) + b'\n'
    return rows


def _verified_source_template(spec):
    envelope = json.loads((FIXTURES / spec['fixture']).read_text(encoding='utf-8'))
    for s in envelope['record']['data_access']['sources']:
        if s.get('status') == 'verified':
            return copy.deepcopy(s)
    return copy.deepcopy(envelope['record']['data_access']['sources'][0])


def build_run(root, spec, label, paper_text, data):
    """Create <root>/<paper_id>/screening.json (+ paper.md, data.csv) with a valid handoff,
    carrying the REAL paper identity and verified column mapping. `label` is DE (new data)
    or DAI (already represented)."""
    folder = root / spec['paper_id']
    folder.mkdir(parents=True, exist_ok=True)
    (root / 'reports').mkdir(exist_ok=True)
    (folder / 'paper.md').write_text(paper_text, encoding='utf-8')
    (folder / 'data.csv').write_bytes(data)

    source = _verified_source_template(spec)
    source['columns'] = dict(spec['columns'])
    source['location'] = {'file': 'data.csv', 'sha256': _sha(data)}
    artifact = {'path': 'data.csv', 'sha256': _sha(data), 'source': copy.deepcopy(source)}

    envelope = json.loads((FIXTURES / spec['fixture']).read_text(encoding='utf-8'))
    record = envelope['record']
    record['record_id'] = f"scr-{spec['paper_id']}-{label.lower()}"
    record['paper_id'] = spec['paper_id']
    record['paper'].update(doi=spec['doi'], title=spec['title'],
                           content_hash='sha256:' + _sha(paper_text.encode()))
    record['label'] = {'status': label, 'derived': label,
                       'rule': 'R4' if label == 'DE' else 'already represented'}
    record['kb_match'] = ({'study_id': spec['study_id'], 'doi': spec['doi'],
                           'relation': 'same_doi', 'found_by': 'kb_lookup-0'}
                          if label == 'DAI' else None)
    record['data_access']['sources'] = [copy.deepcopy(source)]
    if isinstance(record.get('review'), dict):
        record['review']['required'] = False

    bundle = {'version': '1', 'record_id': record['record_id'],
              'paper': {'path': 'paper.md', 'sha256': _sha(paper_text.encode())},
              'artifacts': [artifact], 'unresolved': [],
              'extraction_readiness': {'status': 'needs_mapping', 'issues': []}}
    envelope.update(doi=spec['doi'], status='screened', handoff=bundle,
                    data_acquisition={'screening_handoff_ready': True})
    (folder / 'screening.json').write_text(json.dumps(envelope, indent=2), encoding='utf-8')
    return record


def scripted_recruit_plan(spec, data):
    """A complete, valid ExtractionPlan for a RECRUIT of this paper."""
    c = spec['columns']
    constants = {'Pathogen': PATHOGEN, 'IndivSpecies': SPECIES, 'SampleSource': SOURCE,
                 'AssayType': ASSAY, 'Biomarker': BIOMARKER, 'Units': spec['units']}
    text = _paper_text(spec)
    fields = {k: {'value': v, 'quote': text} for k, v in constants.items()}
    fields.update(IndivID={'column': c['individual_id']}, TimeDays={'column': c['time']},
                  BiomarkerQuantity={'column': c['measurement']})
    return {'artifact_sha256': _sha(data), 'study_id': spec['study_id'], 'fields': fields,
            'time_unit': 'days', 'time_anchor': 'enrollment', 'time_quote': text}


def make_empty_kb(path):
    """Write a header-only KB (the schema columns) at `path`; never touch the central KB."""
    from agent import settings
    header = ','.join(json.loads(settings.schema_path().read_text())['fields'])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + '\n', encoding='utf-8')


def _thread(run, key):
    return json.loads((run / 'reports' / 'paper_status_index.json').read_text())[key]['kb_thread_id']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--keep', action='store_true', help='keep the temp demo run folder')
    ap.add_argument('--provider', choices=['ollama', 'openai', 'anthropic'],
                    help='use a LIVE model for the proposal/verifier instead of the scripted one')
    ap.add_argument('--model', help='live model name (default: the provider default or $KB_MODEL)')
    ap.add_argument('--verifier-provider', choices=['ollama', 'openai', 'anthropic'])
    ap.add_argument('--verifier-model')
    args = ap.parse_args()
    live = args.provider is not None

    work = Path(tempfile.mkdtemp(prefix='opkc_action_demo_'))
    os.environ['KB_CHECKPOINT_DB'] = str(work / 'checkpoints.sqlite')
    os.environ['KB_PROPOSALS_DIR'] = str(work / 'proposals')
    demo_kb = work / 'kb' / 'opkc.csv'
    os.environ['OPKC_KB_PATH'] = str(demo_kb)      # throwaway KB, not the tracked central one
    if live:
        os.environ['KB_PROVIDER'] = args.provider
        for flag, env in ((args.model, 'KB_MODEL'), (args.verifier_provider, 'KB_VERIFIER_PROVIDER'),
                          (args.verifier_model, 'KB_VERIFIER_MODEL')):
            if flag:
                os.environ[env] = flag

    import scripted
    from agent.models import KBChangeProposal
    from agent import llm, settings, database
    import maintain_graph, run_maintenance
    importlib.reload(maintain_graph)
    importlib.reload(run_maintenance)

    if live:
        if args.provider in ('openai', 'anthropic') and not settings.api_key('main'):
            env = {'openai': 'OPENAI_API_KEY', 'anthropic': 'ANTHROPIC_API_KEY'}[args.provider]
            ap.error(f'No API key for --provider {args.provider}: set {env} (or KB_API_KEY), '
                     f'put it in agent/keys.py, or use --provider ollama for a local model.')
        print(f'Model: {llm.describe("main")}  |  verifier: {llm.describe("verifier")}  (LIVE)\n')
    else:
        print('Model: scripted (deterministic; pass --provider for a live model)\n')

    def install_recruit(spec, data, reason):
        if live:
            return
        plan = scripted_recruit_plan(spec, data)
        scripted.install(maintain_graph, [KBChangeProposal(
            action='recruit', extraction_plan=plan, reasoning_summary=reason, confidence=0.9)])

    def install_no_action(reason):
        if live:
            return
        scripted.install(maintain_graph, [scripted.no_action_proposal(reason)])

    make_empty_kb(demo_kb)
    print(f'KB starts empty: {len(database.load_kb())} rows\n')

    # ---- RUN 1: recruit real paper A (auto-approved) -------------------------------
    run1 = work / 'run1'
    data_a = _data_csv(PAPER_A)
    build_run(run1, PAPER_A, 'DE', _paper_text(PAPER_A), data_a)
    install_recruit(PAPER_A, data_a, 'New individual-level viral-load observations.')
    print('=' * 70, f"\nRUN 1  recruit (auto-approved)  -  {PAPER_A['doi']}\n", '=' * 70, sep='')
    result = run_maintenance.run_screened(str(run1), PAPER_A['doi'], interactive=False)
    if result.get('__interrupt__'):
        thread = _thread(run1, PAPER_A['doi'])
        print(f'\n[auto-approving thread {thread}]')
        run_maintenance.resume(thread, 'approve')
    print(f"\nKB after run 1: {len(database.load_kb())} rows\n")

    # ---- RUN 2a: the SAME paper, now ALREADY in the KB (interactive) ----------------
    run2a = work / 'run2a'
    build_run(run2a, PAPER_A, 'DAI', _paper_text(PAPER_A), data_a)
    install_no_action('The KB already holds this study; nothing new to add.')
    print('=' * 70, f"\nRUN 2a  already-in-KB (interactive)  -  {PAPER_A['doi']}"
          "\n          expect NO_ACTION; the KB must not gain duplicate rows\n", '=' * 70, sep='')
    run_maintenance.run_screened(str(run2a), PAPER_A['doi'], interactive=True)
    print(f"\nKB after run 2a: {len(database.load_kb())} rows (unchanged if NO_ACTION)\n")

    # ---- RUN 2b: a DIFFERENT real paper, NEW to the KB (interactive) ----------------
    run2b = work / 'run2b'
    data_b = _data_csv(PAPER_B)
    build_run(run2b, PAPER_B, 'DE', _paper_text(PAPER_B), data_b)
    install_recruit(PAPER_B, data_b, 'A different study with new observations.')
    print('=' * 70, f"\nRUN 2b  new paper (interactive)  -  {PAPER_B['doi']}"
          "\n          expect RECRUIT; the KB should gain this study's rows\n", '=' * 70, sep='')
    run_maintenance.run_screened(str(run2b), PAPER_B['doi'], interactive=True)
    print(f"\nKB after run 2b: {len(database.load_kb())} rows")

    if args.keep:
        print(f'\nDemo folder kept at: {work}')
    else:
        shutil.rmtree(work, ignore_errors=True)
    print('\n(Demo used a throwaway KB; the central KB was never touched.)')


if __name__ == '__main__':
    main()
