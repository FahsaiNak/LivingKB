"""Source-scoped interpretation shared by screening and action.

Exact quotations establish provenance, not semantic truth. These checks reject
known contradictions and keep missing cohort/measurement context explicit.
"""
import copy
import re


CONTEXT_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'cohort': {'type': 'string'}, 'cohort_quote': {'type': 'string'},
        'origin': {'enum': ['primary','reused','mixed','model_derived','unknown']},
        'source_doi': {'type': 'string'},
        'bindings': {'type': 'object', 'additionalProperties': {
            'type': 'object', 'additionalProperties': False,
            'properties': {'value': {'type':'string'}, 'column': {'type':'string'},
                           'quote': {'type':'string'},
                           'scope': {'enum':['selected_source','current_cohort','external_cohort','background','unknown']}},
            'required': ['quote','scope'],
            'oneOf': [{'required':['value']},{'required':['column']}] }},
        'time_unit': {'enum':['days','hours','minutes','seconds','weeks','unknown']},
        'time_anchor': {'type':'string'}, 'time_quote': {'type':'string'},
        'time_quote_source': {'enum':['paper','table_header']},
        'raw_scale': {'enum':['linear','log10','cycle_threshold','categorical','unknown']},
        'raw_units': {'type':'string'},
        'issues': {'type':'array','items':{'type':'string'}}},
    'required': ['cohort','cohort_quote','origin','source_doi','bindings',
                 'time_unit','time_anchor','time_quote','raw_scale','raw_units','issues']}


# The paper never says what a time column counts from (e.g. TestDateIndex): kept as stated, not guessed.
UNSTATED_ANCHOR = 'unstated'

# Fields interpreted from paper text (exact quote) and fields read from the selected table.
VALUE_FIELDS = ('Pathogen', 'IndivSpecies', 'AssayType', 'Biomarker', 'Units', 'SampleSource')
COLUMN_FIELDS = ('IndivID', 'TimeDays', 'BiomarkerQuantity')


def model_context_schema():
    """CONTEXT_SCHEMA tightened for model output: named KB fields, each bound one way only.

    The six VALUE_FIELDS are required as value + exact quote; the COLUMN_FIELDS are optional
    column bindings (a wide table carries IDs and values in per-individual columns instead).
    Ollama enforces named properties and required keys but not oneOf, so this is what keeps a
    model from inventing field names, omitting fields or putting a header in `value`. Every
    output valid here is also valid under CONTEXT_SCHEMA.
    """
    schema = copy.deepcopy(CONTEXT_SCHEMA)
    scope = schema['properties']['bindings']['additionalProperties']['properties']['scope']
    def binding(kind):
        return {'type': 'object', 'additionalProperties': False,
                'properties': {kind: {'type': 'string'}, 'quote': {'type': 'string'}, 'scope': scope},
                'required': [kind, 'quote', 'scope']}
    schema['properties']['bindings'] = {
        'type': 'object', 'additionalProperties': False,
        'properties': {**{f: binding('column') for f in COLUMN_FIELDS}, **{f: binding('value') for f in VALUE_FIELDS}},
        'required': list(VALUE_FIELDS)}
    return schema


def normalize_bindings(context):
    """Drop a binding's `value` when it only repeats its `column`.

    Structured-output backends (Ollama) cannot enforce the oneOf, so models often echo a column
    name into both keys. That is an unambiguous column binding; a value that differs from the
    column stays ambiguous and is still rejected by the schema.
    """
    if not isinstance(context, dict) or not isinstance(context.get('bindings'), dict):
        return context
    def same(a, b):
        return isinstance(a, str) and isinstance(b, str) and ' '.join(a.split()).casefold() == ' '.join(b.split()).casefold()
    bindings = {}
    for field, binding in context['bindings'].items():
        if isinstance(binding, dict) and 'value' in binding and 'column' in binding and same(binding['value'], binding['column']):
            binding = {k: v for k, v in binding.items() if k != 'value'}
        bindings[field] = binding
    return {**context, 'bindings': bindings}


def canonicalize_values(context, aliases=None):
    """Copy of `context` with value bindings in the KB's canonical vocabulary ('cycle threshold' -> 'Ct')."""
    from agents.common.vocabulary import canonical_value
    if not isinstance(context, dict) or not isinstance(context.get('bindings'), dict):
        return context
    bindings = {field: ({**b, 'value': canonical_value(field, b['value'], aliases)}
                        if isinstance(b, dict) and isinstance(b.get('value'), str) else b)
                for field, b in context['bindings'].items()}
    return {**context, 'bindings': bindings}


def _states(term, text):
    return bool(term.strip()) and re.search(r'(?<!\w)' + re.escape(term.strip()) + r'(?!\w)', text, re.I) is not None


def exact(quote, paper):
    return len(quote.strip()) >= 12 and ' '.join(quote.split()) in ' '.join(paper.split())


def contextual_only(quote):
    """Evidence explicitly about other cohorts, examples or hypothetical risks."""
    return bool(re.search(r'(?i)\b(?:one|another|a previous|a separate|other) stud(?:y|ies)\b|'
                          r'\bprevious stud(?:y|ies)\b|\be\.g\.|\bfor example\b|'
                          r'human.to.human transmission|\bfuture pandemic\b', quote))


