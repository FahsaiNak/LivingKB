#!/usr/bin/env python3
"""Write a curator review file for a desk run: every FINAL label that differs from the human label.

For each paper it shows the agent's decision, the rule and deciding facts with their evidence,
the data sources it found, and a curator section (decision checklist + comment) to fill in.
Human DIGESTED counts as DE, as in the run evaluation. Labels the agent cannot produce in the
run's mode (IDED, MA; DAI without a KB index) are flagged as structural.

    .venv/bin/python scripts/label_disagreements.py screening/outputs/desk/opkc_v3
"""
import argparse
import collections
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'screening'))
from core.task_report import LABELS, _clean, _source_text  # noqa: E402

RULE_FACTS = {'R1:': ['in_domain'], 'R1b': ['granularity'], 'R2': ['empirical'], 'R3': ['kb_relation'],
              'R4': ['data_exists', 'access'], 'R5': ['data_exists', 'access'], 'R6': ['data_exists'],
              'R7': ['data_exists']}
FACT_NAMES = {'in_domain': 'in domain', 'empirical': 'empirical data', 'granularity': 'individual longitudinal data',
              'data_exists': 'data exist', 'access': 'access', 'kb_relation': 'relation to knowledge base'}
HUMAN_MEANING = {**LABELS, 'DIGESTED': 'already digested into the knowledge base (scored as DE)',
                 'IDED': 'curation status the agent cannot produce', 'MA': 'curation status the agent cannot produce'}


def reference(label):
    return 'DE' if label == 'DIGESTED' else label


def structural_note(human, creation):
    if human in ('IDED', 'MA'):
        return f'`{human}` is a curation status, not a label the screening rules can derive.'
    if human == 'DAI' and creation:
        return 'This run is in creation mode (no KB index), so DAI is impossible; DE is the closest the agent can give.'
    if human == 'DME':
        return 'The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.'
    return ''


def tool_summary(call):
    args = {k: v for k, v in (call.get('args') or {}).items() if v not in ('', None, [], {})}
    brief = ', '.join(f'{k}={_clean(v, 60)}' for k, v in list(args.items())[:3])
    result = call.get('result') or {}
    if isinstance(result, dict):
        outcome = result.get('error') or result.get('status') or result.get('reason') or _clean(json.dumps(result), 120)
    else:
        outcome = _clean(result, 120)
    return f"`{call['tool']}({brief})` → {_clean(outcome, 160)}"


def fact_lines(fact, data, calls):
    lines = [f"- **{FACT_NAMES.get(fact, fact)} = {data.get('value')}** ({data.get('owner', '?')})"]
    for ev in (data.get('evidence') or [])[:3]:
        if ev.get('quote'):
            where = f" — *{_clean(ev.get('section'), 60)}*" if ev.get('section') else ''
            lines.append(f"  - \"{_clean(ev['quote'], 300)}\"{where}")
        elif ev.get('tool_call_id') in calls:
            lines.append(f"  - {tool_summary(calls[ev['tool_call_id']])}")
    return lines


