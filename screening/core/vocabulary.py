"""Versioned field meanings; vocabulary entries are never observations."""
import json
from pathlib import Path

VOCABULARY = json.loads((Path(__file__).resolve().parents[1]/'vocabulary/opkc_fields.json').read_text())


def guidance(fields=None):
    names = fields or VOCABULARY['fields']
    return '\n'.join(f"{name}: {entry['definition']} Candidates: {', '.join(entry['aliases'])}. "
                     f"Require: {entry['evidence_required']} Avoid: {' '.join(entry['counterexamples'])}"
                     for name, entry in VOCABULARY['fields'].items() if name in names)


def accepted_mappings(fields, evidence, paper, log):
    from .inspection import field_evidence_ok
    mappings = {}
    calls = {c['id']: c for c in log}
    for field, status in fields.items():
        items = evidence.get(field, [])
        if field not in VOCABULARY['fields'] or status == 'missing' or not field_evidence_ok(items, paper, log):
            continue
        columns = []
        for ev in items:
            call = calls.get(ev.get('tool_call_id'), {})
            result = call.get('result', {})
            if call.get('tool') == 'verify_data_access':
                for column in result.get('columns', {}).values():
                    if ev['quote'] == column:
                        columns.append({'tool_call_id':call['id'], 'column':column})
        mappings[field] = {'status':status, 'evidence':items, 'source_columns':columns,
                           'vocabulary_version':VOCABULARY['version']}
    return mappings
