"""Mandatory paper preparation before the existing screening graph is invoked."""
import json
import sys
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

from langgraph.graph import StateGraph, START, END

from core.paper import load_paper
from core.llm import LLMBackendError
from core.task_report import write_task_files
from desk import load_desk

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agents.common import desk_layout, handoff


def _verified_version_change(requested, meta, report):
    if not isinstance(meta.get('retrieval'), dict):
        return False
    proof = meta['retrieval'].get('version_resolution')
    if (not isinstance(proof, dict) or proof != report.get('version_resolution')
            or proof.get('requested_doi') != requested or report.get('requested_doi') != requested
            or proof.get('resolved_doi') != meta['doi']):
        return False
    steps = proof.get('steps')
    if not isinstance(steps, list) or not 1 <= len(steps) <= 4:
        return False
    current, seen = requested, {requested}
    providers = {'biorxiv':('api.biorxiv.org','/details/biorxiv/'),
                 'medrxiv':('api.biorxiv.org','/details/medrxiv/'),
                 'elife':('api.elifesciences.org','/articles/'),
                 'arxiv':('export.arxiv.org','/api/query')}
    for step in steps:
        if not isinstance(step, dict) or step.get('verified') is not True:
            return False
        if step.get('relation') not in {'published_version','version_of_record'}:
            return False
        if step.get('requested_doi') != current or step.get('provider') not in providers:
            return False
        if not isinstance(step.get('evidence_url'), str):
            return False
        evidence = urlsplit(step['evidence_url'])
        host, path = providers[step['provider']]
        if evidence.scheme != 'https' or evidence.hostname != host or not evidence.path.startswith(path):
            return False
        current = step.get('resolved_doi')
        if not isinstance(current, str) or current in seen:
            return False
        seen.add(current)
    return current == meta['doi']


class DeskState(TypedDict, total=False):
    entries: list
    index: int
    preparation: dict
    record: dict
    data_acquisition: dict
    status: str
    error: str
    rows: list
    skip: bool
    backend_failed: bool


