"""Mandatory bounded data inspection, using file identities supplied by tools."""
import json
import re

from .data_access import inspect_source
from .tools import ToolBox


def paper_sources(paper):
    sources = []
    for section, body in paper['sections'].items():
        for match in re.finditer(r'(?im)^[#* \t]*((?:table|fig(?:ure)?\.?)\s+[sS]?\d+[a-z]?)\b[^\n]*', body):
            marker = match.group(1)
            kind = 'table' if marker.lower().startswith('table') else 'figure'
            sources.append({'source_id': f'paper-{len(sources)}', 'format': kind,
                            'section': section, kind: marker, 'relevance_quote': match.group(0).strip('#* ')[:400]})
    return sources


def _priority(source):
    name = source.get('file', '').lower()
    return (source['format'] not in {'.csv', '.tsv', '.xlsx', 'table'},
            any(word in name for word in ('calibrat', 'readme', '_lod', 'code')), name)


def _preview_prompt(source):
    result = {k: v for k, v in source.items() if k != 'head'}
    result['head'] = [[str(cell or '')[:80] for cell in row[:20]] for row in source.get('head', [])[:4]]
    return result


def inspect_data(state, ctx):
    from .steps import _paper, _done
    if state.get('inspection'):
        return _done('inspect_data', 'reuse completed bounded inspection')
    paper = _paper(state['paper_id'], ctx)
    box = ToolBox(paper, 'locator', 'inspect', backend=getattr(ctx, 'tool_backend', None))
    catalog = box.call('list_data_sources', {})['result']
    inventory, previews, seen = [], [], set()
    budget = ctx.cfg.max_inspection_previews
    for source in sorted(catalog.get('sources', []), key=_priority):
        source = dict(source)
        identity = source.get('sha256') or (source.get('url'), source.get('file'), source.get('section'), source.get('table'), source.get('figure'))
        if identity in seen:
            inventory.append({**source, 'status': 'duplicate'})
            continue
        seen.add(identity)
        if source['format'] not in {'.csv', '.tsv', '.xlsx', 'table', 'figure'}:
            inventory.append({**source, 'status': 'unsupported_format'})
            continue
        if len(previews) >= budget:
            inventory.append({**source, 'status': 'budget_limited'})
            continue
        if source.get('file'):
            result = box.call('peek_table', {'url': source['url'], 'file': source['file']})['result']
            sheets = result.get('sheets', [])
            selections = [None] + [s for s in sheets if s != result.get('sheet')][:2]
            for sheet in selections:
                if len(previews) >= budget:
                    break
                if sheet is not None:
                    result = box.call('peek_table', {'url': source['url'], 'file': source['file'], 'sheet': sheet})['result']
                sid = source['source_id'] + (f'-sheet-{sheets.index(sheet)}' if sheet is not None else '')
                preview = {**source, 'source_id': sid, 'sheet': result.get('sheet'),
                           'head': result.get('head', []), 'error': result.get('error')}
                previews.append(preview)
                inventory.append({k: v for k, v in {**preview, 'status': 'inaccessible' if preview['error'] else 'previewed'}.items() if k != 'head'})
        elif source['format'] == 'table':
            result = inspect_source(box, section=source['section'], table=source['table'], relevance_quote=source['relevance_quote'])
            previews.append({**source, 'head': result.get('preview', []), 'error': result.get('reason')})
            inventory.append({**source, 'status': 'previewed' if result.get('preview') else 'unpreviewable', 'reason': result.get('reason')})
        else:
            previews.append({**source, 'head': [], 'error': None})
            inventory.append({**source, 'status': 'caption_only'})
    usable = {s['source_id']: s for s in previews if s.get('head') or s['format'] == 'figure'}
    errors, verified, decisions = [], [], []
    if usable:
        columns = sorted({str(cell).strip() for source in usable.values() for cell in (source.get('head') or [[]])[0] if cell})
        schema = {'type': 'object', 'properties': {'mappings': {'type': 'array', 'maxItems': budget,
            'items': {'type': 'object', 'properties': {
                'source_id': {'enum': list(usable)}, 'relevance': {'enum': ['individual_kinetics', 'other', 'uncertain']},
                **{k: {'enum': [''] + columns} for k in ('id_column', 'time_column', 'value_column')},
                'reason': {'type': 'string', 'maxLength': 240}},
                'required': ['source_id', 'relevance', 'id_column', 'time_column', 'value_column', 'reason'],
                'additionalProperties': False}}}, 'required': ['mappings']}
        user = f"Paper: {paper['meta']['title']}\nSOURCES:\n" + json.dumps([_preview_prompt(s) for s in usable.values()])
        for attempt in range(ctx.cfg.max_mapping_attempts):
            out = ctx.llm.complete('locator.map_sources', paper['id'],
                'Select relevant individual-level pathogen kinetics sources from the actual previews. '
                'Use only supplied source IDs and exact headers. Map the individual identifier, time and pathogen '
                'measurement columns. Calibration/assay-storage experiments, model code and aggregate/pool data '
                'are not individual-host kinetics. Do not infer clinical day 0 from storage time. '
                'Use other or uncertain when appropriate. For figures use empty column names.',
                user + ('\nPrevious mapping errors: ' + json.dumps(errors) if attempt else ''), schema, tier=state.get('tier', 'small'))
            decisions.extend(out.get('mappings', []))
            new_errors = []
            for mapping in out.get('mappings', []):
                source = usable.get(mapping.get('source_id'))
                if source is None:
                    new_errors.append('unknown source_id; choose only a supplied source')
                    continue
                entries = [e for e in inventory if e['source_id'] == source['source_id']]
                for entry in entries:
                    entry.update(relevance=mapping.get('relevance'), reason=mapping.get('reason'),
                                 status='irrelevant' if mapping.get('relevance') == 'other' else 'uncertain')
                if mapping.get('relevance') != 'individual_kinetics':
                    continue
                args = {k: source[k] for k in ('url', 'file', 'section', 'table', 'figure', 'relevance_quote', 'sheet') if source.get(k)}
                args.update({k: mapping.get(k, '') for k in ('id_column', 'time_column', 'value_column')})
                call = box.call('verify_data_access', args)
                for entry in entries:
                    entry['status'] = call['result'].get('status', 'unverified')
                    entry['reason'] = call['result'].get('reason', mapping.get('reason'))
                if call['result'].get('status') in {'verified', 'source_verified'}:
                    verified.append(call)
                else:
                    new_errors.append({'source_id': source['source_id'], 'reason': call['result'].get('reason', call['result'].get('error'))})
            errors = new_errors
            if verified or not errors:
                break
    facts = {}
    if verified:
        evidence = [{'tool_call_id': c['id']} for c in verified]
        facts = {'access': {'value': 'public', 'owner': 'locator', 'evidence': evidence},
                 'data_exists': {'value': 'yes', 'owner': 'locator', 'evidence': evidence}}
    status = ('budget_limited' if any(s['status'] == 'budget_limited' for s in inventory) else
              'blocked' if catalog.get('error') else 'complete')
    return {'inspection': {'status': status, 'inventory': inventory, 'previews': previews,
                           'mapping_errors': errors, 'mapping_decisions': decisions,
                           'acquisition_status': catalog.get('status'),
                           'source_errors': catalog.get('source_errors', []) + ([catalog['error']] if catalog.get('error') else []),
                           'verified_sources': len(verified)},
            'facts': facts, 'tool_log': box.calls,
            **_done('inspect_data', f'{len(previews)} previews; {len(verified)} verified sources; {status}')}


