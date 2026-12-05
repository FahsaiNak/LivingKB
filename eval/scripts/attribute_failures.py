"""Attribute each wrong screening label to the step that caused it.

    python -B eval/scripts/attribute_failures.py desk/runs/2026-12-01_creation [--opkc DIR] [--out DIR]

The answer key is the OPKC curators' label (as in score_screening.py; DIGESTED is expected as DE, or DAI
when the run had the OPKC KB loaded,
DAI / IDed / unlisted papers are not scored). For every paper whose label differs, the curator label
is turned into the fact values it implies, and each agent fact outside them is traced back through
the record:

  acquisition  the curator's data source failed to download or inspect (host, 404, browser challenge)
  tool_error   the key evidence was never fetched and the owning agent's tool calls failed on the way
  retrieval    the key evidence was never fetched and no tool failed: the agent did not look there
  handoff      another agent or a pipeline step fetched the key evidence, but never the agent that owns the fact
  truncated    a tool fetched the key evidence but it fell outside the 600-character window the model is shown
  reasoning    the model was shown the key evidence (or code offered it) and still set the wrong value
  unreferenced code finds no key evidence to check against (attribution needs a curator reference)

When every fact fits the curator label, the label came from later checks:
  grounding    the verifier rejected the evidence for a fact whose value was right
  curator_check the agent verified public data for a paper the curators left as DME: check by hand which is right
  decision     facts and evidence stood, but the label rules / required fields / KB checks gave another label

Key evidence: for in_domain / empirical / granularity, the study-design and sampling sentences that
screening's own exclusion_candidates() finds in the paper; for data_exists / access, the curator's data
source (repository / URL from the OPKC ingest script) or, without one, the paper's data-availability
sentences, and for data_exists also the sampling sentences (measured individual samples are the data). Writes <out>/failure_attribution.md and .json; the run is only read.
"""
import argparse
import codecs
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'agents' / 'screening'), str(Path(__file__).resolve().parent)]

from core.paper import normalize, split_sections  # noqa: E402
from core.schema import FACT_OWNER  # noqa: E402
from core.steps import _fmt_tool, exclusion_candidates  # noqa: E402
from score_screening import DEFAULT_OPKC, curator_labels, curator_sources, norm_doi, source_key  # noqa: E402
from core.working_memory import REACT_ID  # noqa: E402
from trajectory_audit import error_kind  # noqa: E402

ELIGIBLE = {'in_domain': {'yes'}, 'empirical': {'new_data', 'reuses_others'},
            'granularity': {'individual_longitudinal', 'pooled_vector'}}
EXPECTED = {  # curator label -> allowed values per fact (facts not listed are unconstrained)
    'DE': {**ELIGIBLE, 'data_exists': {'yes'}, 'access': {'public'}},
    'DE-NEA': {**ELIGIBLE, 'data_exists': {'yes'}, 'access': {'on_request', 'unknown'}},
    # Data may exist: eligible-or-unsettled science and data, but no exclusion.
    'DME': {'in_domain': {'yes', 'unknown'}, 'empirical': {'new_data', 'reuses_others', 'unknown'},
            'granularity': {'individual_longitudinal', 'pooled_vector', 'unknown'}, 'data_exists': {'yes', 'maybe'}},
    'MO': {'empirical': {'model_only'}},
}
# NA is any one exclusion: off-domain, no individual kinetics, or no usable data.
NA_EXCLUSIONS = {'in_domain': {'no'}, 'granularity': {'aggregate', 'individual_single_timepoint'},
                 'data_exists': {'no'}}
RETRIEVAL_TOOLS = {'reader': {'read_section', 'search_paper', 'read_required_context', 'list_sections'},
                   'locator': {'find_data_links', 'list_data_sources', 'list_repo_files', 'peek_table',
                               'verify_data_access', 'inspect_figure', 'read_section'}}
AVAILABILITY = re.compile(r'(?i)(data|code|materials?)\s+(are|is|were|will be|have been)\s+(publicly\s+)?'
                          r'(available|deposited|provided)|available\s+(up)?on\s+(reasonable\s+)?request|'
                          r'(deposited|available)\s+(in|at|from|on)\s+\S*\s*(github|zenodo|figshare|dryad|osf|gisaid|genbank|repository)|'
                          r'data\s+availability|data\s+sharing\s+statement')


def wrong_facts(curator, facts):
    """Facts whose agent value does not fit the curator label."""
    value = {f: (facts.get(f) or {}).get('value') for f in FACT_OWNER}
    if curator == 'NA':
        if any(value[f] in ok for f, ok in NA_EXCLUSIONS.items()):
            return []
        # No exclusion was found: the exclusion most papers turn on is the measurement design.
        return [f for f in ('granularity', 'in_domain', 'data_exists') if value[f] not in NA_EXCLUSIONS[f]][:1]
    return [f for f, ok in EXPECTED.get(curator, {}).items() if value[f] not in ok]


