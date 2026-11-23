"""Evidence-backed source interpretation, separate from structural preview checks."""
import json
import re

from .inspection import field_evidence_ok
from .rules import assess_eligibility
from .tools import ToolBox
from agents.common.interpretation import CONTEXT_SCHEMA, assess, normalize_bindings
from agents.common.mappings import mapping_id


def source_signature(call):
    result = call['result']
    digest=(result.get('location') or {}).get('sha256')
    if digest:
        return mapping_id({'sha256':digest,'source':result})
    return json.dumps({'location': result.get('location'), 'columns': result.get('columns')}, sort_keys=True)


def source_evidence(call, context):
    """Stable choices bind every quoted text fragment to its real origin."""
    result = call['result'];columns = result.get('columns', {});rid = call['id']
    def tool_quote(quote):return {'quote': quote, 'tool_call_id': rid}
    measurement = columns.get('measurement')
    caption = result.get('preview') if isinstance(result.get('preview'), str) else None
    choices = {'measurement': [tool_quote(measurement or caption)] if measurement or caption else [],
               'units': [], 'assay': [], 'individual_time': []}
    if re.search(r'(?i)copies|/m[lL]|log10|Ct|Cq|PFU|TCID', measurement or caption or ''):
        choices['units'].append(tool_quote(measurement or caption))
    choices['individual_time'] = [tool_quote(columns[k]) for k in ('individual_id', 'time') if columns.get(k)]
    if caption:choices['individual_time'].append(tool_quote(caption))
    fields = {'units': ['Units'], 'assay': ['AssayType'], 'individual_time': ['TimeDays', 'IndivID']}
    for dimension, names in fields.items():
        for name in names:
            choices[dimension] += [{'quote': hit['quote'][:240], 'tool_call_id': context['id'], 'section': hit['section']}
                                   for hit in context['result']['snippets'].get(name, [])[:2]]
    return {dimension: {f'{rid}/{dimension}/{i}': proof for i, proof in enumerate(proofs)}
            for dimension, proofs in choices.items()}


def _expand_evidence(review, choices):
    selected = review.get('evidence', {})
    return {**review, 'evidence_ids': selected,
            'invalid_evidence_ids': [str(e) for key, ids in selected.items() for e in ids
                                     if key not in choices or not isinstance(e, str) or e not in choices[key]],
            'evidence': {key: [choices[key][e] for e in ids if isinstance(e, str) and e in choices[key]]
                         for key, ids in selected.items() if key in choices}}


