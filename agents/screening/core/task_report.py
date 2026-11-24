"""Human-readable task lists for a desk run: one section per paper, actions as checklists.

human_tasks.md    — decisions only a person can make (curator review, contacting authors).
recovery_tasks.md — queued verification work: evidence the agent could not confirm itself, both
                    label evidence and the source mapping each verified data source needs before
                    extraction. Source mapping stays in the record's human_tasks (it must not
                    block an eligible label), but is reported here as recovery work.

Ticked boxes ('- [x]') survive regeneration: they are matched by paper ID and checkbox text.
Regenerate an existing run without screening again:

    python agents/screening/core/task_report.py desk/runs/<run>
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agents.common import desk_layout

LABELS = {
    'DE': 'data extractable: eligible data publicly accessible',
    'DE-NEA': 'data exist, not easily accessible: contact the authors',
    'DME': 'data may exist: evidence unresolved',
    'DAI': 'data already included in the knowledge base',
    'NA': 'not applicable / no usable data',
    'MO': 'modeling only',
}
DECIDABLE = ['DE', 'DE-NEA', 'DME', 'NA', 'MO']
FACT_NAMES = {
    'in_domain': 'in domain', 'empirical': 'empirical data', 'granularity': 'individual longitudinal data',
    'data_exists': 'data exist', 'access': 'access', 'kb_relation': 'relation to knowledge base',
}
SECTION_RE = re.compile(r'^## (\S+) · ')
CHECK_RE = re.compile(r'^\s*- \[([ xX])\] (.*)$')


# ---- checkbox state -------------------------------------------------------------------------

def read_checked(path):
    """{(entry, checkbox text)} of ticked boxes in an existing task file (old or new format)."""
    checked, entry = set(), None
    if not Path(path).exists():
        return checked
    for line in Path(path).read_text().splitlines():
        if m := SECTION_RE.match(line):
            entry = m.group(1)
        elif (m := CHECK_RE.match(line)) and m.group(1) in 'xX':
            checked.add((entry, m.group(2).strip()))
    return checked


class _Doc:
    def __init__(self, checked):
        self.lines, self.checked, self.entry = [], checked, None

    def add(self, *lines):
        self.lines.extend(lines)

    def box(self, text, indent=0):
        mark = 'x' if (self.entry, text.strip()) in self.checked else ' '
        self.lines.append(f"{'  ' * indent}- [{mark}] {text}")

    def text(self):
        return '\n'.join(self.lines).rstrip() + '\n'


# ---- shared pieces --------------------------------------------------------------------------

def _clean(s, limit=None):
    s = ' '.join(str(s or '').split())
    return s if not limit or len(s) <= limit else s[:limit - 1].rstrip() + '…'


def _title(row):
    rec = row.get('record') or {}
    prep = row.get('preparation') or {}
    return _clean((rec.get('paper') or {}).get('title') or prep.get('title') or row.get('doi') or 'Untitled', 110)


def _anchor(entry, title):
    """GitHub-style slug of the section heading '<entry> · <title>'."""
    return re.sub(r'[^\w\- ]', '', f'{entry} · {title}'.lower()).replace(' ', '-')


def _label_line(rec):
    label = rec.get('label') or {}
    derived = label.get('derived') or label.get('status')
    proposed = rec.get('proposed_label')
    if proposed:
        text = f"**Proposed label:** `{proposed}` ({LABELS.get(proposed, proposed)}), not final yet"
    elif derived:
        text = f"**Agent's label:** `{derived}` ({LABELS.get(derived, derived)}), no supported label yet"
    else:
        text = "**Agent's label:** none"
    if label.get('rule'):
        text += f" · rule *{_clean(label['rule'])}*"
    score = (rec.get('confidence') or {}).get('score')
    if score is not None:
        text += f" · confidence {score:.1f}"
    return text


def _header(doc, entry, row):
    rec = row.get('record') or {}
    pid = (row.get('preparation') or {}).get('paper_id') or rec.get('paper_id') or ''
    doi = row.get('doi') or ''
    doc.entry = entry
    doc.add('', '---', '', f"## {entry} · {_title(row)}", '')
    links = [f"[{doi}](https://doi.org/{doi})" if doi else None, f"paper `{pid}`" if pid else None,
             f"entry `{row.get('_entry_path',entry+'/screening.json')}`"]
    doc.add(' · '.join(l for l in links if l), '', _label_line(rec), '')


def _source_text(src):
    loc = src.get('location') or {}
    if loc.get('file') or loc.get('url'):
        name = Path(loc.get('file') or '').name or loc.get('url')
        where = f"file `{name}`" + (f" ([source]({loc['url']}))" if loc.get('url') else '')
    else:
        where = ' · '.join(_clean(loc[k]) for k in ('figure', 'table', 'section') if loc.get(k)) or 'paper'
    method = (src.get('extraction_method') or '').replace('_', ' ')
    status = {'preview_verified': 'preview checked', 'suggested': 'not yet checked'}.get(
        src.get('method_status'), src.get('method_status') or '')
    bits = [b for b in (method, status, src.get('access')) if b]
    return f"{where}" + (f" ({', '.join(bits)})" if bits else '')


def _facts(doc, rec):
    facts = rec.get('facts') or {}
    shown, quoted = [], set()
    for key, name in FACT_NAMES.items():
        fact = facts.get(key)
        if not fact or fact.get('value') in (None, 'unknown'):
            continue
        quote = next((e.get('quote') for e in fact.get('evidence') or [] if e.get('quote')), None)
        quote = None if quote in quoted else quote
        quoted.add(quote)
        line = f"- {name}: **{fact['value']}**" + (f" ({fact['owner']})" if fact.get('owner') else '')
        shown.append(line + (f" (\"{_clean(quote, 160)}\")" if quote else ''))
    missing = [k for k, v in (rec.get('necessary_fields') or {}).items() if v == 'missing']
    if missing:
        shown.append('- missing required fields: ' + ', '.join(f'`{m}`' for m in missing))
    sources = (rec.get('data_access') or {}).get('sources') or []
    if sources:
        shown.append('- data sources found:')
        shown += [f"  - {_source_text(s)}" for s in sources[:6]]
    if shown:
        doc.add('**What the agent found**', '', *shown, '')


def _contents(doc, sections):
    doc.add('## Contents', '')
    for entry, row, summary in sections:
        doc.add(f"- [{entry} · {_title(row)}](#{_anchor(entry, _title(row))}): {summary}")


# ---- human tasks ----------------------------------------------------------------------------

TASK_NAMES = {'curator_review': 'curator review', 'request_data': 'contact authors',
              'resolve_source_mapping': 'complete source mapping', 'digitize_source': 'digitize figure data'}
SOURCE_TASKS = ('resolve_source_mapping', 'digitize_source')
FIELD_WORDS = {
    'Pathogen': 'pathogen', 'IndivSpecies': 'host species', 'AssayType': 'assay', 'Biomarker': 'biomarker',
    'Units': 'units', 'SampleSource': 'specimen', 'IndivID': 'individual ID column', 'TimeDays': 'time column',
    'BiomarkerQuantity': 'measurement column', 'measurement': 'measurement column', 'individual_id': 'individual ID column',
    'time': 'time column'}
COLUMN_ROLES = {'IndivID', 'TimeDays', 'BiomarkerQuantity', 'measurement', 'individual_id', 'time'}
ISSUE_WORDS = [
    (re.compile(r'Resolve source time unit and reference event'), 'Time: give the unit and what it counts from (e.g. days since symptom onset)'),
    (re.compile(r'Resolve raw quantity scale'), 'Measurement: say whether values are linear, log10 or Ct'),
    (re.compile(r'Resolve raw quantity units'), 'Measurement: give the units of the raw values'),
    (re.compile(r'Cohort identity lacks current-source evidence'), "Cohort: quote the sentence identifying this study's cohort"),
    (re.compile(r'Establish empirical source origin and cohort lineage'), 'Origin: confirm the values are this study\'s own measurements'),
    (re.compile(r'Resolve the underlying source publication/cohort.*'), 'Origin: name the publication the reused data come from'),
    (re.compile(r'Review cross-publication cohort lineage.*'), 'Origin: confirm how the reused cohort relates to this study'),
    (re.compile(r'time_anchor: reference event is not stated in the time quote'), 'Time: quote the sentence that names what time is counted from'),
    (re.compile(r'Reader and Critic source interpretations differ'), 'The two model reviews disagree about this source; check its meaning'),
]


def _source_issues(task):
    """Plain-language lines for one source's open issues; unrecognized issues are kept as written."""
    issues = task.get('issues')
    if issues is None:   # records written before issues were stored separately
        question = task.get('question') or ''
        issues = question.split(': ', 1)[1].split('; ') if ': ' in question else [question]
    missing, lines = [], []
    for issue in issues:
        if m := re.fullmatch(r'fields\.(\w+): source-specific interpretation missing', issue):
            missing.append(FIELD_WORDS.get(m.group(1), m.group(1)))
        elif (m := re.fullmatch(r'fields\.(\w+): exact paper evidence missing', issue)) and m.group(1) in COLUMN_ROLES:
            lines.append(f"{FIELD_WORDS[m.group(1)].capitalize()}: name the table column that holds it")
        elif m := re.fullmatch(r'fields\.(\w+): exact paper evidence missing', issue):
            lines.append(f"{FIELD_WORDS.get(m.group(1), m.group(1)).capitalize()}: needs an exact quote from the paper")
        elif m := re.fullmatch(r'fields\.(\w+): quote does not state the value', issue):
            lines.append(f"{FIELD_WORDS.get(m.group(1), m.group(1)).capitalize()}: the quoted sentence does not state the value")
        elif m := re.fullmatch(r'fields\.(\w+): resolve evidence scope for this selected cohort', issue):
            lines.append(f"{FIELD_WORDS.get(m.group(1), m.group(1)).capitalize()}: confirm the quote is about this study's cohort")
        else:
            lines.append(next((words for pattern, words in ISSUE_WORDS if pattern.fullmatch(issue)), _clean(issue)))
    if missing:
        lines.insert(0, 'Not yet stated for this source: ' + ', '.join(missing))
    return list(dict.fromkeys(lines))