def contradictions(columns, values, quotes, time_anchor, time_quote):
    issues = []
    for field, quote in quotes.items():
        if field in {'Pathogen','IndivSpecies','AssayType','Biomarker','Units','SampleSource'} and contextual_only(quote):
            issues.append(f'fields.{field}: background/example/other-cohort evidence cannot establish this selected source')
    measurement = columns.get('measurement','')
    specimen=re.search(r'(?i)(saliva|nasal|serum|plasma|milk)',measurement)
    if specimen:
        wanted=specimen[1].lower()
        value=values.get('SampleSource','').lower()
        if value and re.search(r'saliva|nasal|nose|serum|plasma|milk',value) and wanted not in value and not (wanted=='nasal' and 'nose' in value):
            issues.append('fields.SampleSource: specimen contradicts the selected raw measurement column')
        assay=values.get('AssayType','').lower();quote=quotes.get('AssayType','').lower()
        named=re.findall(r'(saliva|nasal|serum|plasma|milk)(?: swab)?\s+rt',assay)
        stated=re.findall(r'(saliva|nasal|serum|plasma|milk)(?: swab)?\s+rt',assay+' '+quote)
        if (named and wanted not in named) or (stated and wanted not in stated and wanted not in quote):
            issues.append('fields.AssayType: evidence describes another specimen/assay; resolve the selected stream')
    units = values.get('Units','').lower()
    if re.search(r'(?i)(?:^|_)(?:copy|copies|genome_copies)(?:$|_)', measurement) and re.search(r'\bct\b|cycle threshold',units):
        issues.append('fields.Units: selected copies column contains converted quantities, not Ct; resolve its raw units')
    if re.search(r'(?i)cow|cattle|bovine|ferret|mouse|mice|pig|swine', columns.get('individual_id','')) and values.get('IndivSpecies','').lower() in {'human','humans'}:
        issues.append('fields.IndivSpecies: the raw host identifier contradicts a Human cohort; resolve source host evidence')
    time_column = columns.get('time','').lower()
    anchor = time_anchor.lower()
    hints = [('peak','peak'),('symptom','symptom'),('inoculat','inoculat'),('infection','infect')]
    for header, event in hints:
        if anchor and header in time_column and event not in anchor:
            issues.append(f'time_anchor: raw column {columns.get("time")!r} names {header}; the proposed reference event is inconsistent')
    if re.search(r'(?i)predict|modelled|modeled|simulat',time_quote) and not re.search(r'(?i)predict|model|simulat',time_anchor):
        issues.append('time_anchor: evidence describes a model-derived event; establish the observed-data time basis')
    return issues


def assess(context, source, paper, aliases=None):
    """Readiness is computed independently of eligibility or model confidence.

    'ready' uses the same evidence rules action validates a plan against: each value is stated
    in its own quote (directly or by a KB alias) and the time reference event appears in the
    time evidence. Otherwise action would inherit a contract it must reject.
    """
    from jsonschema import Draft202012Validator
    from agents.common.vocabulary import canonical_value, supporting_term
    context = normalize_bindings(context)
    errors = [e.message for e in Draft202012Validator(CONTEXT_SCHEMA).iter_errors(context or {})]
    if errors:
        return {'status':'needs_mapping','issues':errors}
    issues = list(context['issues'])
    if context['origin'] in {'unknown','model_derived'}:
        issues.append('Establish empirical source origin and cohort lineage')
    if context['origin'] in {'reused','mixed'} and not context['source_doi']:
        issues.append('Resolve the underlying source publication/cohort before assigning a namespace')
    elif context['origin'] in {'reused','mixed'}:
        issues.append('Review cross-publication cohort lineage before automatic application')
    if not context['cohort'].strip() or not exact(context['cohort_quote'],paper) or contextual_only(context['cohort_quote']):
        issues.append('Cohort identity lacks current-source evidence')
    if context['origin']=='primary' and re.search(r'(?i)we (?:retrieved|pooled|combined|reanalysed|reanalyzed) [^.\n]{0,160}data[^.\n]{0,160}(?:studies|published)',paper):
        issues.append('Paper explicitly reuses/pools study data; resolve the selected underlying cohort rather than assigning primary origin')
    bindings=context['bindings'];required=set(VALUE_FIELDS)
    for field in sorted(required-bindings.keys()):issues.append(f'fields.{field}: source-specific interpretation missing')
    for field,binding in bindings.items():
        if binding['scope'] not in {'selected_source','current_cohort'}:
            issues.append(f'fields.{field}: resolve evidence scope for this selected cohort')
        if 'value' in binding and not exact(binding['quote'],paper):
            issues.append(f'fields.{field}: exact paper evidence missing')
        elif 'value' in binding and not supporting_term(field, canonical_value(field, binding['value'], aliases),
                                                        binding['quote'], aliases,
                                                        context.get('cohort', '') + ' ' + context.get('cohort_quote', '')):
            issues.append(f'fields.{field}: quote does not state the value')
    header_time = context.get('time_quote_source')=='table_header' and context['time_quote']==(source.get('columns') or {}).get('time')
    unstated = context['time_anchor'].strip().casefold() == UNSTATED_ANCHOR
    if context['time_unit']=='unknown' or not context['time_anchor'].strip() or not (header_time or exact(context['time_quote'],paper)):
        issues.append('Resolve source time unit and reference event')
    elif unstated and not header_time:
        issues.append('time_anchor: an unstated reference event must cite the raw time column header')
    elif not unstated and not _states(context['time_anchor'], context['time_quote'].replace('_', ' ') if header_time else context['time_quote']):
        issues.append('time_anchor: reference event is not stated in the time quote')
    if context['raw_scale']=='unknown':issues.append('Resolve raw quantity scale')
    if not context['raw_units'].strip() or context['raw_units'].lower()=='unknown':issues.append('Resolve raw quantity units')
    issues += contradictions(source.get('columns') or {},
        {k:v.get('value','') for k,v in bindings.items()},
        {k:v['quote'] for k,v in bindings.items()},context['time_anchor'],context['time_quote'])
    figure=source.get('extraction_method')=='digitize_figure'
    return {'status':'needs_digitization' if figure else 'needs_mapping' if issues else 'ready',
            'issues':list(dict.fromkeys(issues))}