def key_evidence(fact, paper, curator_src):
    """(kind, needles): text whose presence in a tool result means the key evidence was fetched."""
    if fact in ('in_domain', 'empirical', 'granularity'):
        return 'paper sentence', [c.get('quote') if isinstance(c, dict) else c
                                  for c in exclusion_candidates(fact, paper)[:5]]
    if curator_src and (curator_src['repos'] or curator_src['urls']):
        needles = [k.split(':', 1)[1] for k in curator_src['repos']]
        needles += [re.sub(r'^https?://(www\.)?', '', u).rstrip('/.') for u in curator_src['urls']]
        return 'curator source', [n for n in needles if n]
    sentences = [s.strip() for body in paper['sections'].values()
                 for s in re.split(r'(?<=[.!?])\s+', body) if AVAILABILITY.search(s) and 30 < len(s) < 400]
    if fact == 'data_exists':
        sampling = [c.get('quote') for c in exclusion_candidates('granularity', paper)[:3]]
        return 'availability or sampling sentence', sentences[:5] + sampling
    return 'availability sentence', sentences[:5]


def _shown(entry):
    """The text the model was shown for a call (its JSON is ASCII-escaped: undo that before matching)."""
    return codecs.decode(_fmt_tool(entry), 'unicode_escape', errors='replace')


def _found(needles, text):
    text = normalize(text)
    for n in needles:
        n = normalize(n or '')
        if len(n) >= 6 and (n in text or (len(n) > 120 and n[:120] in text)):
            return n
    return None


def attribute_fact(fact, rec, paper, acquisition, curator_src):
    owner = FACT_OWNER[fact]
    kind, needles = key_evidence(fact, paper, curator_src)
    out = {'fact': fact, 'owner': owner, 'value': (rec['facts'].get(fact) or {}).get('value'),
           'key_evidence': kind, 'key': (needles or [None])[0]}
    if not needles:
        return {**out, 'cause': 'unreferenced'}
    log = rec.get('tool_log') or []
    react = [e for e in log if e.get('agent') == owner and REACT_ID.match(e.get('id', ''))]
    shown = next(((e['id'], hit) for e in react if (hit := _found(needles, _shown(e)))), None)
    offered = any(r.get('kind') == 'fact' and r.get('target') == fact and r.get('owner') == owner
                  for a in (rec.get('recovery') or {}).get('attempts', []) for r in a.get('requests', []))
    if shown:
        return {**out, 'cause': 'reasoning', 'detail': f'shown in {shown[0]}'}
    if offered and kind == 'paper sentence':
        return {**out, 'cause': 'reasoning', 'detail': 'offered as candidate_quotes in a targeted recovery'}
    fetched = [e for e in log if _found(needles, json.dumps(e.get('result'), ensure_ascii=False))]
    own = [e for e in fetched if e in react]
    if own:
        return {**out, 'cause': 'truncated', 'detail': f"in {own[0]['id']}, beyond the 600 characters shown"}
    if fetched:
        other = next((e for e in fetched if REACT_ID.match(e['id'])), fetched[0])
        how = (f"shown to the {other['agent']}" if REACT_ID.match(other['id']) and _found(needles, _shown(other))
               else 'fetched by ' + ('the ' + other['agent'] if REACT_ID.match(other['id']) else 'a pipeline step'))
        return {**out, 'cause': 'handoff', 'detail': f"{how} in {other['id']}, never by the {owner}"}
    if kind == 'curator source':
        failed = [e for e in acquisition.get('source_errors') or []
                  if _found(needles, e.get('url', '')) or (source_key(e.get('url', '')) or '').split(':')[-1] in needles]
        if failed:
            return {**out, 'cause': 'acquisition',
                    'detail': '; '.join(f"{e.get('stage')}: {e.get('error')}" for e in failed[:2])}
    errors = [e for e in react if e['tool'] in RETRIEVAL_TOOLS[owner] and error_kind(e)]
    if errors:
        top = Counter(error_kind(e) for e in errors).most_common(2)
        return {**out, 'cause': 'tool_error', 'detail': f"{len(errors)} failed calls ({', '.join(f'{k} {v}' for k, v in top)})"}
    return {**out, 'cause': 'retrieval', 'detail': f'{len(react)} {owner} calls, none reached it'}