def _source_name(task, rec):
    """Readable name of the task's source: stored name, else the verified source it reviews."""
    if task.get('source'):
        return task['source']
    review = task.get('source_review_id')
    for source in (rec.get('data_access') or {}).get('sources') or []:
        if review and review in (source.get('source_review_id'), source.get('evidence_tool_call_id')):
            loc = source.get('location') or {}
            if loc.get('file'):
                name = re.sub(r'^[0-9a-f]{64}-', '', loc['file'].rsplit('/', 1)[-1])
                return name + (f" (sheet {loc['sheet']})" if loc.get('sheet') else '')
            if loc.get('table') or loc.get('figure'):
                return ' in '.join(_clean(loc[k]) for k in ('table', 'figure', 'section') if loc.get(k))
    return 'the selected source'


def _source_tasks(doc, kind, tasks, rec):
    if kind == 'digitize_source':
        doc.add('**Digitize figure data**', '',
                'These sources are figures. Action can only use them once the plotted individual values are '
                'digitized into a table.', '')
    else:
        doc.add('**Complete the source mapping**', '',
                'The data below are verified, but action cannot extract rows until each detail is confirmed '
                'from the paper. Note the supporting quote next to each item.', '')
    sources = {}   # records written before tasks were grouped per source repeat a source
    for task in tasks:
        lines = sources.setdefault(_source_name(task, rec), [])
        lines += [line for line in _source_issues(task) if line not in lines]
    for name, lines in sources.items():
        doc.box(f"`{name}`" if name != 'the selected source' else name)
        for line in lines:
            doc.add(f"  - {line}")


