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


# How a plot was drawn ('points were shifted so the peak sits at day 0') is not the data's time anchor.
FIGURE_ALIGNMENT = re.compile(r'(?i)\b(?:shifted|aligned|re-?centred|re-?centered|plotted|for (?:display|visuali[sz]ation))\b')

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
    """The quote occurs in the paper word for word; whitespace and letter case are ignored (an excerpt
    that starts mid-sentence is often capitalized: 'Seven participants' for '... of seven participants')."""
    return len(quote.strip()) >= 12 and ' '.join(quote.split()).casefold() in ' '.join(paper.split()).casefold()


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


def _bound_values(bindings, aliases=None):
    """{field: canonical value} of a context's value bindings, for conditional aliases."""
    from agents.common.vocabulary import canonical_value
    return {f: canonical_value(f, b['value'], aliases) for f, b in (bindings or {}).items()
            if isinstance(b, dict) and isinstance(b.get('value'), str)}


# Units on a pathogen-load scale: by KB convention their Biomarker is 'pathogen load' (OPKC ingests Ct and
# genome copies as Biomarker 'pathogen load'). Infectious titres (PFU, TCID50) are not covered.
LOAD_UNITS = {'Ct', 'Cq', 'copies/mL', 'log10(copies/mL)'}


def evidence_by_structure(field, binding, bindings, columns, aliases=None):
    """Evidence that is not a paper sentence, accepted for two cases only:
    - Units named by the raw measurement column's own header ('ct_pcr' states Ct), quoted as that header;
    - Biomarker 'pathogen load' when the Units binding is a pathogen-load scale (KB convention)."""
    from agents.common.vocabulary import canonical_value, supporting_term
    value = canonical_value(field, binding.get('value') or '', aliases)
    if field == 'Units':
        header = columns.get('measurement')
        return bool(header) and binding.get('quote') == header and bool(supporting_term('Units', value, header_text(header), aliases))
    if field == 'Biomarker' and value == 'pathogen load':
        units = bindings.get('Units') or {}
        return canonical_value('Units', units.get('value') or '', aliases) in LOAD_UNITS
    return False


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
        if 'value' in binding and evidence_by_structure(field, binding, bindings, source.get('columns') or {}, aliases):
            continue
        if 'value' in binding and not exact(binding['quote'],paper):
            issues.append(f'fields.{field}: exact paper evidence missing')
        elif 'value' in binding and not supporting_term(field, canonical_value(field, binding['value'], aliases),
                                                        binding['quote'], aliases,
                                                        context.get('cohort', '') + ' ' + context.get('cohort_quote', ''),
                                                        _bound_values(bindings, aliases)):
            issues.append(f'fields.{field}: quote does not state the value')
    header_time = context.get('time_quote_source')=='table_header' and context['time_quote']==(source.get('columns') or {}).get('time')
    unstated = context['time_anchor'].strip().casefold() == UNSTATED_ANCHOR
    if not unstated and FIGURE_ALIGNMENT.search(context.get('time_quote') or ''):
        issues.append('time_anchor: the time quote describes how a figure was aligned or drawn, not the data column')
    if context['time_unit']=='unknown' or not context['time_anchor'].strip() or not (header_time or exact(context['time_quote'],paper)):
        issues.append('Resolve source time unit and reference event')
    elif unstated and not header_time:
        issues.append('time_anchor: an unstated reference event must cite the raw time column header')
    elif not unstated and not _states(context['time_anchor'], header_text(context['time_quote']) if header_time else context['time_quote']):
        issues.append('time_anchor: reference event is not stated in the time quote')
    if context['raw_scale']=='unknown':issues.append('Resolve raw quantity scale')
    if not context['raw_units'].strip() or context['raw_units'].lower()=='unknown':issues.append('Resolve raw quantity units')
    issues += contradictions(source.get('columns') or {},
        {k:v.get('value','') for k,v in bindings.items()},
        {k:v['quote'] for k,v in bindings.items()},context['time_anchor'],context['time_quote'])
    figure=source.get('extraction_method')=='digitize_figure'
    return {'status':'needs_digitization' if figure else 'needs_mapping' if issues else 'ready',
            'issues':list(dict.fromkeys(issues))}


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
# A sentence that mentions a value only to deny or contrast it is not evidence for it.
_NEGATED = re.compile(r'(?i)\b(?:not|no|non|without|never|neither|nor|except|excluding)\b')


