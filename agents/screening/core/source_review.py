"""Evidence-backed source interpretation, separate from structural preview checks."""
import copy
import json
import re

from .inspection import field_evidence_ok
from .data_access import header_index
from .rules import assess_eligibility
from .tools import ToolBox
from agents.common.interpretation import (COLUMN_FIELDS, VALUE_FIELDS, assess, canonicalize_values,
                                          model_context_schema, normalize_bindings, repair_quotes)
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
    if re.search(r'(?i)cop(?:y|ies)|/m[lL]|log10|Ct|Cq|PFU|TCID', measurement or caption or ''):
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


def _number(cell):
    try:
        value = float(str(cell).strip().replace(',', ''))
    except (TypeError, ValueError):
        return None
    return value if value == value and abs(value) != float('inf') else None


def measurement_summary(result):
    """Distribution of the selected measurement over the WHOLE table, or None.

    The preview shows only the first rows (often the earliest, lowest values), so reviewers compared
    e.g. linear copies 1 and 990 with a paper's log10 median of 8.4 and rejected the real source
    (Hakki 2022: median per-individual peak 2.2e8 = log10 8.34). Computed by code, never by a model."""
    import math
    import statistics
    from agents.common.tables import read_table_rows
    from .data_access import WIDE, _looks_like_individual
    location, columns = result.get('location') or {}, result.get('columns') or {}
    if not location.get('local_path'):
        return None
    try:
        rows = read_table_rows(location['local_path'], location.get('sheet'))
    except Exception:  # noqa: BLE001 -- a summary is optional context
        return None
    rows = rows[int(location.get('row_offset') or 0):]
    if not rows or len(rows) < 3:
        return None
    i = header_index(rows)
    header = [str(c or '').strip() for c in rows[i]]
    time = str(columns.get('time') or '')
    series = {}
    if str(columns.get('individual_id', '')).startswith(WIDE):
        cols = [(j, h) for j, h in enumerate(header) if h and h != time and _looks_like_individual(h)]
        for row in rows[i + 1:]:
            for j, name in cols:
                if j < len(row) and (v := _number(row[j])) is not None:
                    series.setdefault(name, []).append(v)
    else:
        ident, value = str(columns.get('individual_id') or ''), str(columns.get('measurement') or '')
        if ident not in header or value not in header:
            return None
        a, b = header.index(ident), header.index(value)
        for row in rows[i + 1:]:
            if max(a, b) < len(row) and str(row[a] or '').strip() and (v := _number(row[b])) is not None:
                series.setdefault(str(row[a]).strip(), []).append(v)
    values = [v for vs in series.values() for v in vs]
    if len(values) < 2:
        return None
    peaks = [max(vs) for vs in series.values()]
    peak = statistics.median(peaks)
    summary = {'rows_with_values': len(values), 'individuals': len(series),
               'median_values_per_individual': statistics.median(len(vs) for vs in series.values()),
               'min': min(values), 'median': statistics.median(values), 'max': max(values),
               'median_individual_peak': peak}
    if peak > 0:
        summary['log10_of_median_individual_peak'] = round(math.log10(peak), 2)
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in summary.items()}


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
    by_id = {c['id']: c for c in candidates}
    for call in candidates:
        # A sibling file found by inspection.sweep_siblings has its template's columns: one shared review.
        template = by_id.get(call.get('sibling_of'))
        groups.setdefault(source_signature(template or call), []).append(call)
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
        'extraction_context': model_context_schema(),
        'evidence': {'type': 'object', 'properties': {
            key: {'type': 'array', 'maxItems': 2, 'items': {'type': 'string'}}
            for key in ('measurement', 'units', 'assay', 'individual_time')},
            'required': ['measurement', 'units', 'assay', 'individual_time']}},
        'required': ['source_id', 'relevance', 'measurement_kind', 'biomarker', 'units', 'assay', 'reason', 'evidence',
                     'extraction_context'],
        'additionalProperties': False}
    schema = {'type': 'object', 'properties': {'sources': {'type': 'array', 'maxItems': len(active), 'items': item}}, 'required': ['sources']}
    # The Critic only states agreement and at most a few corrections instead of rewriting the whole
    # interpretation: long nested structured answers made gpt-oss return malformed JSON (Ke2022).
    critic_item = copy.deepcopy(item)
    critic_item['properties'].pop('extraction_context')
    critic_item['properties']['context_review'] = CONTEXT_REVIEW_SCHEMA
    critic_item['required'] = [k for k in item['required'] if k != 'extraction_context'] + ['context_review']
    critic_schema = {'type': 'object', 'properties': {'sources': {'type': 'array', 'maxItems': len(active), 'items': critic_item}},
                     'required': ['sources']}
    reader = {}
    critic = {}
    box = ToolBox(paper, 'reader', f"source-context-{state['replans']}-{len(state['tool_log'])}")
    if active:
        context_call = box.call('read_required_context', {'fields': ['Units', 'AssayType', 'TimeDays', 'IndivID'], 'offset': state['replans']*4})
        choices = {c['id']: source_evidence(c, context_call) for c in active}
        context = {'paper': {k: paper['meta'][k] for k in ('doi', 'title')},
                   'field_evidence': state.get('necessary_evidence', {}),
                   'previous_review_issues': {k: v['reason'] for k, v in reviews.items() if v['status'] == 'uncertain' and k == v['representative_call_id']},
                   'paper_sections': paper_excerpts(paper, _column_names(active), ctx.cfg.source_context_chars)}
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
                'preview': head, 'preview_note': 'first rows only; usually the earliest time points',
                'measurement_summary': measurement_summary(result),
                'verification_scope': result.get('verification_scope')})
        system = ('Assess the scientific relevance of each exact source/worksheet/measurement, not merely the paper. '
            'A structurally valid ID/time/value table does not establish pathogen kinetics. '
            'Require repeated individual-host pathogen measurements, appropriate units, assay and time linkage. '
            'Exception: pooled vector surveillance qualifies when each pool has a quantitative pathogen value '
            'linked to its trap/site and date over time. '
            'Milk colour/consistency, weight, clinical scores, calibration, pooled host samples and model simulations '
            'cannot substitute for pathogen-load observations. Antibody values (IgG/IgM/IgA, neutralizing titres) are out of scope; '
            'pathogen measured in serum, plasma or blood (viremia, viral RNA) is in scope; '
            'other biomarkers are not automatically in scope. '
            'RT-qPCR cycle threshold (Ct/Cq) values ARE pathogen-load observations (an inverse log scale); '
            'they are in scope with units Ct/Cq and need no conversion to copies. '
            'The preview shows only the first rows, usually the earliest time points; judge magnitudes with '
            'measurement_summary, computed over the whole table. Table values may be linear while the paper '
            'reports log10 summaries (or the reverse): compare log10_of_median_individual_peak with log10 '
            'medians. A scale or magnitude mismatch alone never makes a source irrelevant; use uncertain. '
            'Use irrelevant only when the quantity is a different kind (antibody, other biomarker, clinical '
            'score, calibration, model output). '
            'For relevant sources select supplied evidence IDs for measurement identity, units, assay and individual/time linkage. '
            'Return the evidence IDs, not quotes or tool references; the harness attaches their exact text and origins. '
            'Use evidence choices belonging to this source and dimension only. '
            'Select the measurement choice for this exact column or caption. '
            'Paper evidence may establish assay/units, but must actually describe this selected measurement. '
            'When unresolved use uncertain, with empty evidence arrays if necessary. No external facts or guessed units.')
        system += (' Also provide extraction_context when source semantics can be established: identify the actual cohort, '
            'primary/reused/model-derived origin, raw quantity scale, time basis and canonical field bindings. '
            'Each binding needs an exact quote and explicit selected_source/current_cohort scope, or unknown. '
            f'Name bindings by KB field: {", ".join(COLUMN_FIELDS)} are column bindings (the exact table header; '
            'omit them for a wide table); ' + ', '.join(VALUE_FIELDS) + ' are value bindings with an exact quote '
            'copied from paper_sections; the quote must itself contain the value (or a standard synonym, '
            'e.g. "cycle threshold" for Ct, "humans"/"people" for Human); scope unknown when the paper does not state them. '
            'time_quote must contain the time_anchor words. '
            'Distinguish current observations from literature comparisons, generic examples and fitted curves. '
            'Read copy columns as converted genome copies, not upstream Ct; do not apply first-positive timing '
            'to days_since_peak. A source may remain eligible while extraction context needs mapping or digitization. '
            'Use unknown fields and issues rather than guessing. An external cohort needs its source publication.')
        from agents.common import pathogens
        # Background only for the paper's own pathogens (title and Pathogen evidence quotes, else the
        # paper's opening text), not the whole reference: 44 entries would add ~2k tokens per call.
        pathogen_text = ' '.join([str(paper['meta'].get('title') or '')] +
                                 [str(e.get('quote') or '') for e in state.get('necessary_evidence', {}).get('Pathogen') or []
                                  if isinstance(e, dict)])
        names = pathogens.mentioned(pathogen_text) or pathogens.mentioned(str(paper.get('text') or '')[:4000])
        background = pathogens.context(names) if names else ''
        if background:   # reservoir/vector/host background helps judge relevance (e.g. mosquito pools for WNV)
            system += '\n\n' + background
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
                'Agreement with the Reader is not evidence. Inspect the selected quantity, not a nearby viral-load field. '
                'Do not rewrite the Reader extraction_context: in context_review set agrees, and list at most four '
                'corrections (field, corrected value, exact supporting quote) for what is wrong; no corrections when it is right.',
                payload + '\nReader assessments:\n' + json.dumps({k: v for k, v in reader.items() if k in batch_ids}), critic_schema, tier=state['tier'])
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
        # 'irrelevant' is cached and never reviewed again, so it needs a named wrong kind of quantity;
        # an 'irrelevant' vote with measurement_kind unknown (e.g. a misread scale) stays uncertain.
        status = 'relevant' if not clinical and not reader_errors and not critic_errors else 'irrelevant' if clinical or any(
            x.get('measurement_kind') in {'clinical_score', 'calibration'}
            or (x.get('relevance') == 'irrelevant' and x.get('measurement_kind') != 'unknown')
            for x in (r, c)) else 'uncertain'
        review = {'status': status, 'representative_call_id': rid, 'reader': r, 'critic': c,
                  'last_replan': state['replans'], 'attempts': reviews.get(rid, {}).get('attempts', 0) + (1 if call in active else 0),
                  'reason': 'clinical score cannot establish pathogen load' if clinical else
                            'Reader and Critic evidence supports this selected source' if status == 'relevant' else
                            'source review budget exhausted' if call not in active else
                            'Reader: ' + '; '.join(reader_errors) + ' | Critic: ' + '; '.join(critic_errors)}
        proposed = canonicalize_values(normalize_bindings(r.get('extraction_context') or {}))
        # Paraphrased quotes, quotes that do not state their value and a guessed time anchor are
        # repaired from the paper's own sentences before the check (values themselves are unchanged).
        proposed, repaired = repair_quotes(proposed, paper['text'], result.get('columns'))
        readiness = assess(proposed,result,paper['text'])
        challenged = canonicalize_values(normalize_bindings(apply_context_review(proposed, c.get('context_review'))
                                                            if 'context_review' in c else (c.get('extraction_context') or {})))
        def meaning(context):
            keys=('cohort','origin','source_doi','raw_scale','raw_units','time_unit','time_anchor')
            return {**{k:str(context.get(k,'')).casefold().replace('–','-') for k in keys},
                    'bindings':{k:{key:str(value).casefold().replace('–','-') for key,value in v.items() if key in {'column','value'}}
                                for k,v in context.get('bindings',{}).items()}}
        disagrees = (c.get('context_review') or {}).get('agrees') is False and not (c.get('context_review') or {}).get('corrections')
        if readiness['status']=='ready' and (disagrees or assess(challenged,result,paper['text'])['status']!='ready'
                                             or meaning(proposed)!=meaning(challenged)):
            readiness={'status':'needs_review','issues':['Reader and Critic source interpretations differ']}
        review['extraction_context'] = proposed
        if repaired:
            review['repaired_evidence'] = repaired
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