REASON_ACTIONS = {
    'required_fields': lambda r: f"Find the required field(s) {_fields(r)} in the paper or data files",
    'unsupported_facts': lambda r: f"Confirm {_fields(r)} with a quote from the paper",
    'critic_disagreement': lambda r: f"Resolve the Critic's disagreement ({_clean(r.get('detail'))})",
    'visual_confirmation': lambda r: "Open the figure and confirm individual trajectories, axes and units",
}


def _fields(reason):
    return ', '.join(f"`{FACT_NAMES.get(f, f)}`" for f in reason.get('facts') or []) or 'the listed facts'


def _stored_name(file):
    return re.sub(r'^[0-9a-f]{64}-', '', str(file or '').rsplit('/', 1)[-1])


MAX_TRIED_LINES = 8


def _what_the_agent_tried(doc, rec):
    """For a paper with no verified data source: which downloaded files/sheets the Locator looked at,
    why each verification failed, which sheets it judged irrelevant, and whether the preview budget
    ran out -- so a curator can see in a minute whether the data are actually there."""
    sources = (rec.get('data_access') or {}).get('sources') or []
    if sources:
        return
    inspection = rec.get('inspection') or {}
    log = rec.get('tool_log') or []
    lines = []
    previews = [p for p in inspection.get('previews') or [] if p.get('file')]
    if previews:
        shown = sorted({_stored_name(p['file']) + (f" [{p['sheet']}]" if p.get('sheet') else '') for p in previews})
        lines.append('Previewed: ' + ', '.join(shown[:MAX_TRIED_LINES]) + (' …' if len(shown) > MAX_TRIED_LINES else ''))
    failures = {}
    for call in log:
        if call.get('tool') != 'verify_data_access':
            continue
        result, args = call.get('result') or {}, call.get('args') or {}
        if result.get('status') in ('verified', 'source_verified'):
            continue
        where = _stored_name(args.get('file')) or args.get('table') or args.get('figure') or args.get('url') or 'source'
        if args.get('sheet'):
            where += f" [{args['sheet']}]"
        reason = re.sub(r'\s*\(.*', '', _clean(result.get('reason') or result.get('error') or 'not verified'))
        failures.setdefault((where, reason), 0)
        failures[(where, reason)] += 1
    for (where, reason), n in list(failures.items())[:MAX_TRIED_LINES]:
        lines.append(f"Verification failed for `{where}`: {reason}" + (f" (×{n})" if n > 1 else ''))
    for item in [x for x in inspection.get('inventory') or [] if x.get('status') == 'irrelevant'][:MAX_TRIED_LINES]:
        where = (_stored_name(item.get('file')) or ' in '.join(_clean(item[k]) for k in ('figure', 'table', 'section')
                                                               if item.get(k)) or 'source')
        where += f" [{item['sheet']}]" if item.get('sheet') else ''
        why = _clean(item.get('reason') or item.get('relevance_reason') or '', 140)
        lines.append(f"Judged irrelevant: `{where}`" + (f" — {why}" if why else ''))
    budget = [x for x in inspection.get('inventory') or [] if x.get('status') == 'budget_limited']
    if inspection.get('status') == 'budget_limited' and budget:
        lines.append(f'Preview budget ran out: {len(budget)} downloaded sources were never opened')
    if lines:
        doc.add('**What the agent tried** (no data source was verified)', '', *[f'- {line}' for line in lines], '')


