"""Compare a run's action proposals with OPKC's curated rows (the answer key).

    python eval/scripts/compare_opkc.py desk/runs/<run> [--opkc /path/to/OPKC/output/combined_cleaned_data_published.csv]

For every paper in the run's status index it reports: our action outcome; OPKC's study (matched by
DOI); row and individual counts; agreement of the constant fields (after normalizing both sides through
the KB vocabulary); and, for rows matched on (IndivID, TimeDays), the share whose BiomarkerQuantity
agrees. Writes eval/runs/<run name>/opkc_comparison.md and .json; the run itself is only read.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_RUNS = ROOT / 'eval' / 'runs'
sys.path.insert(0, str(ROOT))
from agents.common.vocabulary import canonical_value  # noqa: E402

DEFAULT_OPKC = Path('/scratch/alpine/fana6609/OPKC/output/combined_cleaned_data_published.csv')
CLOSE = 0.02
CONSTANTS = ('Pathogen', 'IndivSpecies', 'AssayType', 'Biomarker', 'Units', 'SampleSource')



def _norm_doi(text):
    text = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', str(text or '').strip()).lower()
    return re.sub(r'v\d+$', '', text)


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _norm(field, value):
    value = '' if value is None or (isinstance(value, float) and value != value) else str(value).strip()
    return canonical_value(field, value).casefold() if value else ''


def _top(values):
    counts = Counter(v for v in values if v)
    return counts.most_common(1)[0][0] if counts else ''


def compare(ours, theirs):
    """ours/theirs: lists of row dicts for one paper."""
    out = {'rows': (len(ours), len(theirs)),
           'individuals': (len({str(r.get('IndivID')) for r in ours}), len({str(r.get('IndivID')) for r in theirs}))}
    fields = {}
    for field in CONSTANTS:
        a, b = _top(_norm(field, r.get(field)) for r in ours), _top(_norm(field, r.get(field)) for r in theirs)
        fields[field] = {'ours': a, 'opkc': b, 'agree': bool(a) and a == b}
    out['fields'] = fields

    def key(r):
        t = _num(r.get('TimeDays'))
        return (str(r.get('IndivID')).strip(), round(t, 2) if t is not None else None)
    index = {}
    for r in theirs:
        index.setdefault(key(r), []).append(_num(r.get('BiomarkerQuantity')))
    matched = agree = close = 0
    for r in ours:
        values = index.get(key(r))
        if not values:
            continue
        matched += 1
        q = _num(r.get('BiomarkerQuantity'))
        if q is not None and any(v is not None and abs(v - q) <= 1e-6 * max(1, abs(v)) for v in values):
            agree += 1
        # Within 2%: the same measurement from a different data release or rounding (Wongnak2024).
        if q is not None and any(v is not None and abs(v - q) <= CLOSE * max(1, abs(v)) for v in values):
            close += 1
    out['matched_rows'] = matched
    out['value_agreement'] = round(agree / matched, 3) if matched else None
    out['close_agreement'] = round(close / matched, 3) if matched else None
    out['key_coverage'] = round(matched / len(ours), 3) if ours else None
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('run', type=Path)
    ap.add_argument('--opkc', type=Path, default=DEFAULT_OPKC)
    ap.add_argument('--out', type=Path, default=None, help='output folder (default eval/runs/<run name>)')
    args = ap.parse_args()
    out = args.out or EVAL_RUNS / args.run.name
    out.mkdir(parents=True, exist_ok=True)
    import pandas as pd
    opkc = pd.read_csv(args.opkc, low_memory=False)
    opkc['_doi'] = opkc['DOI'].map(_norm_doi)
    reports = args.run / 'reports'
    index = json.loads((reports / 'paper_status_index.json').read_text())
    results = {}
    for doi, row in sorted(index.items()):
        theirs_frame = opkc[opkc['_doi'] == _norm_doi(doi)]
        item = {'status': row.get('processing_status'), 'opkc_studies': sorted(theirs_frame['StudyID'].unique().tolist())}
        ours, decisions = [], []
        # Every measurement stream of the paper (one proposal each), or the paper's single proposal.
        paths = {st.get('kb_proposal_path') for st in (row.get('streams') or {}).values()} | {row.get('kb_proposal_path')}
        for path in sorted(p for p in paths if p):
            path = Path(path) if Path(path).is_absolute() else ROOT / 'agents/action' / path
            attempt = path.name.rsplit('-', 1)[0]
            later = sorted(path.parent.glob(f'{attempt}-*.json'), key=lambda f: f.stat().st_mtime)
            if later:
                proposal = json.loads(later[-1].read_text())
                decisions.append(proposal.get('decision'))
                ours += [op.get('after') or {} for op in (proposal.get('application_plan') or {}).get('operations') or []]
        if decisions:
            item['decision'] = ', '.join(sorted(set(d for d in decisions if d)))
            item['streams'] = len(decisions)
        if ours and len(theirs_frame):
            item.update(compare(ours, theirs_frame.to_dict('records')))
        else:
            item['rows'] = (len(ours), len(theirs_frame))
        results[doi] = item
    (out / 'opkc_comparison.json').write_text(json.dumps(results, indent=2, default=str) + '\n')
    lines = [f'# OPKC comparison: {args.run.name}', '',
             f'Answer key: `{args.opkc}`. Constant fields are compared after normalizing both sides through the '
             'KB vocabulary; values are matched on (IndivID, TimeDays).', '',
             '| Paper | OPKC study | Our outcome | Rows ours / OPKC | Indiv ours / OPKC | Fields agreeing | Key coverage | Value agreement (exact / within 2%) |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for doi, item in results.items():
        f = item.get('fields') or {}
        agree = f"{sum(v['agree'] for v in f.values())}/{len(f)}" if f else '—'
        lines.append(f"| {doi} | {', '.join(item['opkc_studies']) or '—'} | {item.get('decision') or item['status']} | "
                     f"{item['rows'][0]} / {item['rows'][1]} | "
                     f"{'/'.join(map(str, item['individuals'])) if item.get('individuals') else '—'} | {agree} | "
                     f"{item.get('key_coverage') if item.get('key_coverage') is not None else '—'} | "
                     + (f"{item['value_agreement']} / {item['close_agreement']}" if item.get('value_agreement') is not None else '—')
                     + ' |')
    lines += ['', '## Field disagreements', '']
    for doi, item in results.items():
        for field, v in (item.get('fields') or {}).items():
            if not v['agree']:
                lines.append(f"- {doi} · {field}: ours `{v['ours'] or '—'}` vs OPKC `{v['opkc'] or '—'}`")
    (out / 'opkc_comparison.md').write_text('\n'.join(lines) + '\n')
    print('wrote', out / 'opkc_comparison.md')


if __name__ == '__main__':
    main()
