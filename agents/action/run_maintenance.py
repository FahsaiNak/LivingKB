"""KB-maintenance agent CLI.

  python run_maintenance.py queue                      # which screened papers are ready
  python run_maintenance.py run-screened KEY           # KEY = DOI or paper_id from the index
  python run_maintenance.py run-screened --all --interactive
  python run_maintenance.py run paper.md               # standalone, no screening context
  python run_maintenance.py approve THREAD_ID          # resume a paused review
  python run_maintenance.py reject  THREAD_ID

Choose the model (flags go before the command; the key comes from agent/keys.py or the environment):
  python run_maintenance.py --provider openai --model gpt-4o-mini run-screened KEY
  python run_maintenance.py --provider anthropic run-screened --all
  python run_maintenance.py --provider openai --base-url http://localhost:1234/v1 --model my-model run paper.md
  python run_maintenance.py --verifier-provider anthropic run-screened KEY   # independent verifier

The screener's folder comes from --screening-dir or $SCREENING_DIR.
Papers whose label was copied from the gold fixture (demo_auto_curator)
are skipped unless --allow-demo is given.
"""
import argparse
import os
import uuid
import json
import re
import sys
from pathlib import Path

from langgraph.types import Command

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from agents.common import runtime, desk_layout, memory


# >>> NEW: model flags. They must be applied BEFORE maintain_graph is imported, because the
# model is built at import time, so they are pre-parsed here and written to the environment.
# API keys are deliberately NOT a flag (they would end up in shell history): use agent/keys.py or env vars.
# allow_abbrev=False matters: otherwise a "--mode" option would be read as "--model".
def _model_args():
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    p.add_argument("--config",type=Path,help="user configuration JSON")
    g = p.add_argument_group("model selection (put these BEFORE the command)")
    g.add_argument("--provider", choices=["ollama", "openai", "anthropic"], help="default: $KB_PROVIDER or ollama")
    g.add_argument("--model", help="model name, default: $KB_MODEL or the provider's default")
    g.add_argument("--base-url", help="custom endpoint, e.g. http://localhost:1234/v1")
    g.add_argument("--verifier-provider", choices=["ollama", "openai", "anthropic"])
    g.add_argument("--verifier-model")
    return p


if __name__ == "__main__":   # when imported (e.g. by tests) the importer sets the environment itself
    _parser = _model_args()
    _pre, _ = _parser.parse_known_args()
    try:
        if _pre.config:
            os.environ['LIVINGKB_CONFIG'] = str(_pre.config.expanduser().resolve())
        runtime.load()
    except ValueError as exc:
        _parser.error(str(exc))
    for _value, _env in ((_pre.provider, "KB_PROVIDER"), (_pre.model, "KB_MODEL"), (_pre.base_url, "KB_BASE_URL"),
                         (_pre.verifier_provider, "KB_VERIFIER_PROVIDER"), (_pre.verifier_model, "KB_VERIFIER_MODEL")):
        if _value:
            os.environ[_env] = _value

from agent import application, intake, llm, settings
from maintain_graph import graph   # noqa: E402

# processing_status values this agent writes into the screener's index.
STATUS_MAP = {
    "applied": "kb_updated",
    "approved_manual": "kb_proposal_approved",   # saved to data/proposals/, apply by hand
    "rejected": "kb_proposal_rejected",
    "no_change": "kb_no_change",
    "failed": "kb_agent_failed",
    'needs_digitization':'kb_review_pending',
    'needs_source_bytes':'kb_review_pending',
}


def _config(thread_id):
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 80}


def _new_thread(label):
    return f"{label}-{uuid.uuid4().hex}"


def _paper_identity(result):
    """(title, doi) for this run, from the screening record when present, else the
    proposal's source_doi / paper path. Either value may be None for a standalone run."""
    paper = ((result.get("screening") or {}).get("paper")) or {}
    title = paper.get("title")
    proposal = result.get("proposal")
    doi = (paper.get("doi")
           or getattr(proposal, "source_doi", None)
           or result.get("screening_key"))
    return title, doi