def _curator_review(doc, rec):
    reasons = rec.get('review_reasons') or [{'detail': r} for r in (rec.get('review') or {}).get('reasons') or []]
    if reasons:
        doc.add('**Why it needs you**', '', *[f"- {_clean(r.get('detail'))}" for r in reasons], '')
    _facts(doc, rec)
    _what_the_agent_tried(doc, rec)
    doc.add('**Actions**', '')
    seen = set()
    for reason in reasons:
        make = REASON_ACTIONS.get(reason.get('code'))
        if make and (text := make(reason)) not in seen:
            seen.add(text)
            doc.box(text)
    doc.box('Decide the label (tick one):')
    for label in DECIDABLE:
        doc.box(f"`{label}`: {LABELS[label]}", indent=1)
    doc.box('Or leave the review pending and note what is still missing')
    doc.box('Record the decision (rerun the desk with `--interactive`, or note it in this file)')


def _request_data(doc, rec, task):
    doc.add('**Why it needs you**', '', f"- {_clean(task.get('question'))}")
    if task.get('contact_basis'):
        doc.add(f"- basis: {task['contact_basis'].replace('_', ' ')}")
    doc.add('')
    _facts(doc, rec)
    doc.add('**Actions**', '')
    for text in ('Find the corresponding author or data holder',
                 'Send the data request (individual-level longitudinal data)',
                 'Record the reply, and where the data can be obtained',
                 'Update the label once access is known (`DE` if shared, otherwise keep `DE-NEA`)'):
        doc.box(text)