# Back matter never states this study's own measurements; citations there contain assay and load terms.
_BACK_MATTER = re.compile(r'(?im)^\s*#{1,6}\s*(?:references?|bibliography|literature cited|acknowledge?ments?|'
                          r'author contributions?|competing interests?|funding|supplementary references?)\b')


def paper_sentences(text):
    """Sentences of the paper text before its back matter (references, acknowledgements...), markdown markers
    removed (verbatim otherwise)."""
    match = _BACK_MATTER.search(text or '')
    text = (text or '')[:match.start()] if match else (text or '')
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:#{1,6}\s+|[-*>]\s+|\d+\.\s+)", "", line).replace('**', '').strip()
        if line:
            yield from (x.strip() for x in _SENTENCE_END.split(line) if x.strip())


_VERB = re.compile(r'(?i)\b(?:was|were|is|are|been|measured|performed|used|collected|tested|quantified|obtained|'
                   r'assessed|determined|analy[sz]ed|detected|recorded|reported|sampled|confirmed)\b')


def _is_sentence(text):
    """A full sentence (long enough and with a verb), not a heading, label or caption fragment."""
    return len(text) >= 40 and bool(_VERB.search(text))


def _words(text):
    return set(re.findall(r'[a-z0-9]{3,}', (text or '').casefold()))


def biomarker_from_column(context, columns):
    """A Biomarker value that only repeats the raw measurement column name (e.g. 'Saliva_Ct') is not a
    biomarker; for a verified pathogen-load source the KB term is 'pathogen load'."""
    binding = ((context or {}).get('bindings') or {}).get('Biomarker')
    measurement = (columns or {}).get('measurement')
    if isinstance(binding, dict) and measurement and str(binding.get('value', '')).strip().casefold() == str(measurement).strip().casefold():
        return {**context, 'bindings': {**context['bindings'], 'Biomarker': {**binding, 'value': 'pathogen load'}}}
    return biomarker_from_quote(context)


def biomarker_from_quote(context, aliases=None):
    """A Biomarker value outside the KB vocabulary (a model wrote the pathogen, 'SARS-CoV-2', or the
    unit, 'cycle threshold (Ct)') becomes the vocabulary value its own quote states, when the quote
    states exactly one ('...a lower peak viral load' -> 'pathogen load'). Only the binding's own
    quote is used; otherwise the value is left for the readiness check to reject."""
    from agents.common.vocabulary import canonical_value, semantic_aliases, supporting_term
    binding = ((context or {}).get('bindings') or {}).get('Biomarker')
    if not (isinstance(binding, dict) and isinstance(binding.get('value'), str) and binding.get('quote')):
        return context
    vocabulary = (semantic_aliases() if aliases is None else aliases).get('Biomarker', {})
    if canonical_value('Biomarker', binding['value'], aliases) in vocabulary:
        return context
    stated = [v for v in vocabulary if supporting_term('Biomarker', v, binding['quote'], aliases)]
    if len(stated) != 1:
        return context
    return {**context, 'bindings': {**context['bindings'], 'Biomarker': {**binding, 'value': stated[0]}}}


def states_several(field, sentence, aliases=None):
    """True when a sentence names two or more different vocabulary values of one field ('Milk, nasal swab,
    blood, urine, and fecal samples ...'): it is not evidence for any single one of them."""
    from agents.common.vocabulary import semantic_aliases, supporting_term
    values = (semantic_aliases() if aliases is None else aliases).get(field, {})
    return sum(bool(supporting_term(field, v, sentence, aliases)) for v in values) >= 2


def biomarker_from_units(context, aliases=None):
    """A Biomarker outside the vocabulary ('viral RNA') with Units on a pathogen-load scale becomes
    'pathogen load' (KB convention). Returns (context, changed)."""
    from agents.common.vocabulary import canonical_value, semantic_aliases
    bindings = (context or {}).get('bindings') or {}
    biomarker, units = bindings.get('Biomarker'), bindings.get('Units') or {}
    vocab = (semantic_aliases() if aliases is None else aliases).get('Biomarker', {})
    if (isinstance(biomarker, dict) and isinstance(biomarker.get('value'), str)
            and canonical_value('Biomarker', biomarker['value'], aliases) not in vocab
            and canonical_value('Units', units.get('value') or '', aliases) in LOAD_UNITS):
        return {**context, 'bindings': {**bindings, 'Biomarker': {**biomarker, 'value': 'pathogen load'}}}, True
    return context, False