def attribute_label(rec, curator, expected, agent):
    """Cause when every fact fits the curator label."""
    rule = (rec.get('label') or {}).get('rule') or ''
    if expected == 'DME' and agent in ('DE', 'DE-NEA'):
        return {'cause': 'curator_check', 'detail': rule}
    unsupported = [t for t in rec.get('trace') or [] if t.startswith('verifier:') and 'UNSUPPORTED' in t]
    if unsupported and agent == 'DME':
        facts = sorted(set(re.findall(r'UNSUPPORTED (\w+)', ' '.join(unsupported))))
        return {'cause': 'grounding', 'detail': f"verifier rejected evidence for {', '.join(facts)}; {rule}"}
    return {'cause': 'decision', 'detail': rule}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('run', type=Path)
    ap.add_argument('--opkc', type=Path, default=DEFAULT_OPKC)
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    labels, sources = curator_labels(a.opkc), curator_sources(a.opkc)
    rows = []
    for f in sorted(a.run.glob('*/*/screening.json')):
        s = json.loads(f.read_text())
        doi = norm_doi(s.get('doi'))
        cur = labels.get(doi, {})
        curator = cur.get('label')
        if curator not in ('DE', 'DIGESTED', 'DE-NEA', 'DME', 'NA', 'MO'):
            continue
        expected = 'DE' if curator == 'DIGESTED' else curator
        rec = s.get('record') or {}
        agent = rec.get('final_label') or (rec.get('label') or {}).get('status')
        row = {'group': f.parent.parent.name, 'paper_id': f.parent.name, 'doi': s.get('doi'), 'name': cur.get('name', ''),
               'curator': curator, 'expected': expected, 'agent': agent,
               'rule': (rec.get('label') or {}).get('rule'), 'facts': []}
        if not rec:
            rows.append({**row, 'correct': False, 'cause': 'crash', 'detail': str(s.get('error'))[:160]})
            continue
        if agent == expected or (curator == 'DIGESTED' and agent == 'DAI'):  # with a KB loaded, digested = already in
            rows.append({**row, 'correct': True})
            continue
        paper_file = f.parent / ((s.get('handoff') or {}).get('paper') or {}).get('path', '')
        text = paper_file.read_text() if paper_file.is_file() else ''
        paper = {'id': f.parent.name, 'text': text, 'sections': split_sections(text)}
        wrong = wrong_facts(expected, rec.get('facts') or {})
        if wrong:
            facts = [attribute_fact(w, rec, paper, s.get('data_acquisition') or {}, sources.get(doi)) for w in wrong]
            first = facts[0]
            rows.append({**row, 'correct': False, 'facts': facts, 'cause': first['cause'],
                         'detail': f"{first['fact']}={first['value']}: {first.get('detail', '')}"})
        else:
            rows.append({**row, 'correct': False, **attribute_label(rec, curator, expected, agent)})

    out = a.out or ROOT / 'eval/runs' / f'{a.run.name}_screening'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'failure_attribution.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False) + '\n')
    (out / 'failure_attribution.md').write_text(report(a.run, rows))
    print(report(a.run, rows).split('## By paper')[0])
    print('wrote', out / 'failure_attribution.md')


ORDER = ['crash', 'acquisition', 'tool_error', 'retrieval', 'handoff', 'truncated', 'reasoning', 'unreferenced', 'grounding', 'curator_check', 'decision']


def report(run, rows):
    wrong = [r for r in rows if not r['correct']]
    causes = Counter(r['cause'] for r in wrong)
    facts = [x for r in wrong for x in r['facts']]
    L = [f'# Failure attribution: {run}', '',
         f"{len(rows)} papers with a scorable curator label; {len(rows) - len(wrong)} labelled as the curators did, "
         f"{len(wrong)} not. Each wrong label is attributed to the first fact that does not fit the curator label "
         "(see the script docstring for the causes).", '',
         '## Wrong labels by cause', '', '| cause | papers |', '|---|---:|']
    L += [f'| {c} | {causes[c]} |' for c in ORDER if causes[c]]
    by = defaultdict(Counter)
    for x in facts:
        by[x['fact']][x['cause']] += 1
    L += ['', '## Every wrong fact, by owner and cause', '',
          '| fact | owner | ' + ' | '.join(c for c in ORDER[1:8]) + ' |', '|---|---|' + '---:|' * 7]
    for fact, c in sorted(by.items(), key=lambda kv: -sum(kv[1].values())):
        L.append(f'| {fact} | {FACT_OWNER[fact]} | ' + ' | '.join(str(c[k] or '') for k in ORDER[1:8]) + ' |')
    conf = defaultdict(Counter)
    for r in wrong:
        conf[f"{r['expected']} -> {r['agent']}"][r['cause']] += 1
    L += ['', '## Curator -> agent, by cause', '', '| curator -> agent | n | causes |', '|---|---:|---|']
    for k, c in sorted(conf.items(), key=lambda kv: -sum(kv[1].values())):
        L.append(f"| {k} | {sum(c.values())} | {', '.join(f'{a} {b}' for a, b in c.most_common())} |")
    L += ['', '## By paper', '', '| paper | group | curator | agent | cause | detail |', '|---|---|---|---|---|---|']
    for r in sorted(wrong, key=lambda r: (ORDER.index(r['cause']), r['group'])):
        detail = (r.get('detail') or '').replace('|', '/')[:180]
        extra = '; '.join(f"also {x['fact']}={x['value']}: {x['cause']}" for x in r['facts'][1:])
        L.append(f"| {r['name'] or r['doi']} | {r['group']} | {r['curator']} | {r['agent']} | {r['cause']} | "
                 f"{detail}{'; ' + extra if extra else ''} |")
    return '\n'.join(L) + '\n'


if __name__ == '__main__':
    main()
