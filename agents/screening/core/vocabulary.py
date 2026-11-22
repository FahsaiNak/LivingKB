"""Versioned field meanings; vocabulary entries are never observations."""
import json
import re
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parents[3] / 'KB/opkc/schema.json'
OPKC_SCHEMA = json.loads(SCHEMA_PATH.read_text())
# Admission checks use only essential fields; all agents share their meanings.
VOCABULARY = {**OPKC_SCHEMA, 'fields': {
    k: v for k, v in OPKC_SCHEMA['fields'].items() if v['tier'] == 'essential'
}}


def guidance(fields=None):
    names = fields or VOCABULARY['fields']
    return '\n'.join(f"{name}: {entry['definition']} Candidates: {', '.join(entry['aliases'])}. "
                     f"Require: {entry['evidence_required']} Derivations: {' '.join(entry['allowed_derivations'])} Avoid: {' '.join(entry['counterexamples'])}"
                     for name, entry in VOCABULARY['fields'].items() if name in names)


def field_mapping_ok(field, items, paper, log):
    from .inspection import field_evidence_ok
    from .paper import normalize
    if not field_evidence_ok(items,paper,log):return False
    if field == 'DOI':
        doi = normalize(paper.get('meta',{}).get('doi',''))
        return bool(doi) and any(re.search(r'(?<![\w/])'+re.escape(doi)+r'(?![\w/(-]|\.[\w])',normalize(e.get('quote','')),re.I) for e in items)
    return True


def accepted_mappings(fields, evidence, paper, log):
    mappings = {}
    calls = {c['id']: c for c in log}
    for field, status in fields.items():
        items = evidence.get(field, [])
        if field not in VOCABULARY['fields'] or status == 'missing' or not field_mapping_ok(field, items, paper, log):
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