def correct_contradicted_values(context, paper, aliases=None):
    """A vocabulary value that the paper never states, cited with a quote that states exactly one other
    value of the same field, takes that value (s2213-2600(22)00226-0: 'RT-qPCR' quoted from '... quantified
    daily by RT-PCR', and the paper never says RT-qPCR). Returns (context, corrected field names)."""
    from agents.common.vocabulary import canonical_value, semantic_aliases, supporting_term
    if not isinstance(context, dict) or not isinstance(context.get('bindings'), dict):
        return context, []
    vocab = semantic_aliases() if aliases is None else aliases
    bound = _bound_values(context['bindings'], aliases)
    bindings, corrected, sentences = dict(context['bindings']), [], None
    for field, binding in context['bindings'].items():
        if not (isinstance(binding, dict) and isinstance(binding.get('value'), str) and binding.get('quote')):
            continue
        values = vocab.get(field) or {}
        value = canonical_value(field, binding['value'], aliases)
        if value not in values or supporting_term(field, value, binding['quote'], aliases, bound=bound) \
                or supporting_term(field, value, paper or '', aliases, bound=bound):
            continue
        stated = [v for v in values if v != value and supporting_term(field, v, binding['quote'], aliases, bound=bound)]
        if not stated:
            # The quote names no value of this field: use the one value the paper's own sentences about
            # the measurement state, if exactly one (Russell2024: 'RT-PCR ... returns a cycle threshold
            # (Ct) value'; a sentence on 'antigen exposures to vaccination' is not about the assay).
            if sentences is None:
                measured = [(f, v) for f in ('Units', 'Biomarker') for v in vocab.get(f) or {}]
                sentences = [x for x in paper_sentences(paper or '') if not _NEGATED.search(x) and not contextual_only(x)
                             and any(supporting_term(f, v, x, aliases) for f, v in measured)]
            stated = [v for v in values if v != value and any(supporting_term(field, v, x, aliases, bound=bound) for x in sentences)]
        if len(stated) == 1:
            bindings[field] = {**binding, 'value': stated[0]}
            corrected.append(field)
    return ({**context, 'bindings': bindings} if corrected else context), corrected


def snap_binding_quotes(context, paper, aliases=None):
    """Give each value binding a quote that is the paper's own sentence and states the value.

    Models paraphrase quotes or cite a real sentence that does not contain the value (Ke2022: an
    AssayType quote without 'RT-qPCR'). Only the quote is replaced, never the value: by the paper
    sentence that states the value (or a KB alias), is not negated or background, and shares the
    most words with the original quote. Returns (context, snapped field names)."""
    from agents.common.vocabulary import canonical_value, supporting_term
    if not isinstance(context, dict) or not isinstance(context.get('bindings'), dict):
        return context, []
    sentences = None
    bindings, snapped = {}, []
    for field, binding in context['bindings'].items():
        if not (isinstance(binding, dict) and isinstance(binding.get('value'), str) and binding['value'].strip()):
            bindings[field] = binding
            continue
        value = canonical_value(field, binding['value'], aliases)
        quote = binding.get('quote') or ''
        bound = _bound_values(context['bindings'], aliases)
        if exact(quote, paper) and supporting_term(field, value, quote, aliases,
                                                   context.get('cohort', '') + ' ' + context.get('cohort_quote', ''), bound):
            bindings[field] = binding
            continue
        if sentences is None:
            sentences = [x for x in paper_sentences(paper) if len(x) >= 12 and not _NEGATED.search(x)
                         and not contextual_only(x) and exact(x, paper)]
        target = _words(quote)
        candidates = [x for x in sentences if supporting_term(field, value, x, aliases,
                                                              context.get('cohort', '') + ' ' + context.get('cohort_quote', ''), bound)
                      and not states_several(field, x, aliases)]
        if not candidates:
            bindings[field] = binding
            continue
        # A real sentence beats a heading or label ('Viral genome load calibration – saliva samples').
        best = max(candidates, key=lambda x: (_is_sentence(x), len(_words(x) & target), min(len(x), 300)))
        bindings[field] = {**binding, 'quote': best}
        snapped.append(field)
    return {**context, 'bindings': bindings}, snapped