_FIELD_TERMS = re.compile(
    r'(?i)\brt-?q?pcr\b|\bq?pcr\b|\bct\b|\bcq\b|cycle threshold|cop(?:y|ies)|genome equivalent|log10|tcid|pfu|ffu|'
    r'viral load|titr?er?|antigen|swab|saliva|nasal|nasopharyn|oropharyn|sputum|serum|plasma|whole blood|stool|'
    r'specimen|participants?|patients?|volunteers?|cohort|enrol|assay|\bunits?\b|symptom onset|'
    r'days? (?:since|after|post)|hours? (?:since|after|post)')
_METHOD_SECTION = re.compile(r'(?i)method|measurement|assay|data|result')
# Back matter mentions assays in citation titles but never describes this study's data.
_BACK_MATTER = re.compile(r'(?i)^\W*(?:references?|bibliography|acknowledge?ments?|author|competing|conflicts?|funding|'
                         r'peer review|ethics|additional information|footnotes?|abbreviations)')
SEPARATOR = '\n\n[…]\n\n'
MAX_PARAGRAPH = 4000
SECTION_OPENING = 1500


def _column_names(calls):
    """Headers of the selected sources: mapped columns plus the preview header row."""
    names = set()
    for call in calls:
        result = call.get('result') or {}
        names.update(str(v) for v in (result.get('columns') or {}).values())
        head = result.get('preview')
        if isinstance(head, list) and head and isinstance(head[0], list):
            names.update(str(c) for c in head[0] if c not in (None, ''))
    return sorted(n for n in names if len(n) >= 2 and not n.startswith('(each column'))