def human_tasks_md(rows, checked=frozenset(), run_name=''):
    sections = []
    for i, row in enumerate(rows):
        tasks = [t for t in (row.get('record') or {}).get('human_tasks') or [] if t['type'] not in SOURCE_TASKS]
        if tasks:
            kinds = sorted({TASK_NAMES.get(t['type'], t['type']) for t in tasks})
            sections.append((row.get('paper_id') or f'{i:03d}', row, ', '.join(kinds)))
    doc = _Doc(checked)
    counts = {}
    for _, _, kinds in sections:
        for k in kinds.split(', '):
            counts[k] = counts.get(k, 0) + 1
    doc.add(f"# Human tasks{f': {run_name}' if run_name else ''}", '',
            f"{len(sections)} papers need a decision from you"
            + (' (' + ', '.join(f'{n} {k}' for k, n in sorted(counts.items())) + ')' if counts else '') + '.', '',
            '> Tick a box (`[x]`) as you finish it; ticks are kept when the run regenerates this file.',
            '> Missing full-text PDFs are listed separately: `python agents/retrieval/tool.py requests` (from the repository root).',
            '> Verification work the agent queued for itself, including mapping verified data sources, is in `recovery_tasks.md`.', '')
    if not sections:
        doc.add('Nothing to do.')
        return doc.text()
    _contents(doc, sections)
    for entry, row, _ in sections:
        rec = row.get('record') or {}
        _header(doc, entry, row)
        tasks = rec.get('human_tasks') or []
        for task in tasks:
            if task['type'] in SOURCE_TASKS:
                continue   # recovery work: reported in recovery_tasks.md
            if task['type'] == 'curator_review':
                _curator_review(doc, rec)
            elif task['type'] == 'request_data':
                _request_data(doc, rec, task)
            else:
                doc.add(f"**{TASK_NAMES.get(task['type'], task['type'])}**", '')
                doc.box(_clean(task.get('question')))
            doc.add('')
    return doc.text()


# ---- recovery tasks -------------------------------------------------------------------------

def _figure_sources(rec):
    return [s for s in (rec.get('data_access') or {}).get('sources') or []
            if (s.get('location') or {}).get('figure') and s.get('method_status') != 'preview_verified']


def _recovery_task(doc, rec, task):
    fields = ', '.join(f"`{FACT_NAMES.get(f, f)}`" for f in task.get('fields') or [])
    kind = task['type']
    if kind == 'inspect_figure':
        figures = _figure_sources(rec) or [{}]
        for src in figures:
            loc = src.get('location') or {}
            where = ' in '.join(_clean(loc[k]) for k in ('figure', 'section') if loc.get(k)) or 'the cited figure'
            doc.add(f"- **Inspect {where}** (decides {fields}) · task `{kind}`")
            for text in ('Axes and units are readable',
                         'Points are measured observations (not only model curves)',
                         'Individual participants can be followed over time',
                         'Data can be digitized from this figure'):
                doc.box(f"{where}: {text}", indent=1)
    elif kind == 'recover_field_evidence':
        doc.add(f"- **Find {fields}** in the data source headers, footnotes or methods · task `{kind}`")
        doc.box(f"Located {fields} (note the table, column or sentence)", indent=1)
        doc.box(f"Not reported: {fields} cannot be established", indent=1)
    elif kind == 'recover_deciding_evidence':
        doc.add(f"- **Find evidence for {fields}** (this decides the label) · task `{kind}`")
        doc.box(f"Evidence found for {fields} (quote or file)", indent=1)
        doc.box(f"No evidence: {fields} stays unresolved", indent=1)
    else:
        doc.add(f"- **{_clean(task.get('question'))}** · task `{kind}`")
        doc.box('Done', indent=1)
    doc.add(f"  <sub>{_clean(task.get('question'))}</sub>")


