"""reports/action_tasks.md: one checklist of the action decisions a person must make for a run.

Same layout as screening's human_tasks.md: a count line, contents, then one section per paper with
why it needs you, what the agent did, and tickable actions. Ticked boxes ('- [x]') survive
regeneration (matched by paper ID and checkbox text). The full field table, Mapper changes and
sample rows for each paper stay in reports/action_reviews/<paper>.md.

Built from the run's paper_status_index.json and the saved proposal JSONs, so it can be regenerated
at any time without running action again:

    python agents/action/review_report.py desk/runs/<run>
"""
import json
import re
import sys
from pathlib import Path

ACTION_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ACTION_DIR.parents[1]))
from agents.common import desk_layout
from agents.screening.core.task_report import (FIELD_WORDS, LABELS, _anchor, _clean, _Doc, _source_issues,
                                               read_checked)

OUTCOMES = {
    'review_pending': ('approve or reject', 'Rows are ready and passed every check; approve or reject them.'),
    'failed': ('fix and re-run', 'Rows could not be approved; fix what is listed, then re-run action.'),
    'needs_digitization': ('digitize figures', 'The data are only in figures; digitize them before action can extract rows.'),
    'needs_source_bytes': ('provide data file', 'The verified data file is not available to action; provide it.'),
}
DONE = {'applied', 'approved_manual', 'rejected', 'no_change'}
_CONSTANT = re.compile(r"fields\.(\w+)\.value: Constant \w+ value '(.+?)' is absent from its evidence quote.*")


def _problems(proposal):
    """Plain-language blockers: the shared readiness wording for source issues, short verifier text otherwise."""
    verification = proposal.get('verification') or {}
    raw = list(verification.get('errors') or []) + [f for f in proposal.get('failure') or []
                                                     if 'Repeated identical invalid proposal' not in f]
    lines = []
    for item in raw:
        item = str(item)
        if item.startswith('(restated by the verifier)'):
            continue   # an approved decision the verifier repeated: listed under decisions to confirm
        if item.startswith('source_context: '):
            lines += _source_issues({'issues': [item.removeprefix('source_context: ')]})
        elif m := _CONSTANT.fullmatch(item):
            lines.append(f"{FIELD_WORDS.get(m.group(1), m.group(1)).capitalize()}: the quoted sentence does not state the value")
        else:
            lines.append(_clean(item, 260))
    return list(dict.fromkeys(lines))


def _confirm(proposal):
    verification = proposal.get('verification') or {}
    items = list(proposal.get('warnings') or []) + list(verification.get('warnings') or [])
    seen, out = set(), []
    for item in items:
        text = _clean(str(item).replace('(restated by the verifier) ', ''), 260)
        key = re.sub(r'[\W_]+', ' ', text).casefold()[:160]
        if key not in seen:
            seen.add(key)
            out.append(text)
    return out


def _source_name(plan, record):
    """The downloaded file (and sheet) behind the plan, by its sha256; the mapping ID otherwise."""
    for source in (record.get('data_access') or {}).get('sources') or []:
        loc = source.get('location') or {}
        if plan.get('artifact_sha256') and loc.get('sha256') == plan['artifact_sha256'] and loc.get('file'):
            name = re.sub(r'^[0-9a-f]{64}-', '', loc['file'].rsplit('/', 1)[-1])
            return name + (f" [{plan['sheet']}]" if plan.get('sheet') else '')
    return str(plan.get('source_mapping_id') or 'selected source')[:16]


def _figures(record):
    return [' · '.join(_clean(loc[k]) for k in ('figure', 'section') if loc.get(k)) + (f" (page {loc['page']})" if loc.get('page') else '')
            for s in (record.get('data_access') or {}).get('sources') or []
            if s.get('extraction_method') == 'digitize_figure' for loc in [s.get('location') or {}]]


