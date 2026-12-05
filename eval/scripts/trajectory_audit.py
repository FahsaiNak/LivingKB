"""Audit how well the screening agents call tools, from a desk run's screening records.

    python -B eval/scripts/trajectory_audit.py desk/runs/2026-12-01_creation [--out DIR]

Only calls the model chose in its ReAct loop are scored (ids like reader-1-3, locator-d-2);
calls the pipeline code makes itself (locator-inspect-1, reader-provenance-..., ...) are
counted separately as `pipeline_calls`. Records written after the trajectory instrumentation
also carry `trajectories`, which add blocked repeats and why each loop stopped; for older
records the loop is rebuilt from tool_log and its stop reason is `unknown`.

Writes calls.csv (one row per agent call), runs.csv (one row per agent loop),
papers.csv (one row per paper) and summary.md (rates by agent and tool) to
eval/runs/<run name>_screening/trajectory_audit/; the run is only read. It needs no answer key:
it scores process, not agreement with the OPKC curators.
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'agents' / 'screening'))

# The id pattern of calls the model chose in its ReAct loop, shared with the agents' working memory.
from core.working_memory import REACT_ID  # noqa: E402

ERROR_KINDS = [
    ('no_match', r'^no match'),
    ('unknown_section', r'^no section'),
    ('unsupported_preview', r'^preview supports'),
    ('not_acquired', r'not an acquired artifact'),
    ('not_linked', r'not linked to this paper'),
    ('figure_not_found', r'caption not found'),
    ('missing_args', r'requires `'),
    ('bad_args', r'^bad arguments'),
    ('tool_unavailable', r'not available to'),
]


def _result(entry):
    r = entry.get('result')
    if isinstance(r, str):
        try:
            return json.loads(r)
        except ValueError:
            return r
    return r


def error_kind(entry):
    r = _result(entry)
    if not (isinstance(r, dict) and 'error' in r):
        return ''
    msg = str(r['error'])
    return next((kind for kind, pat in ERROR_KINDS if re.search(pat, msg)), 'other')


def cited_ids(obj, out=None):
    """Every tool_call_id the record cites as evidence (outside the logs themselves)."""
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ('tool_log', 'trajectories', 'trace'):
                continue
            if k in ('tool_call_id', 'context_tool_call_id') and isinstance(v, str):
                out.add(v)
            elif k in ('source_tool_call_ids', 'source_call_ids') and isinstance(v, list):
                out.update(x for x in v if isinstance(x, str))
            else:
                cited_ids(v, out)
    elif isinstance(obj, list):
        for v in obj:
            cited_ids(v, out)
    return out


def _key(entry):
    return entry['tool'], json.dumps(entry.get('args') or {}, sort_keys=True)


def audit_record(group, paper_id, rec):
    log = rec.get('tool_log') or []
    cited = cited_ids(rec)
    runs = defaultdict(list)  # (agent, attempt) -> calls in order
    pipeline = []
    for e in log:
        m = REACT_ID.match(e.get('id', ''))
        if m:
            runs[(m.group(1), m.group(2))].append(e)
        else:
            pipeline.append(e)
    trajectories = {(t['agent'], t['attempt']): t for t in rec.get('trajectories') or []}

    calls, run_rows, seen_by_agent = [], [], defaultdict(set)
    for (agent, attempt), entries in runs.items():
        seen_in_run, listed = set(), False
        rows = []
        for i, e in enumerate(entries):
            key, kind = _key(e), error_kind(e)
            r = _result(e)
            row = {
                'group': group, 'paper_id': paper_id, 'agent': agent, 'attempt': attempt,
                'call_id': e['id'], 'tool': e['tool'], 'args': key[1],
                'error_kind': kind,
                'empty_result': not kind and r in ([], {}, '', None),
                'repeat_in_run': key in seen_in_run,
                'repeat_from_earlier_run': key not in seen_in_run and key in seen_by_agent[agent],
                'cited': e['id'] in cited,
                'section_guess': kind == 'unknown_section' and not listed,
                'after_error': '',
            }
            if kind:
                nxt = entries[i + 1] if i + 1 < len(entries) else None
                row['after_error'] = ('stopped' if nxt is None
                                      else 'repeated_error' if error_kind(nxt)
                                      else 'fixed_same_tool' if nxt['tool'] == e['tool']
                                      else 'switched_tool')
            listed = listed or e['tool'] == 'list_sections'
            seen_in_run.add(key)
            rows.append(row)
        for e in entries:
            seen_by_agent[agent].add(_key(e))
        calls += rows
        traj = trajectories.get((agent, attempt), {})
        steps = traj.get('steps', [])
        run_rows.append({
            'group': group, 'paper_id': paper_id, 'agent': agent, 'attempt': attempt,
            'calls': len(rows),
            'errors': sum(bool(r['error_kind']) for r in rows),
            'repeats': sum(r['repeat_in_run'] or r['repeat_from_earlier_run'] for r in rows),
            'blocked_repeats': sum(s.get('outcome') == 'repeat_blocked' for s in steps),
            'served_repeats': sum(s.get('outcome') == 'repeat_served' for s in steps),
            'cited_calls': sum(r['cited'] for r in rows),
            'distinct_tools': len({r['tool'] for r in rows}),
            'stop': traj.get('stop', 'unknown'),
            'max_steps': traj.get('max_steps', ''),
        })

    n = len(calls)
    label = (rec.get('label') or {}).get('status') if isinstance(rec.get('label'), dict) else rec.get('label')
    paper = {
        'group': group, 'paper_id': paper_id, 'label': label,
        'agent_calls': n,
        'errors': sum(bool(c['error_kind']) for c in calls),
        'repeats': sum(c['repeat_in_run'] or c['repeat_from_earlier_run'] for c in calls),
        'blocked_repeats': sum(r['blocked_repeats'] for r in run_rows),
        'served_repeats': sum(r['served_repeats'] for r in run_rows),
        'cited_calls': sum(c['cited'] for c in calls),
        'error_rate': round(sum(bool(c['error_kind']) for c in calls) / n, 3) if n else '',
        'useful_rate': round(sum(c['cited'] for c in calls) / n, 3) if n else '',
        'runs': len(run_rows),
        'runs_hit_cap': sum(r['stop'] in ('max_steps', 'repeat_guard') for r in run_rows),
        'pipeline_calls': len(pipeline),
        'pipeline_errors': sum(bool(error_kind(e)) for e in pipeline),
    }
    return calls, run_rows, paper


def _write(path, rows):
    if not rows:
        return
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _pct(a, b):
    return f"{100 * a / b:.0f}%" if b else '-'


def summary(calls, runs, papers, crashed):
    lines = [f"# Tool-call audit\n",
             f"{len(papers)} papers, {len(runs)} agent loops, {len(calls)} agent-chosen calls; "
             f"{len(crashed)} papers crashed before a record: {', '.join(crashed) or 'none'}.\n",
             "`useful` = the call id is cited as evidence in the final record (a lower bound: facts "
             "replaced by a later attempt drop their citations).\n",
             "## By agent and tool\n",
             "| agent | tool | calls | error | repeat | useful | top error |",
             "|---|---|---:|---:|---:|---:|---|"]
    by = defaultdict(list)
    for c in calls:
        by[(c['agent'], c['tool'])].append(c)
    for (agent, tool), cs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        errs = Counter(c['error_kind'] for c in cs if c['error_kind'])
        top = ', '.join(f"{k} {v}" for k, v in errs.most_common(2))
        lines.append(f"| {agent} | {tool} | {len(cs)} | {_pct(sum(bool(c['error_kind']) for c in cs), len(cs))} "
                     f"| {_pct(sum(c['repeat_in_run'] or c['repeat_from_earlier_run'] for c in cs), len(cs))} "
                     f"| {_pct(sum(c['cited'] for c in cs), len(cs))} | {top} |")
    errs = [c for c in calls if c['error_kind']]
    lines += ["\n## After an error, the next call\n", "| outcome | n |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in Counter(c['after_error'] for c in errs).most_common()]
    sec = [c for c in errs if c['error_kind'] == 'unknown_section']
    lines.append(f"\n{len(sec)} unknown-section reads; {sum(c['section_guess'] for c in sec)} "
                 "made without calling list_sections earlier in the loop.")
    stops = Counter(r['stop'] for r in runs)
    lines += ["\n## How agent loops ended\n", "| stop | loops |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in stops.most_common()]
    lines += ["\n## Papers with the most failed calls\n", "| paper | label | calls | errors | repeats | useful |",
              "|---|---|---:|---:|---:|---:|"]
    for p in sorted(papers, key=lambda p: -p['errors'])[:15]:
        lines.append(f"| {p['group']}/{p['paper_id']} | {p['label']} | {p['agent_calls']} | {p['errors']} "
                     f"| {p['repeats']} | {p['cited_calls']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run', type=Path, help='desk run directory (searched for */screening.json)')
    ap.add_argument('--out', type=Path, help='output directory (default: eval/runs/<run name>_screening/trajectory_audit)')
    a = ap.parse_args()
    calls, runs, papers, crashed = [], [], [], []
    for f in sorted(a.run.rglob('screening.json')):
        d = json.loads(f.read_text())
        group = f.parent.parent.relative_to(a.run).as_posix()
        if not d.get('record'):
            crashed.append(f"{group}/{f.parent.name}")
            continue
        c, r, p = audit_record(group, f.parent.name, d['record'])
        calls += c
        runs += r
        papers.append(p)
    out = a.out or ROOT / 'eval/runs' / f'{a.run.name}_screening' / 'trajectory_audit'
    out.mkdir(parents=True, exist_ok=True)
    _write(out / 'calls.csv', calls)
    _write(out / 'runs.csv', runs)
    _write(out / 'papers.csv', papers)
    (out / 'summary.md').write_text(summary(calls, runs, papers, crashed))
    print(f"{len(papers)} papers, {len(calls)} agent calls -> {out}")


if __name__ == '__main__':
    main()
