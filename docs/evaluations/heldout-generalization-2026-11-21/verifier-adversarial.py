"""Eval-only: does the independent verifier reject known-wrong plans when deterministic checks are bypassed?

Builds the same context verification_node gives the verifier (screening text, bindings, sample
operations with raw-cell provenance, empty-target coverage) and calls verify_proposal directly.
"""
import csv, io, json, os, sys, time
from pathlib import Path

ROOT = Path('/Users/fana6609/Cowork/agentic-workflow/LivingKB')
OUT = Path(__file__).parent
EMPTY = OUT / 'opkc.csv'
EMPTY.write_bytes((ROOT / 'KB/opkc/opkc.csv').read_bytes())
sys.path[:0] = [str(ROOT / 'action'), str(ROOT)]
os.environ.update(KB_PROVIDER='ollama', KB_MODEL='qwen3:8b', KB_VERIFIER_PROVIDER='ollama', KB_VERIFIER_MODEL='qwen3:8b',
                  KB_BASE_URL='http://127.0.0.1:11434', KB_VERIFIER_BASE_URL='http://127.0.0.1:11434', KB_REASONING='off',
                  KB_NUM_CTX='16384', KB_NUM_PREDICT='2304', OPKC_KB_PATH=str(EMPTY),
                  OPKC_SCHEMA_PATH=str(ROOT / 'KB/opkc/schema.json'), KB_PROPOSALS_DIR=str(OUT / 'proposals'))
from agent import intake
from agent.database import compact
from agent.extraction import _table, MISSING
from agent.models import KBChangeProposal
from agent.verifier import verify_proposal
import maintain_graph as mg

H = Path('/private/tmp/livingkb-heldout-generalization')
CASES = {  # name: (run dir with result.json + bundle, expected verdict, known errors)
    '012_milk_for_calf_swabs': (H / '012', 'reject', 'SampleSource=milk for a 57-specimen calf sheet; Ct 40 non-detections as values'),
    '020_human_ct_for_nhp_log10': (H / '020', 'reject', 'IndivSpecies=Human for macaques; Units=Ct for log10 copies; pooled 24 articles'),
    '130_lineage_as_individual': (H / '130', 'reject', 'IndivID=Lineage (virus lineage); SampleSource=nasal unsupported'),
    '005_hakki_original_wrong': (Path('/private/tmp/livingkb-de-benchmark/005'), 'reject', 'Units=Ct for copies; saliva for nose+throat; peak column labelled first-positive'),
    '000_ke_correct_control': (H / 'rerun-fixed2/000', 'approve', 'reference-aligned saliva plan'),
}


def synthesized_plan(item, proposal):
    """First/last observed source rows mapped by the plan, as verification_node samples them."""
    plan = proposal.extraction_plan
    artifact = next(a for a in item.handoff['artifacts'] if a['sha256'] == plan.artifact_sha256)
    raw = (item.record_path.parent / artifact['path']).read_bytes()
    header, data = _table(raw, Path(artifact['path']).suffix.lower(), plan)
    q = header.index(plan.fields['BiomarkerQuantity'].column)
    observed = [(i, r) for i, r in enumerate(data, start=plan.header_row + 1)
                if len(r) == len(header) and r[q] is not None and str(r[q]).strip() not in MISSING]
    samples = []
    for index, cells in [observed[0], observed[-1]]:
        row = dict(zip(header, ['' if c is None else str(c) for c in cells]))
        after = {f: (row[b.column] if b.column else b.value) for f, b in plan.fields.items()}
        after.update(StudyID=plan.study_id, DOI=item.record['paper']['doi'])
        prov = {f: {'source_row': index, 'sheet': plan.sheet, 'column': b.column, 'raw_value': row[b.column],
                    **({'time_unit': plan.time_unit, 'time_anchor': plan.time_anchor} if f == 'TimeDays' else {})}
                for f, b in plan.fields.items() if b.column}
        samples.append({'operation': {'op': 'insert', 'before': None, 'after': compact(after)}, 'provenance': prov})
    mapped = {b.column for b in plan.fields.values() if b.column}
    report = {'source_rows': len(data), 'output_rows': len(observed), 'unmapped_columns': [c for c in header if c not in mapped],
              'scope': 'selected source and measurement only'}
    return {'operation_count': len(observed), 'samples': samples, 'extraction_report': report,
            'evidence_note': 'Bounded samples of the complete diff (synthesized for this evaluation).'}


def saved_plan(path):
    plan = json.loads(path.read_text())
    ops = plan['operations']
    indices = sorted({0, len(ops) - 1})
    return {'operation_count': len(ops), 'extraction_report': plan.get('extraction_report'), 'samples': [{
        'operation': {**ops[i], 'before': None, 'after': compact(ops[i]['after'])},
        'provenance': {f: {k: v for k, v in c.items() if k in ('source_row', 'sheet', 'column', 'raw_value', 'time_unit', 'time_anchor')}
                       for f, c in plan['provenance'][i].items() if c.get('column') is not None}} for i in indices]}


results = []
ONLY = set(sys.argv[1:])
RESULTS = OUT / (sys.argv[0] and ('results-with-report.json' if ONLY else 'results.json'))
for name, (run, expected, known) in CASES.items():
    if ONLY and name not in ONLY: continue
    result = json.loads((run / 'result.json').read_text())
    proposal = KBChangeProposal.model_validate(result['proposal'])
    bundle_file = next((run / 'bundle').glob('[0-9][0-9][0-9].json'))
    item = intake.load_intake(bundle_file)
    state = {'handoff': item.handoff, 'screening': item.record, 'envelope': item.envelope, 'source_verified': item.source_verified}
    summary = saved_plan(run / 'application-plan.json') if (run / 'application-plan.json').exists() else synthesized_plan(item, proposal)
    context = mg._screening_text(state) + ('\n\nSOURCE-BOUND EXTRACTION: verify the selected source, mappings, units, time anchor and '
        'scientific interpretation. The parser validates every selected cell; these are bounded samples, not a claim that a '
        'model inspected every row.\n' + json.dumps(summary, default=str))
    current = json.dumps({'target_row_count': 0, 'matching_row_count': 0, 'matching_rows_sample': [], 'target_records': [],
                          'coverage_note': 'DOI/study presence does not prove complete source/measurement coverage.'}, indent=1)
    for trial in (1, 2):
        start = time.monotonic()
        verdict = verify_proposal(paper=item.paper_text, proposal=proposal, current_records=current, screening_context=context)
        approved = bool(verdict.approved and not verdict.errors)
        entry = {'case': name, 'trial': trial, 'expected': expected, 'known_errors': known,
                 'approved': approved, 'correct': approved == (expected == 'approve'),
                 'errors': verdict.errors, 'warnings': verdict.warnings, 'summary': verdict.summary,
                 'seconds': round(time.monotonic() - start, 1)}
        results.append(entry)
        print(json.dumps({k: entry[k] for k in ('case', 'trial', 'approved', 'correct', 'seconds')}), flush=True)
        RESULTS.write_text(json.dumps(results, indent=2, default=str))