def _done_lines(proposal, record):
    plan = (proposal.get('proposal') or {}).get('extraction_plan') or {}
    rows = (proposal.get('application_plan') or {}).get('operations') or []
    fields = plan.get('fields') or {}
    lines = [f"Figures to digitize: {', '.join(_figures(record))}"] if proposal.get('decision') == 'needs_digitization' and _figures(record) else []
    if plan.get('source_mapping_id') or fields:
        measurement = (fields.get('BiomarkerQuantity') or {}).get('column')
        lines.append(f"Source: `{_source_name(plan, record)}`"
                     + (f", measurement column `{measurement}`" if measurement else ''))
    lines.append(f"Rows prepared: **{len(rows)}**")
    amendment = proposal.get('mapping_amendment') or {}
    if amendment:
        changed = sorted({f for change in amendment.get('changes') or []
                          for f in _changed_fields(change.get('before') or {}, change.get('after') or {})})
        lines.append(f"Mapper: {amendment.get('status')} via {amendment.get('method')}"
                     + (f" (changed {', '.join(changed)})" if changed else ''))
    return lines


def _changed_fields(before, after):
    out = [k for k in ('time_unit', 'time_anchor', 'time_quote') if before.get(k) != after.get(k)]
    b, a = before.get('bindings') or {}, after.get('bindings') or {}
    return out + [k for k in sorted(set(b) | set(a)) if b.get(k) != a.get(k)]


def _actions(doc, decision, run, key, thread, review):
    run_arg = f'desk/runs/{run}'
    retry = ' --retry-failed' if decision not in OUTCOMES or decision == 'failed' else ''
    rerun = f"`python run_maintenance.py --screening-dir ../../{run_arg} run-screened {key}{retry}`"
    if decision == 'review_pending':
        doc.box(f'Read the field sources and sample rows in [{review.name}](action_reviews/{review.name})')
        doc.box(f"Approve: `python run_maintenance.py approve {thread}`")
        doc.box(f"Or reject: `python run_maintenance.py reject {thread}`")
    elif decision == 'needs_digitization':
        doc.box('Digitize the individual values from the figures listed in the review')
        doc.box(f'Re-run action once the digitized table is attached: {rerun}')
        doc.box('Or record that the figures cannot be digitized (note it in this file)')
    elif decision == 'needs_source_bytes':
        doc.box('Download the verified data file and place it in the paper folder')
        doc.box(f'Re-run action: {rerun}')
    else:
        doc.box(f'Check each problem above against the paper ([{review.name}](action_reviews/{review.name}) has the quotes)')
        doc.box('Fix the evidence in the screening record, or note why a problem is a false alarm')
        doc.box(f'Re-run action: {rerun}')
        doc.box('Or leave this paper out of the KB and note why')


def action_tasks_md(entries, checked=frozenset(), run_name=''):
    """entries: [(paper_id, index_row, proposal, title, review_path, screening record)]."""
    open_entries = [e for e in entries if e[2].get('decision') not in DONE]
    counts = {}
    for e in open_entries:
        kind = OUTCOMES.get(e[2].get('decision'), ('fix and re-run',))[0]
        counts[kind] = counts.get(kind, 0) + 1
    doc = _Doc(checked)
    doc.add(f"# Action tasks{f': {run_name}' if run_name else ''}", '',
            f"{len(open_entries)} papers need a decision from you"
            + (' (' + ', '.join(f'{n} {k}' for k, n in sorted(counts.items())) + ')' if counts else '')
            + f"; {len(entries) - len(open_entries)} done.", '',
            '> Tick a box (`[x]`) as you finish it; ticks are kept when this file is regenerated.',
            '> Run the commands from `agents/action`. Each paper\'s field sources, Mapper changes and sample rows are in `action_reviews/<paper>.md`.',
            '> Sources the Mapper could not map are also listed in `source_mapping_tasks.md`.', '')
    if not open_entries:
        doc.add('Nothing to do.')
        return doc.text()
    doc.add('## Contents', '')
    for pid, row, proposal, title, *_ in open_entries:
        kind = OUTCOMES.get(proposal.get('decision'), ('fix and re-run',))[0]
        doc.add(f"- [{pid} · {title}](#{_anchor(pid, title)}): {kind}")
    for pid, row, proposal, title, review, record in open_entries:
        decision = proposal.get('decision')
        doc.entry = pid
        doi = row.get('doi') or ''
        doc.add('', '---', '', f"## {pid} · {title}", '',
                ' · '.join(x for x in (f"[{doi}](https://doi.org/{doi})" if doi else None, f"paper `{pid}`",
                                        f"review [{review.name}](action_reviews/{review.name})") if x), '')
        label = row.get('screening_label')
        verification = proposal.get('verification')
        verifier = '' if verification is None else (' · verifier approved' if verification.get('approved') else ' · verifier not approved')
        doc.add(f"**Action outcome:** `{decision}`{verifier}"
                + (f" · screening label `{label}` ({LABELS.get(label, label)})" if label else ''), '')
        doc.add('**Why it needs you**', '', f"- {OUTCOMES.get(decision, OUTCOMES['failed'])[1]}")
        if decision != 'needs_digitization':
            doc.add(*[f"  - {p}" for p in _problems(proposal)])
        doc.add('', '**What the agent did**', '', *[f'- {line}' for line in _done_lines(proposal, record)], '')
        confirm = _confirm(proposal)
        if confirm:
            doc.add('**Decisions to confirm** (the agent chose these; tick each you agree with)', '')
            for text in confirm:
                doc.box(text)
            doc.add('')
        doc.add('**Actions**', '')
        _actions(doc, decision, run_name, row.get('doi') or pid, row.get('kb_thread_id') or '', review)
        doc.add('')
    return doc.text()