_TIME_PHRASE = re.compile(r'(?i)(?<![a-z])(days?|hours?|weeks?)\s+(since|after|from|relative to)\s+([^\n.;:()]{4,100})')
_STOP = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'time', 'days', 'day', 'relative', 'since', 'after',
         'observed', 'each', 'individual'}


def snap_time_quote(context, paper, time_column=None):
    """When the time anchor is the model's wording and not in its time quote, use the paper's own time
    phrase ('Days since lowest nasal CN value') that shares at least two content words with that anchor;
    with none, fall back to the 'unstated' anchor on the raw time column header. Returns (context, snapped)."""
    anchor = (context or {}).get('time_anchor') or ''
    quote = (context or {}).get('time_quote') or ''
    if (context or {}).get('time_quote_source') == 'table_header':
        quote = header_text(quote)
    if not anchor.strip() or anchor.strip().casefold() == UNSTATED_ANCHOR or (_states(anchor, quote)
                                                                             and not FIGURE_ALIGNMENT.search(quote)):
        return context, False
    wanted = _words(anchor) - _STOP
    best, best_overlap = None, 1
    for match in _TIME_PHRASE.finditer(paper or ''):
        if FIGURE_ALIGNMENT.search(paper[max(0, match.start() - 200):match.end()]):
            continue
        # The event ends at the first list separator: 'days since symptom onset, study site, age, sex'
        # names symptom onset; the rest are covariates, not part of the time basis.
        event = re.split(r'\d|(?<=[a-z])(?=[A-Z])|,|\band\b|\bor\b|\bwith\b|\bin\b|\bat\b', match.group(3))[0].strip(' ,')
        overlap = len((_words(event) - _STOP) & wanted)
        if overlap > best_overlap and len(event) >= 4:
            best, best_overlap = (match, event), overlap
    if not best and header_time_basis(time_column):
        # The time column declares its own basis ('t_since_first_pos'): use it, quoted from the header.
        unit, event = header_time_basis(time_column)
        return {**context, 'time_unit': unit, 'time_anchor': event, 'time_quote': time_column,
                'time_quote_source': 'table_header'}, True
    if not best:
        if time_column:
            # The paper never says what the column counts from: record that instead of the model's guess.
            return {**context, 'time_anchor': UNSTATED_ANCHOR, 'time_quote': time_column,
                    'time_quote_source': 'table_header'}, True
        return context, False
    match, event = best
    unit = match.group(1).lower().rstrip('s') + 's'
    phrase = match.group(0)[:match.start(3) - match.start(0)] + event
    return {**context, 'time_unit': unit, 'time_anchor': event, 'time_quote': phrase.strip(),
            'time_quote_source': 'paper'}, True


def repair_quotes(context, paper, columns=None, aliases=None):
    """Deterministic evidence repair shared by screening and the action Mapper: a Biomarker that only
    names the measurement column becomes 'pathogen load', value quotes become the paper sentence that
    states the value, and an unstated time anchor is recorded as such. Values otherwise stay as given.
    Returns (context, list of repaired items)."""
    columns = columns or {}
    before = ((context or {}).get('bindings') or {}).get('Biomarker')
    context = biomarker_from_column(context, columns)
    repaired = ['Biomarker value'] if ((context or {}).get('bindings') or {}).get('Biomarker') != before else []
    context, conventional = biomarker_from_units(context, aliases)
    repaired += ['Biomarker value'] if conventional and 'Biomarker value' not in repaired else []
    context, corrected = correct_contradicted_values(context, paper, aliases)
    repaired += [f'{f} value' for f in corrected]
    context, snapped = snap_binding_quotes(context, paper, aliases)
    repaired += [f'{f} quote' for f in snapped]
    context, timed = snap_time_quote(context, paper, columns.get('time'))
    if timed:
        repaired.append('time basis')
    return context, repaired


# ---- time column choice: a numeric 'since' offset column beats a calendar-date column --------------