def _short(value, limit=160):
    text = ' '.join(str(value).split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _change_lines(change):
    """Readable before -> after lines for one Mapper change (a field, the time basis, or a whole context)."""
    field, before, after = change.get('field'), change.get('before') or {}, change.get('after') or {}
    if field != '*':
        return [f"  {field}: {_short(before)} -> {_short(after)}"]
    lines = []
    for key in ('time_unit', 'time_anchor', 'time_quote', 'time_quote_source', 'raw_scale', 'raw_units', 'cohort'):
        if before.get(key) != after.get(key):
            lines.append(f"  {key}: {_short(before.get(key))!s} -> {_short(after.get(key))!s}")
    old, new = before.get('bindings') or {}, after.get('bindings') or {}
    for name in sorted(set(old) | set(new)):
        if old.get(name) != new.get(name):
            lines.append(f"  {name}: {_short(old.get(name))} -> {_short(new.get(name))}")
    return lines or ['  (no field-level differences)']


def print_mapping_amendment(amendment):
    """Show the Mapper's amendment so it is approved together with the final diff."""
    if not amendment:
        return
    print(f"\nMAPPER AMENDMENT (screened source interpretation changed before extraction): "
          f"{amendment.get('status')} via {amendment.get('method', '?')}")
    if amendment.get('error'):
        print('  error:', amendment['error'])
    for issue in amendment.get('issues_before') or []:
        print('  resolved/open issue before:', issue)
    for issue in amendment.get('issues_after') or []:
        print('  still open:', issue)
    for change in amendment.get('changes') or []:
        for line in _change_lines(change):
            print(line)


def print_result(result):
    print("\n" + "=" * 70 + "\nWORKFLOW RESULT\n" + "=" * 70)
    print("Status:", "awaiting review" if result.get("__interrupt__") else result.get("status"))
    title, doi = _paper_identity(result)
    if title:
        print("PAPER:", title)
    if doi:
        print("DOI:", doi)
    p = result.get("proposal")
    if p:
        print(f"\nACTION: {p.action}\n\nREASONING:\n{p.reasoning_summary}\n\nCONFIDENCE: {p.confidence}\n\nCHANGES:")
        for c in p.changes:
            print(f"  {c.field}: {c.old_value!r} -> {c.new_value!r}")
    v = result.get("validation")
    if v:
        print("\nVALIDATION:", v.valid)
        for x in v.errors:
            print("  ERROR:", x)
        for x in v.warnings:
            print("  WARNING:", x)
    v = result.get("verification")
    if v:
        print("\nVERIFICATION:", v.approved, "\n  ", v.summary)
        for x in v.errors:
            print("  ERROR:", x)
    for x in result.get("failure") or []:
        print("  FAILURE:", x)
    others = (result.get('planning_context') or {}).get('other_sources') or []
    if others:
        print(f"\nOTHER VERIFIED TABLES ({len(others)}), best first -- extract one next with "
              f"run-screened <KEY> --source-mapping-id <ID>:")
        for o in others:
            where = (o.get('file') or '?').rsplit('/', 1)[-1] + (f" [{o['sheet']}]" if o.get('sheet') else '')
            print(f"  {o.get('source_mapping_id')}  {where}  measurement={o.get('measurement')}  ({o.get('readiness')})")
    pending = result.get('__interrupt__')
    memory_note = pending[0].value.get('memory_note') if pending else None
    if memory_note:
        print('\n' + memory_note)
    from maintain_graph import mapping_amendment as _amendment
    print_mapping_amendment(pending[0].value.get('mapping_amendment') if pending else _amendment(result))
    review_path = pending[0].value.get('proposal_path') if pending else None
    if review_path or result.get("proposal_path"):
        print("\nProposal saved:", review_path or result["proposal_path"])
    if result.get('application_plan'):
        plan = result['application_plan']
        print(f"\nConcrete row operations: {len(plan['operations'])}; KB before: {plan['before_sha256']}")
        print('Exact diff:', review_path or result.get('proposal_path'))
    if result.get('receipt_path'):
        print('Application receipt:', result['receipt_path'])


def _ask_human(result, config):
    """Prompt in-process, resume the graph, repeat until it stops pausing."""
    while result.get("__interrupt__"):
        payload = result["__interrupt__"][0].value
        print_result(result)
        for w in payload.get("warnings", []):
            print("  WARNING:", w)
        answer = input("\nApprove this change? [approve/reject]: ").strip().lower()
        result = graph.invoke(Command(resume="approve" if answer == "approve" else "reject"), config)
    return result


def _stream_count(result):
    known = result.get('planning_context') or {}
    return len(known.get('sources') or [])


def active_stream(result):
    """The source mapping (measurement stream) this run extracted."""
    known = result.get('planning_context') or {}
    sources = known.get('sources') or []
    index = known.get('active_source_index', 0)
    return result.get('source_mapping_id') or (sources[index].get('source_mapping_id') if 0 <= index < len(sources) else None)


def _record_status(result, thread_id):
    """Write this run's outcome into the screener's status index."""
    key = result.get("screening_key")
    if not key:
        return
    if result.get("__interrupt__"):
        status = "kb_review_pending"
    else:
        status = STATUS_MAP.get(result.get("status"), "kb_agent_failed")
    try:
        intake.mark_status(result["screening_dir"], key, result["screening_record_id"], status,
                           stream=active_stream(result), thread_id=thread_id, proposal_path=result.get("proposal_path"),
                           receipt_path=result.get('receipt_path'), application_id=result.get('application_id'))
    except (RuntimeError, OSError) as exc:
        if not result.get('receipt_path'):
            raise
        print('KB application has a durable receipt; screening status needs reconciliation:', exc)
        print('Replay without inserting again: python run_maintenance.py recover-application', result['application_id'])
        return
    print(f"Index: {key} -> {status}")


REVIEW_COLUMNS = ['GlobalIndivID', 'InfectionID', 'TimeDays', 'SampleID', 'BiomarkerQuantity', 'Units',
                  'BelowLOD', 'LOD_max', 'SampleSource']


def _md(text, limit=220):
    return ' '.join(str(text if text is not None else '').split()).replace('|', '\\|')[:limit]


def _unique(items):
    seen, out = set(), []
    for item in items or []:
        key = re.sub(r'[\W_]+', ' ', str(item).replace('(restated by the verifier) ', '')).casefold().strip()[:200]
        if key not in seen:
            seen.add(key); out.append(item)
    return out


def review_markdown(proposal, thread_id=None, other_sources=None):
    """A short, human-readable review of one saved proposal: what to confirm, how each KB field is
    sourced, what the Mapper changed, the verifier's verdict and sample rows -- instead of the raw JSON."""
    plan = (proposal.get('proposal') or {}).get('extraction_plan') or {}
    application = proposal.get('application_plan') or {}
    rows = [op.get('after') or {} for op in application.get('operations') or []]
    verification = proposal.get('verification') or {}
    decision = proposal.get('decision')
    lines = [f"# Review: {proposal.get('screening_record_id') or 'proposal'}", '',
             f"- **Outcome:** {decision} · action `{(proposal.get('proposal') or {}).get('action')}` · "
             f"**{len(rows)} rows** to add" + (f" · KB before `{str(application.get('before_sha256'))[:12]}`" if rows else ''),
             f"- **Verifier:** {'approved' if verification.get('approved') else 'not approved'}"]
    if thread_id and decision == 'review_pending':
        lines += [f"- **Decide** (from `agents/action`): `python run_maintenance.py approve {thread_id}` "
                  f"or `python run_maintenance.py reject {thread_id}`"]
    confirm = _unique(list(proposal.get('warnings') or []) + list(verification.get('warnings') or []))
    if confirm:
        lines += ['', '## Decisions to confirm (tick them in ../action_tasks.md)', ''] + [f'- {_md(w, 400)}' for w in confirm]
    fields = plan.get('fields') or {}
    if fields:
        lines += ['', '## How each KB field is sourced', '', '| Field | From | Evidence quote |', '| --- | --- | --- |']
        for name, binding in fields.items():
            source = f"column `{binding.get('column')}`" if binding.get('column') else f"value **{_md(binding.get('value'), 60)}**"
            lines.append(f"| {name} | {source} | {_md(binding.get('quote'), 160) or '—'} |")
        lines += ['', f"Time: unit `{plan.get('time_unit')}`, anchor `{_md(plan.get('time_anchor'), 80)}`, "
                      f"evidence `{_md(plan.get('time_quote'), 120)}`"]
    amendment = proposal.get('mapping_amendment') or {}
    if amendment:
        lines += ['', '## Mapper (screened interpretation changed before extraction)', '',
                  f"- result: {amendment.get('status')} via {amendment.get('method')}"]
        for change in amendment.get('changes') or []:
            lines += [f'- {_md(line.strip(), 300)}' for line in _change_lines(change)]
        lines += [f'- still open: {_md(i)}' for i in amendment.get('issues_after') or []]
    problems = _unique(list(verification.get('errors') or []) + [f for f in proposal.get('failure') or []
                                                                  if 'Repeated identical invalid proposal' not in f])
    if problems:
        lines += ['', '## Problems blocking approval', ''] + [f'- {_md(x, 400)}' for x in problems]
    if rows:
        picks = rows[:5]
        picks += [r for r in rows if r.get('SampleID')][:2] + [r for r in rows if str(r.get('BelowLOD')) == 'true'][:2]
        picks = [r for i, r in enumerate(picks) if r not in picks[:i]][:10]
        lines += ['', f'## Sample rows ({len(picks)} of {len(rows)})', '',
                  '| ' + ' | '.join(REVIEW_COLUMNS) + ' |', '| ' + ' | '.join('---' for _ in REVIEW_COLUMNS) + ' |']
        lines += ['| ' + ' | '.join(_md(r.get(c), 40) for c in REVIEW_COLUMNS) + ' |' for r in picks]
        constants = {c: rows[0].get(c) for c in ('Pathogen', 'IndivSpecies', 'AssayType', 'Biomarker', 'StudyID', 'DOI')}
        lines += ['', 'Same on every row: ' + ', '.join(f'{k} = `{_md(v, 60)}`' for k, v in constants.items())]
    if other_sources:
        lines += ['', '## Other verified tables (extract next with `--source-mapping-id`)', '']
        lines += [f"- `{o.get('source_mapping_id')}` {(o.get('file') or '').rsplit('/', 1)[-1]}"
                  + (f" [{o['sheet']}]" if o.get('sheet') else '') + f" — {o.get('measurement')} ({o.get('readiness')})"
                  for o in other_sources]
    return '\n'.join(lines).rstrip() + '\n'


def write_review(proposal_path, thread_id=None, other_sources=None, screening_dir=None, paper_key=None, stream=None):
    """Write the review summary for a saved proposal JSON. With a screening run, it goes to
    <run>/reports/action_reviews/<paper>.md (latest attempt per paper, next to the run's other task
    reports); otherwise next to the proposal as <proposal>.review.md. Returns its path."""
    path = Path(proposal_path)
    text = review_markdown(json.loads(path.read_text()), thread_id, other_sources)
    text += f'\nFull proposal and exact diff: `{path.resolve()}`\n'
    if screening_dir:
        text = text.replace('\n', '\n\nBack to the checklist: [action_tasks.md](../action_tasks.md)\n', 1)
        key = paper_key or (path.name.split('-')[1] if path.name.count('-') >= 2 else path.stem)
        name = re.sub(r'[^A-Za-z0-9]+', '_', str(key)).strip('_') + (f'__{stream[:8]}' if stream else '')
        target = Path(screening_dir) / 'reports' / 'action_reviews' / f'{name}.md'
        target.parent.mkdir(parents=True, exist_ok=True)
    else:
        target = path.with_name(path.name.removesuffix('.json') + '.review.md')
    target.write_text(text)
    return target


def record_mapping_task(result):
    """Keep reports/source_mapping_tasks.md in the screening run current: list the selected source when the
    Mapper could not make it ready, remove it once it is mapped. This is where a curator is needed."""
    from maintain_graph import mapping_amendment
    screening_dir, key = result.get('screening_dir'), result.get('screening_key')
    known = result.get('planning_context') or {}
    sources = known.get('sources') or []
    index = known.get('active_source_index', 0)
    if not (screening_dir and key and 0 <= index < len(sources)):
        return None
    source = sources[index]
    amendment = mapping_amendment(result) or {}
    reports = Path(screening_dir) / 'reports'
    store_path = reports / 'source_mapping_tasks.json'
    try:
        store = json.loads(store_path.read_text())
    except (OSError, ValueError):
        store = {}
    entry_key = f"{key}|{source.get('source_mapping_id')}"
    ready = (source.get('extraction_readiness') or {}).get('status') == 'ready'
    if ready:
        store.pop(entry_key, None)
    else:
        store[entry_key] = {'paper': key, 'source_mapping_id': source.get('source_mapping_id'),
                            'file': (source.get('file') or '').rsplit('/', 1)[-1], 'sheet': source.get('sheet'),
                            'open_issues': amendment.get('issues_after') or (source.get('extraction_readiness') or {}).get('issues', []),
                            'mapper': amendment.get('method') or amendment.get('status') or 'not run',
                            'action_status': result.get('status') or ('awaiting review' if result.get('__interrupt__') else None)}
    reports.mkdir(parents=True, exist_ok=True)
    store_path.write_text(json.dumps(store, indent=2) + '\n')
    lines = ['# Source mapping tasks', '',
             f'{len(store)} selected data sources could not be mapped automatically by action (the Mapper ran first).', '',
             '> Fix the evidence for each listed issue, then re-run action for that source:',
             '> `python run_maintenance.py --screening-dir <run> run-screened <paper> --source-mapping-id <id>`', '']
    for item in store.values():
        where = item['file'] + (f" [{item['sheet']}]" if item.get('sheet') else '')
        lines += [f"## {item['paper']} · `{where}`", '', f"- source mapping id: `{item['source_mapping_id']}`",
                  f"- Mapper: {item['mapper']}; action: {item['action_status']}", '- still open:']
        lines += [f'  - {issue}' for issue in item['open_issues']] or ['  - (none recorded)']
        lines.append('')
    (reports / 'source_mapping_tasks.md').write_text('\n'.join(lines).rstrip() + '\n')
    return entry_key


# Terminal statuses that a human approve/reject produced (no_change / failed / pending are not
# a recorded human choice). approve covers both the applied CSV write and an approved manual plan.
_HUMAN_DECISION = {'applied': 'approve', 'approved_manual': 'approve', 'rejected': 'reject'}


def _remember_decision(result):
    """Persist the human's approve/reject decision for this paper, when one was made this run."""
    try:
        path = memory.store_path()
    except (ValueError, OSError):
        return
    if path is None or result.get('__interrupt__'):
        return
    decision = _HUMAN_DECISION.get(result.get('status'))
    if not decision:
        return
    title, doi = _paper_identity(result)
    if not doi:
        return
    proposal = result.get('proposal')
    warnings = (result.get('validation').warnings if result.get('validation') else None) or []
    try:
        memory.remember_action(path, doi, decision=decision,
                               action=getattr(proposal, 'action', None),
                               warnings=warnings, source_mapping_id=active_stream(result),
                               record_id=result.get('screening_record_id'),
                               proposal_path=result.get('proposal_path'))
    except (ValueError, OSError) as exc:
        print('human decision not remembered:', exc)


def _finish(result, thread_id):
    print_result(result)
    _record_status(result, thread_id)
    _remember_decision(result)
    try:
        record_mapping_task(result)
    except (OSError, ValueError, KeyError) as exc:
        print('source mapping task report not updated:', exc)
    pending = result.get('__interrupt__')
    path = (pending[0].value.get('proposal_path') if pending else None) or result.get('proposal_path')
    if path and Path(path).exists():
        try:
            review = write_review(path, thread_id, (result.get('planning_context') or {}).get('other_sources'),
                                  result.get('screening_dir'), result.get('screening_key'),
                                  active_stream(result) if _stream_count(result) > 1 else None)
            print('Review summary:', review)
        except (OSError, ValueError, KeyError) as exc:
            print('review summary not written:', exc)
    if result.get('screening_dir'):
        try:
            from review_report import write_action_tasks
            print('Action tasks:', write_action_tasks(result['screening_dir']))
        except (OSError, ValueError, KeyError) as exc:
            print('action task list not written:', exc)
    if result.get("__interrupt__"):
        print(f"\nPaused for review. Resume with:\n  python run_maintenance.py approve {thread_id}"
              f"\n  python run_maintenance.py reject {thread_id}")


def run_screened(screening_dir, key, allow_demo=False, interactive=False, source_mapping_id=None,
                 retry_failed=False, auto_recruit=None):
    item = intake.load_intake(screening_dir, key, allow_demo, retry_failed, stream=source_mapping_id)
    if item.handoff:
        from agent.planning import prefer_offset_time
        item.handoff = prefer_offset_time(item.handoff, Path(item.record_path).resolve().parent)
    thread_id = _new_thread(f"kb-{item.record['record_id']}")
    config = _config(thread_id)
    state = {
        'source_mapping_id':source_mapping_id,
        "auto_recruit": settings.auto_recruit() if auto_recruit is None else auto_recruit,
        "paper_path": str(item.record_path.resolve()),
        "paper_text": item.paper_text,
        "handoff": item.handoff, "source_verified": item.source_verified,
        "paper_source_path": item.paper_source_path,
        "screening": item.record,
        "screening_dir": str(Path(screening_dir).resolve()),
        "screening_key": item.key,
        "screening_record_id": item.record["record_id"],
        'workflow_configuration':settings.effective_config(),
        "attempt": 0, "max_attempts": runtime.load()['action']['max_attempts'], "agent_feedback": [], "status": "running",
    }
    if item.envelope:
        state["envelope"] = item.envelope
    if item.data_acquisition:
        state["data_acquisition"] = item.data_acquisition
    if item.preparation:
        state["preparation"] = item.preparation
    run_folder = desk_layout.run_dir(item.record_path)
    reports = desk_layout.reports_dir(run_folder)
    if not reports.is_dir():
        reports = run_folder  # preserve legacy status-index placement
    record_configuration(reports, state['workflow_configuration'], thread_id)
    result = graph.invoke(state, config)
    if interactive:
        result = _ask_human(result, config)
    _finish(result, thread_id)
    return result


def record_configuration(reports, configuration, thread_id):
    """One reports/action_configuration.json per run: each distinct action configuration once, with
    the threads that used it (each proposal JSON also keeps its own exact configuration)."""
    path = Path(reports) / 'action_configuration.json'
    try:
        saved = json.loads(path.read_text())['configurations']
    except (OSError, ValueError, KeyError, TypeError):
        saved = []
    entry = next((e for e in saved if e.get('configuration') == configuration), None)
    if entry is None:
        entry = {'configuration': configuration, 'threads': []}
        saved.append(entry)
    if thread_id not in entry['threads']:
        entry['threads'].append(thread_id)
    path.write_text(json.dumps({'configurations': saved}, indent=2) + '\n')
    return path


def run_standalone(paper_path, interactive=False, auto_recruit=None):
    p = Path(paper_path)
    if p.suffix.lower() == ".json":
        # Screening JSON must pass intake; rejected records are never paper text.
        return run_screened(str(p.parent), p.name, interactive=interactive, auto_recruit=auto_recruit)
    thread_id = _new_thread(p.stem)
    config = _config(thread_id)
    result = graph.invoke({
        "paper_path": str(paper_path), "paper_text": p.read_bytes().decode("utf-8"),
        "source_verified": True, "paper_source_path": str(p.resolve()),
        "auto_recruit": settings.auto_recruit() if auto_recruit is None else auto_recruit,
        'workflow_configuration':settings.effective_config(),
        "attempt": 0, "max_attempts": runtime.load()['action']['max_attempts'], "agent_feedback": [], "status": "running",
    }, config)
    if interactive:
        result = _ask_human(result, config)
    _finish(result, thread_id)
    return result


def resume(thread_id, decision):
    result = graph.invoke(Command(resume=decision), _config(thread_id))
    _finish(result, thread_id)


def recover_application(application_id):
    receipt = application.recover(application_id)
    context = application.journal(application_id)['plan'].get('context') or {}
    print('Application receipt:', receipt['receipt_path'])
    if context.get('screening_key'):
        try:
            intake.mark_status(context['screening_dir'], context['screening_key'], context['screening_record_id'],
                'kb_updated', receipt_path=receipt['receipt_path'], application_id=application_id)
        except (RuntimeError, OSError) as exc:
            print('KB application is recorded; screening status needs reconciliation:', exc)
    return receipt


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[_model_args()])   # >>> CHANGED: + model flags
    ap.add_argument("--screening-dir", default=os.environ.get("SCREENING_DIR"),
                    help="a screening run folder, e.g. <repo>/desk/runs/<run> (or set SCREENING_DIR)")
    sub = ap.add_subparsers(dest="command")

    q = sub.add_parser("queue")
    q.add_argument("--allow-demo", action="store_true")

    r = sub.add_parser("run-screened")
    r.add_argument("key", nargs="?", help="DOI or paper_id from the status index")
    r.add_argument("--all", action="store_true")
    r.add_argument("--allow-demo", action="store_true")
    r.add_argument('--interactive',action=argparse.BooleanOptionalAction,default=runtime.load()['execution']['interactive'],help='prompt for approval in this process')
    r.add_argument('--source-mapping-id',help='resume a specific verified measurement task from a coverage report')
    r.add_argument('--all-streams', action='store_true',
                   help='after the best-ranked measurement stream, extract every other verified stream of the paper, '
                        'each as its own proposal')
    r.add_argument('--retry-failed', action='store_true',
                   help='re-run a paper whose last action attempt failed (a failed attempt changed nothing in the KB)')
    r.add_argument('--auto-recruit', action=argparse.BooleanOptionalAction, default=settings.auto_recruit(),
                   help='automatically add (recruit) a verified paper that is NOT already in the KB, without the '
                        'human approval pause; a paper already represented (duplicate data or a DAI label) stays '
                        'no_action. Default from config action.auto_recruit / $KB_AUTO_RECRUIT.')

    s = sub.add_parser("run")
    s.add_argument("paper")
    s.add_argument('--interactive',action=argparse.BooleanOptionalAction,default=runtime.load()['execution']['interactive'])
    s.add_argument('--auto-recruit', action=argparse.BooleanOptionalAction, default=settings.auto_recruit(),
                   help='automatically add (recruit) a paper not already in the KB, without the human approval pause')

    sub.add_parser("approve").add_argument("thread_id")
    review_parser = sub.add_parser("review", help="write a human-readable <proposal>.review.md for a saved proposal")
    review_parser.add_argument("proposal", type=Path)
    review_parser.add_argument("--thread-id")
    review_parser.add_argument("--paper-key", help="paper DOI or ID; with --screening-dir the review goes to its reports")
    sub.add_parser("reject").add_argument("thread_id")
    sub.add_parser('recover-application').add_argument('application_id')
    export = sub.add_parser('export-handoff', help='reuse a ready screening decision with portable source bytes')
    export.add_argument('key')
    export.add_argument('--inbox', required=True, type=Path)
    export.add_argument('--artifact-root', type=Path, help='root containing the acquisition manifest file paths')
    export.add_argument('--output', required=True, type=Path)
    export.add_argument('--allow-demo', action='store_true')

    a = ap.parse_args()
    key_is_file = getattr(a, 'key', None) and Path(a.key).is_file()
    if a.command in ('queue', 'run-screened', 'export-handoff') and not a.screening_dir and not key_is_file:
        ap.error('--screening-dir is required: a screening run folder such as desk/runs/<run>')
    if a.command in ("run-screened", "run"):   # >>> NEW: say which model is in use
        print(f"Model: {llm.describe('main')}  |  verifier: {llm.describe('verifier')}")

    if a.command == "queue":
        ready, skipped = intake.list_ready(a.screening_dir, a.allow_demo)
        print("READY:" + ("" if ready else " (none)"))
        for key in ready:
            print(f"  {key}")
        print("SKIPPED:")
        for key, why in skipped:
            print(f"  {key}: {why}")
    elif a.command == "run-screened":
        if a.all:
            keys = intake.list_ready(a.screening_dir, a.allow_demo)[0]
        elif a.key:
            key_path = Path(a.key)
            if key_path.is_file():
                keys = [key_path.name]
                a.screening_dir = str(key_path.parent)
            else:
                keys = [a.key]
        else:
            ap.error("give a KEY or --all")
        for key in keys:
            result = run_screened(a.screening_dir, key, a.allow_demo, a.interactive, a.source_mapping_id,
                                  a.retry_failed, a.auto_recruit)
            if a.all_streams:
                for other in ((result or {}).get('planning_context') or {}).get('other_sources') or []:
                    print(f"\n===== next stream {other.get('source_mapping_id', '')[:12]} of {key}")
                    try:
                        run_screened(a.screening_dir, key, a.allow_demo, a.interactive,
                                     other['source_mapping_id'], a.retry_failed, a.auto_recruit)
                    except ValueError as exc:   # e.g. this stream is already pending review
                        print('skipped:', exc)
    elif a.command == "run":
        run_standalone(a.paper, a.interactive, a.auto_recruit)
    elif a.command == "review":
        print('Review summary:', write_review(a.proposal, a.thread_id, screening_dir=a.screening_dir,
                                              paper_key=a.paper_key))
    elif a.command == "approve":
        resume(a.thread_id, "approve")
    elif a.command == "reject":
        resume(a.thread_id, "reject")
    elif a.command == 'recover-application':
        recover_application(a.application_id)
    elif a.command == 'export-handoff':
        print(intake.export_handoff(a.screening_dir, a.key, a.inbox, a.output,
                                    artifact_root=a.artifact_root, allow_demo=a.allow_demo))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