def paper_section(entry, name, row, human, creation):
    rec = row['record']
    label = rec['label']
    final = rec.get('final_label')
    title = _clean((rec.get('paper') or {}).get('title') or row.get('doi'), 140)
    calls = {c['id']: c for c in rec.get('tool_log', [])}
    out = ['', '---', '', f'## {entry} · {name or row["doi"]}', '', f'*{title}*', '',
           f"[{row['doi']}](https://doi.org/{row['doi']}) · entry `{entry}.json`", '',
           '| | Label | Meaning |', '|---|---|---|',
           f"| Human (OPKC) | `{human}` | {HUMAN_MEANING.get(human, '')} |",
           f"| Agent (final) | `{final}` | {LABELS.get(final, '')} |", '',
           f"**Rule:** {_clean(label.get('rule'))}"]
    signals = (rec.get('confidence') or {}).get('signals') or {}
    if signals:
        out[-1] += f" · Critic agreed: {'yes' if signals.get('critic_agreed') else 'no'} · replans: {signals.get('replans', 0)}"
    note = structural_note(human, creation)
    if note:
        out += ['', f'> {note}']
    rule = label.get('rule') or ''
    deciding = next((facts for prefix, facts in RULE_FACTS.items() if rule.startswith(prefix)), [])
    facts = rec.get('facts') or {}
    if deciding:
        out += ['', '**Why the agent decided this** (deciding facts and their evidence)', '']
        for fact in deciding:
            if fact in facts:
                out += fact_lines(fact, facts[fact], calls)
    others = [f for f in FACT_NAMES if f in facts and f not in deciding and facts[f].get('value') not in (None, 'unknown')]
    if others:
        out += ['', '**Other facts:** ' + '; '.join(f"{FACT_NAMES[f]} = {facts[f]['value']}" for f in others)]
    sources = (rec.get('data_access') or {}).get('sources') or []
    if sources:
        out += ['', '**Data sources found:**'] + [f'- {_source_text(s)}' for s in sources[:5]]
    missing = [k for k, v in (rec.get('necessary_fields') or {}).items() if v == 'missing']
    if missing:
        out += ['', '**Required fields not established:** ' + ', '.join(f'`{m}`' for m in missing)]
    out += ['', '### Curator review', '',
            f'- [ ] Agree with the agent (`{final}`)',
            f'- [ ] Agree with the human label (`{human}`)',
            '- [ ] Other label: `____`',
            '- [ ] The screening rules need changing for papers like this', '',
            '**Comment / evidence** (why, with a quote, figure or table if possible):', '',
            '> ', '',
            '**Reviewer / date:** ']
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run', type=Path)
    ap.add_argument('--human-labels', type=Path, default=REPO / 'screening/fixtures/opkc/human_labels.json')
    ap.add_argument('--names', type=Path, default=REPO / 'retrieval/fixtures/opkc/opkc_papers.csv')
    ap.add_argument('--output', type=Path, help='default: <run>/label_disagreements.md')
    args = ap.parse_args()
    run = args.run.resolve()
    human = json.loads(args.human_labels.read_text())
    names = {r['doi'].lower(): r.get('name', '') for r in csv.DictReader(args.names.open())} if args.names.exists() else {}
    config = json.loads((run / 'run_configuration.json').read_text()) if (run / 'run_configuration.json').exists() else {}
    creation = config.get('kb_mode', 'creation') == 'creation'
    papers, finalized = [], 0
    for path in sorted(run.glob('[0-9][0-9][0-9].json')):
        row = json.loads(path.read_text())
        rec = row.get('record') or {}
        final, label = rec.get('final_label'), human.get(row.get('doi'))
        if not final:
            continue
        finalized += 1
        if label and final != reference(label):
            papers.append((path.stem, names.get(row['doi'].lower(), ''), row, label))
    order = {'DE': 0, 'DIGESTED': 0, 'DE-NEA': 1, 'MO': 2, 'NA': 3, 'DAI': 4, 'DME': 5, 'IDED': 6, 'MA': 6}
    papers.sort(key=lambda p: (order.get(p[3], 9), p[0]))
    pairs = collections.Counter((p[3], p[2]['record']['final_label']) for p in papers)
    lines = [f'# Label disagreements: {run.name}', '',
             f'{len(papers)} of {finalized} finalized papers have a final label that differs from the OPKC human label '
             f'(human DIGESTED counts as DE). Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC.', '',
             '> For each paper, tick one decision box and explain in the comment, ideally with a quote, figure or table.',
             '> "The screening rules need changing" flags a scope or rule question rather than a one-off error.', '',
             '## Summary', '', '| Human | Agent final | Papers |', '|---|---|---|']
    lines += [f'| `{h}` | `{a}` | {n} |' for (h, a), n in sorted(pairs.items(), key=lambda x: -x[1])]
    lines += ['', '## Contents', '']
    for entry, name, row, label in papers:
        heading = f'{entry} · {name or row["doi"]}'
        anchor = re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-')
        lines.append(f"- [{heading}](#{anchor}): human `{label}` → agent `{row['record']['final_label']}`")
    for entry, name, row, label in papers:
        lines += paper_section(entry, name, row, label, creation)
    out = args.output or run / 'label_disagreements.md'
    out.write_text('\n'.join(lines).rstrip() + '\n')
    print(f'Wrote {len(papers)} papers to {out}', file=sys.stderr)


if __name__ == '__main__':
    main()