def paper_excerpts(paper, column_names, budget):
    """Verbatim paper text for source interpretation, at most `budget` characters.

    Paragraphs that name a selected column or describe assay, units, specimen, cohort or
    timing come first (best match first), then the openings of method/data/result sections
    fill the remaining budget. Excerpts are returned per section in document order, so any
    quote a model copies from them is an exact quote of the paper.
    """
    sections = {k: v for k, v in paper['sections'].items() if not _BACK_MATTER.search(k)}
    paragraphs = [(section, i, text) for section, body in sections.items()
                  for i, text in enumerate(t.strip() for t in re.split(r'\n\s*\n', body)) if text]
    def score(text):
        return 3 * sum(name in text for name in column_names) + len(_FIELD_TERMS.findall(text))
    chosen, used = {}, 0
    def take(key, text):
        nonlocal used
        if key in chosen or not text or used + len(text) + len(SEPARATOR) > budget:
            return
        chosen[key] = text; used += len(text) + len(SEPARATOR)
    for section, i, text in sorted((p for p in paragraphs if score(p[2]) > 0), key=lambda p: -score(p[2])):
        take((section, i), text[:MAX_PARAGRAPH])
    for section, body in sections.items():
        if _METHOD_SECTION.search(section) and (section, 0) not in chosen:
            take((section, -1), body[:SECTION_OPENING])
    order = {section: n for n, section in enumerate(paper['sections'])}
    excerpts = {}
    for (section, i), text in sorted(chosen.items(), key=lambda item: (order[item[0][0]], item[0][1])):
        opening = chosen.get((section, -1), '')
        if i >= 0 and text in opening:
            continue
        excerpts.setdefault(section, []).append(text)
    return {section: SEPARATOR.join(parts) for section, parts in excerpts.items()}