def run_desk(desk_path, inbox, output, prepare_fn, screen_fn, acquire_fn=None, resume=False,
             reuse_preparation=None,acquisition_report_fn=None):
    """reuse_preparation: an earlier run directory whose preparation results are taken as they are
    (prepared papers are re-verified against the inbox; unprepared ones are not retried)."""
    output, inbox = Path(output), Path(inbox)
    reports = desk_layout.reports_dir(output)
    reports.mkdir(parents=True, exist_ok=True)
    entries = load_desk(desk_path)
    reused = {}
    if reuse_preparation is not None:
        # Matched by DOI (or URL), so a subset desk can reuse a full run's preparation.
        old_summary = desk_layout.reports_dir(reuse_preparation)/'summary.json'
        if not old_summary.exists():
            old_summary = Path(reuse_preparation)/'summary.json'   # run created before reports/
        rows = json.loads(old_summary.read_text(encoding='utf-8'))
        reused = {(row.get('doi') or row.get('url')): row for row in rows}
        absent = [entry['doi'] or entry.get('url') for entry in entries if (entry['doi'] or entry.get('url')) not in reused]
        if absent:
            raise ValueError(f'reused preparation run has no entry for: {absent[:3]}')
    summary_path = reports/'summary.json'
    if resume and not summary_path.exists():
        raise ValueError('resume requires an existing run summary (reports/summary.json)')
    previous = json.loads(summary_path.read_text(encoding='utf-8')) if resume else []
    by_id = {row['paper_id']: row for row in previous if row.get('paper_id')}
    by_key = {key: row for row in previous if not row.get('paper_id') for key in (row.get('url'), row.get('doi')) if key}

    def previous_for(entry):
        return by_id.get(entry['paper_id']) or by_key.get(entry.get('url') or entry['doi'])

    def load(state):
        return {'entries':entries, 'index':0, 'rows':[]}

    def prepare(state):
        entry = state['entries'][state['index']]
        old = previous_for(entry)
        if old:
            if old['status'] in {'screened', 'pending_review', 'pending_recovery'} or (old['status'] == 'prepared' and screen_fn is None):
                return {k:old[k] for k in ('preparation','record','data_acquisition','status','error')} | {'skip':True}
        report = {}
        if reused:
            row = reused[entry['doi'] or entry.get('url')]
            report = row.get('preparation') or {}
            if row['status'] in {'awaiting_full_text', 'preparation_failed'} or not report.get('paper_id'):
                return {'preparation':report, 'record':None, 'data_acquisition':None,
                        'status':row['status'] if row['status'] in {'awaiting_full_text', 'preparation_failed'} else 'preparation_failed',
                        'error':row.get('error') or 'no reusable preparation', 'skip':False}
            try:
                paper = load_paper(report['paper_id'], fixtures=inbox, verify=True)
            except (ValueError, OSError, KeyError) as exc:
                return {'preparation':report, 'record':None, 'data_acquisition':None, 'status':'preparation_failed',
                        'error':f'reused preparation no longer valid: {exc}', 'skip':False}
            return {'preparation':{**report, 'doi':paper['meta']['doi'], 'reused_from':str(reuse_preparation)},
                    'record':None, 'data_acquisition':None, 'status':'ready', 'error':None, 'skip':False}
        try:
            report = prepare_fn(entry['doi'], **({'url':entry['url']} if entry.get('url') else {}))
            if not isinstance(report, dict):
                raise ValueError('preparation response must be an object')
            if not report.get('delivered'):
                if report.get('status') == 'awaiting_full_text':
                    return {'preparation':report, 'record':None, 'data_acquisition':None,
                            'status':'awaiting_full_text', 'error':report.get('reason'), 'skip':False}
                raise ValueError(report.get('reason') or report.get('message') or 'paper preparation failed')
            paper = load_paper(report['paper_id'], fixtures=inbox, verify=True)
            if (entry['doi'] and paper['meta']['doi'] != entry['doi']
                    and not _verified_version_change(entry['doi'], paper['meta'], report)):
                raise ValueError('prepared DOI does not match desk entry')
        except (ValueError, OSError, KeyError, TypeError) as exc:
            return {'preparation':report, 'record':None, 'data_acquisition':None, 'status':'preparation_failed', 'error':str(exc), 'skip':False}
        return {'preparation':{**report, 'doi':paper['meta']['doi']}, 'record':None, 'data_acquisition':None, 'status':'ready', 'error':None, 'skip':False}

    def screen(state):
        try:
            if screen_fn is None:
                return {'record':None, 'status':'prepared'}
            record = screen_fn(state['preparation']['paper_id'])
            pending = record.get('review_status') == 'pending' if 'review_status' in record else record['review']['required'] and not record['review']['curator']
            recovery = record.get('verification_resolution', {}).get('route') == 'recovery_needed'
            status = ('pending_recovery' if recovery else 'pending_review') if pending else 'screened'
            return {'record':record, 'status':status}
        except LLMBackendError as exc:
            return {'record':None, 'status':'screening_failed', 'error':f'{type(exc).__name__}: {exc}', 'backend_failed':True}
        except Exception as exc:
            return {'record':None, 'status':'screening_failed', 'error':f'{type(exc).__name__}: {exc}'}

    def acquire(state):
        try:
            result = acquire_fn(state['preparation']['paper_id'])
        except Exception as exc:
            result = {'status':'failed', 'error':f'{type(exc).__name__}: {exc}'}
        return {'data_acquisition':result}

    def persist(state):
        entry = state['entries'][state['index']]
        acquisition=state['data_acquisition']
        if acquisition is None and acquisition_report_fn and state['preparation'].get('paper_id'):
            acquisition=acquisition_report_fn(state['preparation']['paper_id'])
        row = {'paper_id':entry['paper_id'], 'doi':entry['doi'] or state['preparation'].get('doi'), **({'url':entry['url']} if entry.get('url') else {}), 'status':state['status'], 'preparation':state['preparation'],
               'record':state['record'], 'data_acquisition':acquisition, 'error':state['error']}
        if state.get('skip'):
            row = {**previous_for(entry), 'paper_id':entry['paper_id']}
        else:
            path=desk_layout.record_file(output,entry['paper_id'])
            path.parent.mkdir(parents=True,exist_ok=True)
            if row.get('record'):
                row['handoff'] = handoff.build(row, inbox, path.parent)
            if acquisition is not None:
                paper_dir=output/entry['paper_id'];paper_dir.mkdir(parents=True,exist_ok=True)
                (paper_dir/'acquisition.json').write_text(json.dumps(acquisition,indent=2)+'\n', encoding='utf-8')
            path.write_text(json.dumps(row, indent=2) + '\n', encoding='utf-8')
        rows = state['rows'] + [row]
        later = [old for old in map(previous_for, state['entries'][len(rows):]) if old]
        summary_path.write_text(json.dumps(rows + later, indent=2) + '\n', encoding='utf-8')
        write_task_files(output, rows + later)
        return {'rows':rows, 'index':state['index'] + 1}

    graph = StateGraph(DeskState)
    graph.add_node('load_desk', load)
    graph.add_node('prepare_paper', prepare)
    graph.add_node('screen_paper', screen)
    graph.add_node('acquire_data', acquire)
    graph.add_node('persist_result', persist)
    graph.add_edge(START, 'load_desk')
    graph.add_conditional_edges('load_desk', lambda s:'prepare_paper' if s['entries'] else END)
    graph.add_conditional_edges('prepare_paper', lambda s:'screen_paper' if s['status']=='ready' else 'persist_result')
    graph.add_conditional_edges('screen_paper', lambda s:'acquire_data'
        if acquire_fn and s.get('record') and s['record']['label']['status'] in {'DE','DE-NEA','DME','DAI'}
        else 'persist_result')
    graph.add_edge('acquire_data', 'persist_result')
    graph.add_conditional_edges('persist_result', lambda s:'prepare_paper'
        if not s.get('backend_failed') and s['index']<len(s['entries']) else END)
    count = len(load_desk(desk_path))
    result = graph.compile().invoke({}, {'recursion_limit':max(10, count * 4 + 5)})
    if not count:
        summary_path.write_text('[]\n', encoding='utf-8')
    return result['rows']
