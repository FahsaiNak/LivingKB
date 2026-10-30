"""Mandatory paper preparation before the existing screening graph is invoked."""
import json
from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from core.paper import load_paper
from desk import load_desk


class DeskState(TypedDict, total=False):
    entries: list
    index: int
    preparation: dict
    record: dict
    data_acquisition: dict
    status: str
    error: str
    rows: list


def run_desk(desk_path, inbox, output, prepare_fn, screen_fn, acquire_fn=None):
    output, inbox = Path(output), Path(inbox)
    output.mkdir(parents=True, exist_ok=True)

    def load(state):
        return {'entries':load_desk(desk_path), 'index':0, 'rows':[]}

    def prepare(state):
        entry = state['entries'][state['index']]
        report = {}
        try:
            report = prepare_fn(entry['doi'], **({'url':entry['url']} if entry.get('url') else {}))
            if not isinstance(report, dict):
                raise ValueError('preparation response must be an object')
            if not report.get('delivered'):
                raise ValueError(report.get('reason') or report.get('message') or 'paper preparation failed')
            paper = load_paper(report['paper_id'], fixtures=inbox, verify=True)
            if entry['doi'] and paper['meta']['doi'] != entry['doi']:
                raise ValueError('prepared DOI does not match desk entry')
        except (ValueError, OSError, KeyError, TypeError) as exc:
            return {'preparation':report, 'record':None, 'data_acquisition':None, 'status':'preparation_failed', 'error':str(exc)}
        return {'preparation':{**report, 'doi':paper['meta']['doi']}, 'record':None, 'data_acquisition':None, 'status':'ready', 'error':None}

    def screen(state):
        try:
            if screen_fn is None:
                return {'record':None, 'status':'prepared'}
            record = screen_fn(state['preparation']['paper_id'])
            status = 'pending_review' if record['review']['required'] and not record['review']['curator'] else 'screened'
            return {'record':record, 'status':status}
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
        row = {'doi':entry['doi'] or state['preparation'].get('doi'), **({'url':entry['url']} if entry.get('url') else {}), 'status':state['status'], 'preparation':state['preparation'],
               'record':state['record'], 'data_acquisition':state['data_acquisition'], 'error':state['error']}
        (output / f"{state['index']:03d}.json").write_text(json.dumps(row, indent=2) + '\n')
        rows = state['rows'] + [row]
        (output / 'summary.json').write_text(json.dumps(rows, indent=2) + '\n')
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
        if acquire_fn and s.get('record') and s['record']['label']['status'] in {'DE','DE-NEA','DME','DME*','DAI'}
        else 'persist_result')
    graph.add_edge('acquire_data', 'persist_result')
    graph.add_conditional_edges('persist_result', lambda s:'prepare_paper' if s['index']<len(s['entries']) else END)
    count = len(load_desk(desk_path))
    result = graph.compile().invoke({}, {'recursion_limit':max(10, count * 4 + 5)})
    if not count:
        (output / 'summary.json').write_text('[]\n')
    return result['rows']
