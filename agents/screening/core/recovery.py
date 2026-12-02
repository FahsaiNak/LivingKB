"""Targeted requests for existing owners; no separate recovery agent or budget."""
import hashlib
import json
from .schema import FACT_OWNER
from .tools import valid_tool_ref


TOOLS = {
    'reader': ['search_paper', 'read_section', 'read_required_context'],
    'locator': ['read_section', 'list_data_sources', 'peek_table', 'verify_data_access'],
    'librarian': ['kb_lookup'],
}


def requests(state):
    gaps = {}
    for item in state.get('unsupported', []):
        if item['fact'] in FACT_OWNER:
            gaps[('fact', item['fact'])] = item['reason']
    for field in state.get('missing_fields', []):
        gaps[('field', field)] = state.get('reconciliation', {}).get('missing_reasons', {}).get(field, 'Field evidence is missing.')
    for fact in state.get('unresolved', []):
        if fact not in FACT_OWNER:
            continue
        arguments = [v.get('argument', '') for debate in state.get('debate', [])
                     if debate.get('cycle', 0) == state['replans']
                     for v in debate.get('critic', []) if v['fact'] == fact and v.get('argument')]
        gaps[('fact', fact)] = 'Critic dispute: ' + (arguments[-1] if arguments else 'Deciding evidence remains unresolved.')
    return [{'kind': kind, 'target': target, 'owner': 'reader' if kind == 'field' else FACT_OWNER[target],
             'reason': reason, 'tools': TOOLS['reader' if kind == 'field' else FACT_OWNER[target]]}
            for (kind, target), reason in sorted(gaps.items())]


def _content(value):
    if isinstance(value, dict):
        return {k: _content(v) for k, v in value.items() if k not in {'tool_call_id', 'created_at', 'retrieved_at'}}
    if isinstance(value, list):
        return [_content(v) for v in value]
    return value


def evidence_signature(state):
    """Successful tool content; new call IDs or reinterpretation alone are not progress."""
    log = state.get('tool_log', [])
    content = {json.dumps([call['tool'], _content(call['result'])], sort_keys=True)
               for call in log if valid_tool_ref(call['id'], log)}
    return hashlib.sha256(json.dumps(sorted(content)).encode()).hexdigest()


def stop_reason(state, cfg):
    if not requests(state):
        return 'no_remaining_targeted_gap'
    if state['replans'] >= cfg.max_replans:
        return 'replan_budget_exhausted'
    attempts = state.get('recovery', {}).get('attempts', [])
    if attempts and attempts[-1]['cycle'] == state['replans']:
        if attempts[-1]['evidence_before'] == evidence_signature(state):
            return 'no_new_evidence'
    return None