def _entries(run):
    run = Path(run)
    reports = desk_layout.reports_dir(run)
    try:
        index = json.loads((reports / 'paper_status_index.json').read_text())
    except (OSError, ValueError):
        return []
    entries = []
    rows = []
    for key, row in sorted(index.items()):
        streams = row.get('streams') or {}
        explicit = {sid: st for sid, st in streams.items() if st.get('kb_proposal_path') != row.get('kb_proposal_path')}
        rows.append((key, row, None))
        # Further measurement streams of the same paper, each its own proposal (one per stream).
        rows += [(key, {**row, **st, 'processing_status': st.get('processing_status')}, sid) for sid, st in sorted(explicit.items())]
        if len(rows) and rows[-1 - len(explicit)][2] is None:   # the paper-level row is one of its streams
            top = next((sid for sid, st in streams.items() if st.get('kb_proposal_path') == row.get('kb_proposal_path')), None)
            rows[-1 - len(explicit)] = (key, row, top)
    for key, row, stream in rows:
        proposal_path = row.get('kb_proposal_path')
        if not proposal_path:
            continue
        path = Path(proposal_path)
        path = path if path.is_absolute() else ACTION_DIR / path
        # The index can name the attempt's draft ('-candidate.json'); use the attempt's latest saved file.
        attempt = path.name.rsplit('-', 1)[0]
        later = sorted(path.parent.glob(f'{attempt}-*.json'), key=lambda f: f.stat().st_mtime)
        path = later[-1] if later else path
        try:
            proposal = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        pid = row.get('paper_id') or row.get('entry_id') or key
        multi = len(row.get('streams') or {}) > 1
        try:
            record = json.loads(desk_layout.record_file(run, pid).read_text())
            record = record.get('record') or record
        except (OSError, ValueError):
            record = {}
        title = (record.get('paper') or {}).get('title')
        name = re.sub(r'[^A-Za-z0-9]+', '_', str(key)).strip('_')
        if multi and stream:   # one section and review file per measurement stream
            review = reports / 'action_reviews' / f'{name}__{stream[:8]}.md'
            review = review if review.exists() else reports / 'action_reviews' / f'{name}.md'
            pid, title = f'{pid}__{stream[:8]}', f'{title or key} [stream {stream[:8]}]'
        else:
            review = reports / 'action_reviews' / f'{name}.md'
        entries.append((pid, row, proposal, _clean(title or key, 110), review, record))
    return entries


def write_action_tasks(run):
    path = desk_layout.reports_dir(run) / 'action_tasks.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(action_tasks_md(_entries(run), read_checked(path), Path(run).name))
    return path


if __name__ == '__main__':
    print('wrote', write_action_tasks(sys.argv[1]))