def review_sources(state, ctx):
    from .steps import _paper, _done
    if assess_eligibility({k: v['value'] for k, v in state['facts'].items()})['status'] in {'ineligible', 'already_included'}:
        return _done('review_sources', 'scientific exclusion/KB relation; no public-data handoff')
    coverage = state.get('data_coverage', {})
    if coverage.get('status') == 'all' and coverage.get('verified') and coverage.get('critic_confirmed'):
        return _done('review_sources', 'verified complete KB coverage; no new extraction handoff')
    paper = _paper(state['paper_id'], ctx)
    reviews = dict(state.get('source_reviews', {}))
    candidates = [c for c in state['tool_log'] if c['tool'] == 'verify_data_access'
                  and c['result'].get('status') in {'verified', 'source_verified'}]
    groups = {}
    for call in candidates:groups.setdefault(source_signature(call), []).append(call)
    pending = []
    for calls in groups.values():
        cached = next((reviews[c['id']] for c in calls if c['id'] in reviews), None)
        if cached and (cached['status'] in {'relevant', 'irrelevant'} or cached.get('last_replan') == state['replans']):
            for call in calls:reviews[call['id']] = cached
        else:pending.append(calls[0])
    unique_reviews = {v['representative_call_id']: v for v in reviews.values()}
    remaining = max(0, ctx.cfg.max_source_reviews - sum(v.get('attempts', 1) for v in unique_reviews.values()))
    active = pending[:remaining]
    item = {'type': 'object', 'properties': {
        'source_id': {'enum': [c['id'] for c in active]},
        'relevance': {'enum': ['relevant', 'irrelevant', 'uncertain']},
        'measurement_kind': {'enum': ['pathogen_load', 'other_biomarker', 'clinical_score', 'calibration', 'unknown']},
        'biomarker': {'type': 'string', 'maxLength': 100},
        'units': {'type': 'string', 'maxLength': 100}, 'assay': {'type': 'string', 'maxLength': 100},
        'reason': {'type': 'string', 'maxLength': 240},
        'extraction_context': CONTEXT_SCHEMA,
        'evidence': {'type': 'object', 'properties': {
            key: {'type': 'array', 'maxItems': 2, 'items': {'type': 'string'}}
            for key in ('measurement', 'units', 'assay', 'individual_time')},
            'required': ['measurement', 'units', 'assay', 'individual_time']}},
        'required': ['source_id', 'relevance', 'measurement_kind', 'biomarker', 'units', 'assay', 'reason', 'evidence'],
        'additionalProperties': False}
    schema = {'type': 'object', 'properties': {'sources': {'type': 'array', 'maxItems': len(active), 'items': item}}, 'required': ['sources']}
    reader = {}
    critic = {}
    box = ToolBox(paper, 'reader', f"source-context-{state['replans']}-{len(state['tool_log'])}")
    if active:
        context_call = box.call('read_required_context', {'fields': ['Units', 'AssayType', 'TimeDays', 'IndivID'], 'offset': state['replans']*4})
        choices = {c['id']: source_evidence(c, context_call) for c in active}
        context = {'paper': {k: paper['meta'][k] for k in ('doi', 'title')},
                   'field_evidence': state.get('necessary_evidence', {}),
                   'previous_review_issues': {k: v['reason'] for k, v in reviews.items() if v['status'] == 'uncertain' and k == v['representative_call_id']},
                   'paper_sections': {k: v[:1500] for k, v in paper['sections'].items()
                                      if re.search(r'(?i)method|measurement|assay|data|result', k)}}
        source_payload = []
        for call in active:
            result = call['result'];head = result.get('preview') or []
            if isinstance(head, list) and head:
                header = list(map(str, head[0]));cols = result.get('columns', {})
                indices = [header.index(str(v)) for v in cols.values() if str(v) in header]
                head = [[str('' if row[i] is None else row[i])[:80] for i in indices if i < len(row)] for row in head[:4]]
            source_payload.append({'source_id': call['id'], 'columns': result.get('columns', {}),
                'previous_reader': reviews.get(call['id'], {}).get('reader', {}),
                'evidence_choices': choices[call['id']],
                'location': {k: v for k, v in result.get('location', {}).items() if k in {'file', 'sheet', 'table', 'figure', 'section', 'row_offset'}},
                'preview': head, 'verification_scope': result.get('verification_scope')})
        system = ('Assess the scientific relevance of each exact source/worksheet/measurement, not merely the paper. '
            'A structurally valid ID/time/value table does not establish pathogen kinetics. '
            'Require repeated individual-host pathogen measurements, appropriate units, assay and time linkage. '
            'Exception: pooled vector surveillance qualifies when each pool has a quantitative pathogen value '
            'linked to its trap/site and date over time. '
            'Milk colour/consistency, weight, clinical scores, calibration, pooled host samples and model simulations '
            'cannot substitute for pathogen-load observations. Other biomarkers are not automatically in scope. '
            'RT-qPCR cycle threshold (Ct/Cq) values ARE pathogen-load observations (an inverse log scale); '
            'they are in scope with units Ct/Cq and need no conversion to copies. '
            'For relevant sources select supplied evidence IDs for measurement identity, units, assay and individual/time linkage. '
            'Return the evidence IDs, not quotes or tool references; the harness attaches their exact text and origins. '
            'Use evidence choices belonging to this source and dimension only. '
            'Select the measurement choice for this exact column or caption. '
            'Paper evidence may establish assay/units, but must actually describe this selected measurement. '
            'When unresolved use uncertain, with empty evidence arrays if necessary. No external facts or guessed units.')
        system += (' Also provide extraction_context when source semantics can be established: identify the actual cohort, '
            'primary/reused/model-derived origin, raw quantity scale, time basis and canonical field bindings. '
            'Each binding needs an exact quote and explicit selected_source/current_cohort scope, or unknown. '
            'Give a binding either column (a source column name) or value (a literal stated value), never both. '
            'Distinguish current observations from literature comparisons, generic examples and fitted curves. '
            'Read copy columns as converted genome copies, not upstream Ct; do not apply first-positive timing '
            'to days_since_peak. A source may remain eligible while extraction context needs mapping or digitization. '
            'Use unknown fields and issues rather than guessing. An external cohort needs its source publication.')
        # A full scoped context fits one source per bounded response. Equivalent
        # artifact/mapping aliases were coalesced above rather than reread.
        for start in range(0, len(active)):
            batch_ids = {active[start]['id']}
            item['properties']['source_id']['enum'] = sorted(batch_ids)
            schema['properties']['sources']['maxItems'] = len(batch_ids)
            for dimension, prop in item['properties']['evidence']['properties'].items():
                allowed = [e for rid in batch_ids for e in choices[rid][dimension]]
                prop['items'] = {'enum': allowed} if allowed else {'const': '__no_evidence_available__'}
            payload = json.dumps({'sources': [x for x in source_payload if x['source_id'] in batch_ids],
                                  'context': context}, ensure_ascii=False)
            out = ctx.llm.complete('reader.sources', paper['id'], system, payload, schema, tier=state['tier'])
            reader.update({r['source_id']: _expand_evidence(r, choices[r['source_id']]) for r in out.get('sources', []) if r.get('source_id') in batch_ids})
            # Same evidence contract, independent model family and explicit challenge instruction.
            out = ctx.llm.complete('critic.sources', paper['id'], system +
                ' Independently challenge the Reader interpretation; confirm relevance only when evidence supports it. '
                'Agreement with the Reader is not evidence. Inspect the selected quantity, not a nearby viral-load field.',
                payload + '\nReader assessments:\n' + json.dumps({k: v for k, v in reader.items() if k in batch_ids}), schema, tier=state['tier'])
            critic.update({r['source_id']: _expand_evidence(r, choices[r['source_id']]) for r in out.get('sources', []) if r.get('source_id') in batch_ids})
    for call in pending:
        rid = call['id'];r = reader.get(rid, {});c = critic.get(rid, {})
        result = call['result'];column = result.get('columns', {}).get('measurement')
        # Explicitly non-pathogen clinical fields from the observed false-positive case.
        clinical = bool(column and re.fullmatch(r'(?i)(?:FR|RR|FL|RL)\s+(?:colou?r|cons)|CMT\s+(?:FR|RR|FL|RL)|Milk Bucket Weight.*', column))
        def evidence_errors(review):
            proof = review.get('evidence', {})
            measurement = proof.get('measurement', [])
            errors = ['unrecognized evidence IDs'] if review.get('invalid_evidence_ids') else []
            if review.get('relevance') != 'relevant' or review.get('measurement_kind') != 'pathogen_load':
                errors.append('selected quantity not established as relevant pathogen load')
            for key in ('biomarker', 'units', 'assay'):
                if not review.get(key):errors.append(key + ' interpretation missing')
            for key in ('measurement', 'units', 'assay', 'individual_time'):
                if not field_evidence_ok(proof.get(key, []), paper, state['tool_log'] + box.calls):
                    errors.append(key + ' evidence missing or not an exact quote with a valid reference')
            if not any(e.get('tool_call_id') == rid and (not column or column in e.get('quote', '')) for e in measurement):
                errors.append('measurement evidence must cite this exact source and selected column')
            return errors
        reader_errors, critic_errors = evidence_errors(r), evidence_errors(c)
        status = 'relevant' if not clinical and not reader_errors and not critic_errors else 'irrelevant' if clinical or any(
            x.get('relevance') == 'irrelevant' or x.get('measurement_kind') in {'clinical_score', 'calibration'}
            for x in (r, c)) else 'uncertain'
        review = {'status': status, 'representative_call_id': rid, 'reader': r, 'critic': c,
                  'last_replan': state['replans'], 'attempts': reviews.get(rid, {}).get('attempts', 0) + (1 if call in active else 0),
                  'reason': 'clinical score cannot establish pathogen load' if clinical else
                            'Reader and Critic evidence supports this selected source' if status == 'relevant' else
                            'source review budget exhausted' if call not in active else
                            'Reader: ' + '; '.join(reader_errors) + ' | Critic: ' + '; '.join(critic_errors)}
        proposed = normalize_bindings(r.get('extraction_context') or {})
        readiness = assess(proposed,result,paper['text'])
        challenged = normalize_bindings(c.get('extraction_context') or {})
        def meaning(context):
            keys=('cohort','origin','source_doi','raw_scale','raw_units','time_unit','time_anchor')
            return {**{k:str(context.get(k,'')).casefold().replace('–','-') for k in keys},
                    'bindings':{k:{key:str(value).casefold().replace('–','-') for key,value in v.items() if key in {'column','value'}}
                                for k,v in context.get('bindings',{}).items()}}
        if readiness['status']=='ready' and (assess(challenged,result,paper['text'])['status']!='ready' or meaning(proposed)!=meaning(challenged)):
            readiness={'status':'needs_review','issues':['Reader and Critic source interpretations differ']}
        review['extraction_context'] = proposed
        review['extraction_readiness'] = readiness
        for alias in groups[source_signature(call)]:reviews[alias['id']] = review
    relevant = [c for c in candidates if reviews.get(c['id'], {}).get('status') == 'relevant']
    facts = {}
    if relevant:
        evidence = [{'tool_call_id': c['id']} for c in relevant]
        facts = {'access': {'value': 'public', 'owner': 'locator', 'evidence': evidence},
                 'data_exists': {'value': 'yes', 'owner': 'locator', 'evidence': evidence}}
    return {'source_reviews': reviews, 'facts': facts, 'tool_log': box.calls,
            **_done('review_sources', f'{len(active)} source interpretations reviewed; {len(relevant)} relevant call references')}