def _evidence_text(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _evidence_text(item)
    elif isinstance(value, list):
        for item in value:
            yield from _evidence_text(item)


def field_evidence_ok(items, paper, log):
    from .paper import normalize, quote_in_paper
    from .tools import valid_tool_ref
    if not items:
        return False
    for item in items:
        quote = item.get('quote', '')
        ref = item.get('tool_call_id')
        if ref:
            if not valid_tool_ref(ref, log) or len(quote.strip()) < 2:
                return False
            result = next(c['result'] for c in log if c['id'] == ref)
            if not any(normalize(quote) in normalize(text) for text in _evidence_text(result)):
                return False
        elif not quote_in_paper(quote, paper):
            return False
    return True


def validated_identifier_assignments(plans, paper, log):
    return {key: plan for key, plan in plans.items()
            if key in {'IndivID', 'StudyID'} and plan.get('basis')
            and field_evidence_ok(plan.get('evidence', []), paper, log)}


def reconcile_fields(state, ctx):
    from copy import deepcopy
    from . import prompts
    from .schema import NECESSARY_FIELDS, EVIDENCE_ITEM, owner_schema
    from .rules import derive_label
    from .steps import _paper, _done, _fmt_tool
    paper = _paper(state['paper_id'], ctx)
    label = derive_label({k: v['value'] for k, v in state['facts'].items()}, state['necessary'])[0]
    sources = [c for c in state['tool_log'] if c['tool'] == 'verify_data_access'
               and c['result'].get('status') in {'verified', 'source_verified'}]
    if label in {'NA', 'MO', 'DAI'} and not sources:
        return {'reconciliation': {'status': 'not_required', 'reason': 'scientific exclusion or KB relation; no verified data preview'},
                **_done('reconcile_fields', 'no verified preview to reconcile for this exclusion/KB case')}
    box = ToolBox(paper, 'reader', f"reconcile{state['replans']}", backend=getattr(ctx, 'tool_backend', None))
    context = box.call('read_required_context', {})
    log = state['tool_log'] + box.calls
    schema = deepcopy(owner_schema('reader'))
    item = deepcopy(EVIDENCE_ITEM)
    item['required'] = ['quote']
    item['properties']['quote']['maxLength'] = 240
    schema['properties']['necessary_evidence'] = {'type': 'object', 'properties': {
        k: {'type': 'array', 'items': item} for k in NECESSARY_FIELDS}, 'required': NECESSARY_FIELDS}
    schema['required'].append('necessary_evidence')
    candidates = {k: [] for k in NECESSARY_FIELDS}
    for field, snippets in context['result']['snippets'].items():
        candidates[field] += [{'quote': hit['quote'][:240], 'tool_call_id': context['id']}
                              for hit in snippets[:2]]
    candidates['DOI'] = [{'quote': paper['meta']['doi'], 'tool_call_id': context['id']}]
    for source in sources:
        result = source['result']
        columns = result.get('columns', {})
        for field, key in [('IndivID', 'individual_id'),
                           ('TimeDays', 'time'), ('BiomarkerQuantity', 'measurement')]:
            if columns.get(key):
                candidates[field].insert(0, {'quote': columns[key], 'tool_call_id': source['id']})
        headers = (result.get('preview') or [[]])[0] if isinstance(result.get('preview'), list) else []
        for header in headers:
            text = str(header or '')
            for field, pattern in [('Units', r'(?i)copies|/m[lL]|log10|Ct|Cq|PFU|TCID'),
                                   ('AssayType', r'(?i)RT.{0,3}q?PCR|culture|plaque')]:
                if re.search(pattern, text):
                    candidates[field].insert(0, {'quote': text, 'tool_call_id': source['id']})
        measurement = columns.get('measurement', '')
        if re.search(r'(?i)copies|/m[lL]|log10|Ct|Cq|PFU|TCID', measurement):
            candidates['Units'].insert(0, {'quote': measurement, 'tool_call_id': source['id']})
    schema['properties']['missing_reasons'] = {'type': 'object', 'properties': {
        k: {'type': 'string', 'maxLength': 200} for k in NECESSARY_FIELDS}, 'required': NECESSARY_FIELDS}
    schema['required'].append('missing_reasons')
    evidence = [_fmt_tool(c, 1200) for c in sources]
    user = (f"Paper: {paper['meta']['title']} (DOI {paper['meta']['doi']})\n"
            + 'Current reader facts: ' + json.dumps({k: v for k, v in state['facts'].items() if v.get('owner') == 'reader'})
            + '\nFields previously unresolved: ' + json.dumps([k for k in NECESSARY_FIELDS if state['necessary'].get(k) == 'missing'])
            + '\nFIELD_EVIDENCE (candidate quotes; evaluate, do not blindly copy):\n' + json.dumps({k: v[:4] for k, v in candidates.items()})
            + '\nVerified source previews:\n' + '\n'.join(evidence)
            + f"\nPaper context [{context['id']}]:\n" + json.dumps(context['result'], ensure_ascii=False))
    out = ctx.llm.complete('reader.reconcile', paper['id'], prompts.FACT_GUIDE + '\n'
        'Reconcile your eligibility facts and every required field using the paper AND verified previews. '
        'A file with calibration or sample-storage data is not necessarily clinical kinetics. '
        'Do not infer day 0 onset/exposure from an undefined day or enrollment header alone. '
        'Units may be established by a measured-biomarker column header; IDs/time may be in the file, '
        'while species/assay/pathogen may be in the paper. New clinical record collection is not secondary reuse. '
        'Keep missing when uncertain. Every present/derivable field MUST cite an exact quote from the paper '
        'or a source/context tool result; for tool quotes include its actual tool_call_id. '
        'DOI is the source publication DOI, not StudyID. StudyID is encouraged, not essential. '
        'Biomarker names what is measured; BiomarkerQuantity is its numeric measurement. '
        'IndivSpecies is separate from IndivID. IndivID may be assignable only if evidence shows '
        'how individuals can be reliably distinguished and identifier_assignments.IndivID explains the plan. '
        'Never assign identity from row order, pooled samples, or invented patient linkage. '
        'Use documented event-relative TimeDays, including first positive, enrollment or inoculation '
        'when explicitly defined; do not require symptom onset specifically. '
        'For every missing field explain the specific remaining gap in missing_reasons; '
        'explicitly reconsider supplied header evidence instead of repeating an earlier missing status. '
        'Missing reasons are empty for supported fields. '
        'Do not invent evidence, files, species, units or anchors. Keep quotes under 240 characters.',
        user, schema, tier=state.get('tier', 'small'))
    fields, evidence, rejected = {}, {}, []
    assignments = validated_identifier_assignments(out.get('identifier_assignments', {}), paper, log)
    for field in NECESSARY_FIELDS:
        status = out.get('necessary', {}).get(field, 'missing')
        items = out.get('necessary_evidence', {}).get(field, [])
        if (status in {'present', 'derivable'} or field == 'IndivID' and status == 'assignable' and 'IndivID' in assignments) and field_evidence_ok(items, paper, log):
            fields[field], evidence[field] = status, items
        else:
            fields[field] = 'missing'
            if status != 'missing':
                rejected.append(field)
    facts = {k: {**v, 'owner': 'reader'} for k, v in out.get('facts', {}).items()
             if k in {'in_domain', 'empirical', 'granularity'}}
    return {'facts': facts, 'necessary': fields, 'necessary_evidence': evidence,
            'identifier_assignments': assignments,
            'reconciliation': {'status': 'complete', 'rejected_fields': rejected,
                               'missing_reasons': {k: ('Supplied field evidence failed the exact-quote/tool-reference check' if k in rejected else
                                    out.get('missing_reasons', {}).get(k) or 'Field not established with valid evidence')
                                                   for k, v in fields.items() if v == 'missing'},
                               'context_tool_call_id': context['id'], 'source_tool_call_ids': [c['id'] for c in sources]},
            'tool_log': box.calls, **_done('reconcile_fields',
                f"{sum(v != 'missing' for v in fields.values())}/{len(fields)} fields supported; rejected {rejected}")}
