"""Score screening labels and data pointers against the OPKC human curators.

    python -B eval/scripts/score_screening.py desk/runs/2026-11-24/opkc_* [--opkc /path/to/OPKC] [--out DIR]

Answer key (from an OPKC clone):
  * labels: literature/main_lit_list.md, Status/Classification column;
  * data sources: the "Data source" section of each code/ingest_studies/studies/*.py docstring,
    i.e. where the curator actually took the rows that went into the KB.

Creation mode (empty KB): the agent cannot know about other KB studies, so curator DIGESTED is
expected to come out DE (data was public enough to ingest), and curator DAI is reported but not
scored. Agreement is given strict (exact label) and coarse (DE+DE-NEA | DME | NA+MO).

For curator-ingested papers the data pointer is scored by comparing the agent's verified sources
(data_access.sources + inspection inventory judged individual_kinetics) with the curator's source:
the share of distinguishing values in the curator's raw files (OPKC/data/*, read by the ingest
script) found in the agent's files: same_data (>=80%), partial (>=20%), different_data; without
comparable files: same_repository, supplement_requested (human task to download a named
supplementary file), figure_only, unverifiable or none.
Writes <out>/screening_vs_opkc.md and .json; the runs are only read.
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OPKC = Path('/scratch/alpine/fana6609/OPKC')
COARSE = {'DE': 'data', 'DE-NEA': 'data', 'DIGESTED': 'data', 'DME': 'DME', 'NA': 'exclude', 'MO': 'exclude'}
REPO_HOSTS = ('github.com', 'githubusercontent.com', 'zenodo.org', 'data.caltech.edu', 'figshare', 'osf.io',
              'datadryad', 'dataverse', 'mendeley')


def norm_doi(text):
    text = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', str(text or '').strip()).lower()
    return re.sub(r'(v\d+|\.\d)$', '', text)  # bioRxiv vN, eLife .N version suffix


def curator_labels(opkc):
    labels = {}
    for line in (opkc / 'literature/main_lit_list.md').read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) >= 3 and cells[0].lower().startswith('10.'):
            labels[norm_doi(cells[0])] = {'label': cells[2].strip('`* ').upper(), 'name': cells[1]}
    return labels


def source_key(url):
    """Repository identity: github owner/repo, zenodo/caltech record; None for non-repository URLs."""
    u = url.lower()
    m = re.search(r'(?:github\.com|raw\.githubusercontent\.com)/([^/]+/[^/#?]+)', u)
    if m:
        return 'github:' + m.group(1).removesuffix('.git')
    m = re.search(r'(zenodo\.org/records?|zenodo\.)(\d+)', u) or re.search(r'zenodo\.org/(?:record|records)/(\d+)', u)
    if m:
        return 'zenodo:' + m.groups()[-1]
    m = re.search(r'data\.caltech\.edu/records/(\w+)', u)
    if m:
        return 'caltech:' + m.group(1)
    return None


def curator_sources(opkc):
    out = {}
    for script in sorted((opkc / 'code/ingest_studies/studies').glob('*.py')):
        text = script.read_text(errors='replace')
        doc = text.split('"""')[1] if text.count('"""') >= 2 else ''
        m = re.search(r'DOI:\s*(10\.[^\s)]+)', doc)
        if not m:
            continue
        urls = [u for u in re.findall(r'https?://[^\s)\'"]+', doc) if 'doi.org' not in u]
        names = set(re.findall(r'["\'\s/]([\w.\-]+\.(?:csv|xlsx|xls|tsv|rds))\b', text))
        data = sorted(str(opkc / 'data' / n) for n in names if (opkc / 'data' / n).is_file())
        # A CSV converted by code/format_*.R from an .rds of the same name: the .rds is the raw file.
        data += [str(Path(f).with_suffix('.rds')) for f in data if Path(f).with_suffix('.rds').is_file()]
        keys = {k for k in map(source_key, urls) if k}
        out[norm_doi(m.group(1))] = {'script': script.name, 'urls': urls, 'data_files': data,
                                     'repos': sorted(keys), 'kind': 'repository' if keys else 'paper'}
    return out


INBOX = ROOT / 'desk' / 'inbox'


def agent_sources(record):
    """What the agent pointed to: verified data_access sources plus files it judged individual_kinetics."""
    found = []
    for s in (record.get('data_access') or {}).get('sources') or []:
        loc = s.get('location') or {}
        if loc.get('figure') or loc.get('table') and not loc.get('url'):
            found.append({'url': f"paper {loc.get('figure') or loc.get('table')}", 'kind': 'figure', 'repo': None, 'file': None})
            continue
        found.append({'url': loc.get('url') or '', 'file': loc.get('local_path') or loc.get('file')})
    for item in (record.get('inspection') or {}).get('inventory') or []:
        if item.get('relevance') == 'individual_kinetics':
            found.append({'url': item.get('url') or '', 'file': item.get('file')})
    seen, out = set(), []
    for f in found:
        key = f['url'] or f.get('file')
        if not key or key in seen:
            continue
        seen.add(key)
        if f.get('kind') != 'figure':
            path = f.get('file') and (Path(f['file']) if Path(f['file']).is_absolute() else INBOX / f['file'])
            f.update(file=str(path) if path and path.is_file() else None, repo=source_key(f['url']),
                     kind='repository' if any(h in f['url'].lower() for h in REPO_HOSTS) else 'paper')
            f['url'] = f['url'] or Path(f['file'] or '').name
        out.append(f)
    return out


def values(path):
    """Distinguishing numbers of a table file: non-integers and integers >= 1000, 4 significant digits."""
    import pandas as pd
    try:
        if path.lower().endswith(('.xlsx', '.xls')):
            frames = pd.read_excel(path, sheet_name=None, header=None).values()
        else:
            frames = [pd.read_csv(path, header=None, sep=None, engine='python', encoding_errors='replace')]
    except Exception:
        return set()
    out = set()
    for frame in frames:
        for v in pd.to_numeric(frame.stack(), errors='coerce').dropna():
            if v != int(v) or abs(v) >= 1000:
                out.add(float(f'{v:.4g}'))
    return out


def _sha(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pointer_match(cur, ours):
    """(verdict, coverage). A curator raw file is found when the agent pointed to a byte-identical file
    (covers formats we cannot parse, e.g. .rds) or to files holding >= 80% of its distinguishing values.
    A .csv converted from a same-name .rds counts once (the pair is one raw source)."""
    if not ours:
        return 'none', None
    files = [u['file'] for u in ours if u.get('file')]
    shas = {_sha(f) for f in files}
    mine = set().union(*[values(f) for f in files]) if files else set()
    groups = {}
    for f in cur['data_files']:
        groups.setdefault(str(Path(f).with_suffix('')), []).append(f)
    found = readable = 0
    for members in groups.values():
        hit = any(_sha(f) in shas for f in members)
        vals = set().union(*[values(f) for f in members])
        if vals and mine:
            readable += 1
            hit = hit or len(vals & mine) / len(vals) >= 0.8
        found += hit
    if found or readable:
        n = len(groups)
        return ('same_data' if found == n else 'partial' if found else 'different_data'), f'{found}/{n} files'
    if set(cur['repos']) & {u['repo'] for u in ours if u['repo']}:
        return 'same_repository', None
    if all(u['kind'] == 'figure' for u in ours):
        return 'figure_only', None
    return 'unverifiable', None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('runs', nargs='+', type=Path)
    ap.add_argument('--opkc', type=Path, default=DEFAULT_OPKC)
    ap.add_argument('--out', type=Path, default=None)
    args = ap.parse_args()
    labels, sources = curator_labels(args.opkc), curator_sources(args.opkc)
    papers = {}
    for run in args.runs:
        for f in sorted(run.glob('*/screening.json')):
            s = json.loads(f.read_text())
            r = s.get('record') or {}
            lab = r.get('label') or {}
            ours = r.get('final_label') or lab.get('status')
            doi = norm_doi(s.get('doi'))
            cur = labels.get(doi, {})
            item = {'doi': s.get('doi'), 'group': run.name, 'name': cur.get('name', ''),
                    'curator': cur.get('label'), 'agent': ours, 'final': bool(r.get('final_label')),
                    'status': s.get('status'), 'rule': lab.get('rule'),
                    'necessary_fields_quoted': sum(1 for v in (r.get('necessary_evidence') or {}).values() if v)}
            c = item['curator']
            if c in COARSE:
                item['expected'] = 'DE' if c == 'DIGESTED' else c
                item['strict'] = ours == item['expected']
                item['coarse'] = COARSE.get(ours) == COARSE[c]
            if doi in sources:
                item['curator_source'] = sources[doi]
                item['agent_sources'] = agent_sources(r)
                item['pointer'], item['containment'] = pointer_match(sources[doi], item['agent_sources'])
                if item['pointer'] in ('none', 'figure_only') and any(
                        t.get('type') == 'provide_supplementary_file' for t in r.get('human_tasks') or []):
                    item['pointer'] = 'supplement_requested'   # publisher-blocked file: a person must download it
            papers[doi] = item
    scored = [p for p in papers.values() if 'strict' in p]
    final = [p for p in scored if p['final']]
    pointed = [p for p in papers.values() if 'pointer' in p]

    def rate(xs, k):
        return f"{sum(x[k] for x in xs)}/{len(xs)} ({100 * sum(x[k] for x in xs) / len(xs):.0f}%)" if xs else '—'

    cats = ['DE', 'DE-NEA', 'DME', 'NA', 'MO']
    conf = defaultdict(Counter)
    for p in scored:
        conf[p['expected']][p['agent'] or 'none'] += 1
    cols = cats + sorted({a for row in conf.values() for a in row} - set(cats))
    L = ['# Screening vs OPKC curators (creation mode)', '',
         f"Runs: {', '.join(str(r) for r in args.runs)}  ",
         f"Answer key: `{args.opkc}/literature/main_lit_list.md` (labels) and `code/ingest_studies/studies/*.py` (data sources).", '',
         f"Papers screened: {len(papers)}; with a scorable curator label: {len(scored)} "
         f"(DAI / IDed / unlisted excluded); of those with a final agent label: {len(final)}.", '',
         '## Label agreement', '',
         '| Set | Strict (exact) | Coarse (data / DME / exclude) |', '| --- | --- | --- |',
         f"| All scorable (pending papers scored on their derived label) | {rate(scored, 'strict')} | {rate(scored, 'coarse')} |",
         f"| Final labels only | {rate(final, 'strict')} | {rate(final, 'coarse')} |", '',
         '### Confusion (rows = curator, DIGESTED counted as DE; columns = agent)', '',
         '| Curator \\ Agent | ' + ' | '.join(cols) + ' | n |', '|---' * (len(cols) + 2) + '|']
    for c in cats:
        if conf[c]:
            L.append(f'| {c} | ' + ' | '.join(str(conf[c][a] or '') for a in cols) + f' | {sum(conf[c].values())} |')
    L += ['', '## Data pointer vs the curator\'s ingest source', '',
          'Pointer: ' + ', '.join(f'{k} {v}' for k, v in Counter(p['pointer'] for p in pointed).most_common()), '',
          'Coverage = curator raw files (`OPKC/data/*` read by the ingest script) the agent pointed to: byte-identical, '
          'or >= 80% of the file\'s distinguishing values (non-integers, integers >= 1000) found in the agent\'s files.', '',
          '| Paper | Curator label | Agent label | Pointer | Coverage | Curator source | Agent pointed to |',
          '| --- | --- | --- | --- | --- | --- | --- |']
    for p in sorted(pointed, key=lambda p: p['pointer']):
        cs = p['curator_source']
        cur = ', '.join(cs['repos'] + [Path(f).name for f in cs['data_files']]) or 'paper'
        ag = '<br>'.join(u['url'][:90] for u in p['agent_sources'][:3]) or '—'
        L.append(f"| {p['name'] or p['doi']} | {p['curator']} | {p['agent']}{'' if p['final'] else ' (pending)'} | "
                 f"{p['pointer']} | {p['containment'] if p['containment'] is not None else '—'} | {cur} | {ag} |")
    L += ['', '## Label disagreements', '', '| Paper | Group | Curator | Agent | Status | Rule |', '| --- | --- | --- | --- | --- | --- |']
    for p in sorted(scored, key=lambda p: (p['expected'], p['agent'] or '')):
        if not p['strict']:
            L.append(f"| {p['name'] or p['doi']} | {p['group']} | {p['curator']} | {p['agent']} | {p['status']} | {p['rule']} |")
    L += ['', '## Not scored (curator DAI / IDed / not in list)', '']
    L += [f"- {p['name'] or p['doi']}: curator {p['curator']}, agent {p['agent']} ({p['rule']})"
          for p in papers.values() if 'strict' not in p]
    out = args.out or ROOT / 'eval/runs' / f"{args.runs[0].parent.name}_screening"
    out.mkdir(parents=True, exist_ok=True)
    (out / 'screening_vs_opkc.json').write_text(json.dumps(papers, indent=2, default=str) + '\n')
    (out / 'screening_vs_opkc.md').write_text('\n'.join(L) + '\n')
    print('\n'.join(L[:30]))
    print('wrote', out / 'screening_vs_opkc.md')


if __name__ == '__main__':
    main()