SINCE_HEADER = re.compile(r'(?i)^(?:(days?|hours?|weeks?)|t|time)[_ .](?:since|post|after|from|relative_to)[_ .](.+)$')
# Abbreviations are not expanded: the anchor keeps the header's own words ('first pos').
HEADER_ABBREVIATIONS = {}
_DATE_VALUE = re.compile(r'^\d{4}-\d{2}-\d{2}(?:[ T].*)?$|^\d{1,2}/\d{1,2}/\d{2,4}$')
# Offsets from a dose or vaccination describe exposure history, not when a sample was taken.
_NOT_SAMPLING = re.compile(r'(?i)dose|vacc|booster|exposure')


def header_time_basis(header):
    """(unit, anchor) declared by a 'since' header: 't_since_first_pos' -> ('days', 'first pos')."""
    match = SINCE_HEADER.match(str(header or '').strip())
    if not match:
        return None
    unit = (match.group(1) or 'days').lower().rstrip('s') + 's'
    words = [w for w in re.split(r'[_ .]+', match.group(2)) if w]
    return unit, ' '.join(HEADER_ABBREVIATIONS.get(w.lower(), w.lower()) for w in words)


def header_text(header):
    """A raw header as words, with its abbreviations expanded, for matching a stated anchor."""
    words = [w for w in re.split(r'[_ .]+', str(header or '')) if w]
    expanded = ' '.join(HEADER_ABBREVIATIONS.get(w.lower(), w) for w in words)
    return ' '.join(words) + ' | ' + expanded


# A bare numeric time column named by its unit (study week/day/dpi ...). The baseline OPKC used the
# 'week' column, not the calendar 'trap_date', as the West Nile time axis, so a bare epidemiological
# time column is a better axis than a calendar-date column.
_BARE_TIME_UNIT = {'days': r'days?|dpi|dpe|dpc|study_?day', 'weeks': r'weeks?|wks?|epi_?week|study_?week',
                   'hours': r'hours?|hrs?|hpi', 'minutes': r'minutes?|mins?'}


def bare_time_basis(header):
    """(unit, anchor) for a bare numeric time column named only by its unit: 'week' -> ('weeks',
    'study start'), 'dpi' -> ('days', 'inoculation'). The anchor is the generic study epoch the
    column counts from; it is reported for confirmation, never claimed as a stated biological event
    beyond what the unit implies."""
    word = re.sub(r'[^a-z]', '', str(header or '').lower())
    for unit, pattern in _BARE_TIME_UNIT.items():
        if re.fullmatch(pattern, word):
            anchor = {'dpi': 'inoculation', 'dpe': 'exposure', 'dpc': 'challenge'}.get(word, 'study start')
            return unit, anchor
    return None


def offset_time_column(columns, header, rows, id_column=None):
    """A better time column when the selected one holds calendar dates and the table also has a numeric
    time column: either a 'since/post/after' offset that varies within individuals (sampling time, not
    a per-person constant such as time since the last dose), or a bare unit-named epidemiological time
    column (study week/day) that is numeric for most rows. Returns (column, unit, anchor) or None."""
    time = (columns or {}).get('time')
    if time not in header:
        return None
    t = header.index(time)
    values = [str(r[t]).strip() for r in rows if len(r) == len(header) and r[t] not in (None, '')]
    if not values or sum(bool(_DATE_VALUE.match(v)) for v in values) < 0.8 * len(values):
        return None
    ident = header.index(id_column) if id_column in header else None
    bare_fallback = None
    for column in header:
        offset_basis = header_time_basis(column)
        basis = offset_basis or bare_time_basis(column)
        if not basis or _NOT_SAMPLING.search(column):
            continue
        c = header.index(column)
        numeric, per_person = 0, {}
        for row in rows:
            if len(row) != len(header) or row[c] in (None, ''):
                continue
            try:
                value = float(row[c])
            except (TypeError, ValueError):
                continue
            numeric += 1
            per_person.setdefault(row[ident] if ident is not None else None, set()).add(value)
        if numeric < 0.8 * len(values):
            continue
        varies = any(len(v) > 1 for v in per_person.values())
        if offset_basis and varies:
            return column, *basis   # an explicit 'since' offset is the strongest signal
        if bare_fallback is None:
            bare_fallback = (column, *basis)   # a bare unit column: use it only if no 'since' column wins
    return bare_fallback