def recovery_tasks_md(rows, checked=frozenset(), run_name=''):
    sections, label_papers, mapping_papers = [], 0, 0
    for i, row in enumerate(rows):
        rec = row.get('record') or {}
        tasks = (rec.get('verification_resolution') or {}).get('tasks') or []
        mapping = [t for t in rec.get('human_tasks') or [] if t['type'] in SOURCE_TASKS]
        if tasks or mapping:
            kinds = sorted({t['type'].replace('_', ' ') for t in tasks} | {TASK_NAMES[t['type']] for t in mapping})
            sections.append((row.get('paper_id') or f'{i:03d}', row, ', '.join(kinds)))
            label_papers += bool(tasks); mapping_papers += bool(mapping)
    doc = _Doc(checked)
    parts = ([f'{label_papers} with label evidence to confirm'] if label_papers else []) + \
            ([f'{mapping_papers} with data sources to map before extraction'] if mapping_papers else [])
    doc.add(f"# Verification recovery{f': {run_name}' if run_name else ''}", '',
            f"{len(sections)} papers have evidence the agent could not confirm by itself"
            + (f" ({', '.join(parts)})" if parts else '') + '.', '',
            '> These tasks are queued: no recovery worker or human approval is implied.',
            '> Source mapping does not change a paper\'s label; action extracts a source once it is mapped.',
            '> Tick a box (`[x]`) as you finish it; ticks are kept when the run regenerates this file.', '')
    if not sections:
        doc.add('Nothing queued.')
        return doc.text()
    _contents(doc, sections)
    for entry, row, _ in sections:
        rec = row.get('record') or {}
        _header(doc, entry, row)
        tasks = (rec.get('verification_resolution') or {}).get('tasks') or []
        if tasks:
            _facts(doc, rec)
            doc.add('**Actions**', '')
            for task in tasks:
                _recovery_task(doc, rec, task)
            proposed = rec.get('proposed_label')
            doc.add('', '**Outcome**', '')
            if proposed:
                doc.box(f"All checks pass: confirm the proposed label `{proposed}`")
            else:
                doc.box('Evidence found: send to curator review to decide the label (none proposed yet)')
            doc.box('A check fails: send to curator review with what was found')
            doc.add('')
        mapping = [t for t in rec.get('human_tasks') or [] if t['type'] in SOURCE_TASKS]
        for kind in SOURCE_TASKS:
            if any(t['type'] == kind for t in mapping):
                _source_tasks(doc, kind, [t for t in mapping if t['type'] == kind], rec)
                doc.add('')
    return doc.text()


# ---- files ----------------------------------------------------------------------------------

def write_task_files(output, rows):
    output = Path(output)
    reports = desk_layout.reports_dir(output)
    reports.mkdir(exist_ok=True)
    rows=[{**row,'_entry_path':str(desk_layout.record_file(output,row.get('paper_id') or f'{i:03d}').relative_to(output))}
          for i,row in enumerate(rows)]
    for name, render in (('human_tasks.md', human_tasks_md), ('recovery_tasks.md', recovery_tasks_md)):
        path = reports / name
        path.write_text(render(rows, read_checked(path), output.name))


def main(run_dir):
    run = Path(run_dir)
    rows = [{'paper_id': desk_layout.record_id(p), **json.loads(p.read_text())} for p in desk_layout.entry_files(run)]
    write_task_files(run, rows)
    reports = desk_layout.reports_dir(run)
    print(f"wrote {reports/'human_tasks.md'} and {reports/'recovery_tasks.md'} "
          f"({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__))