REVIEW_SETTINGS = ('time_unit', 'time_anchor', 'raw_units', 'raw_scale', 'cohort', 'origin')
CONTEXT_REVIEW_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'agrees': {'type': 'boolean'},
        'corrections': {'type': 'array', 'maxItems': 4, 'items': {
            'type': 'object', 'additionalProperties': False,
            'properties': {'field': {'enum': list(VALUE_FIELDS) + list(COLUMN_FIELDS) + list(REVIEW_SETTINGS)},
                           'value': {'type': 'string', 'maxLength': 120},
                           'quote': {'type': 'string', 'maxLength': 300}},
            'required': ['field', 'value', 'quote']}}},
    'required': ['agrees', 'corrections']}


def apply_context_review(proposed, review):
    """The Reader's interpretation with the Critic's corrections applied (the Critic's view of it)."""
    context = copy.deepcopy(proposed or {})
    bindings = context.setdefault('bindings', {})
    for fix in (review or {}).get('corrections') or []:
        field, value, quote = fix.get('field'), fix.get('value', ''), fix.get('quote', '')
        if field in COLUMN_FIELDS:
            bindings[field] = {'column': value, 'quote': quote or value, 'scope': 'selected_source'}
        elif field in VALUE_FIELDS:
            bindings[field] = {'value': value, 'quote': quote, 'scope': 'current_cohort'}
        elif field in REVIEW_SETTINGS:
            context[field] = value
            if field == 'time_anchor' and quote:
                context['time_quote'] = quote
    return context
