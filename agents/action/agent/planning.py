"""Known planning inputs and deterministic completion of verified source bindings."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

from agent.columns import load_schema
from agent.database import load_kb
from agent.ingestion_models import ExtractionPlan, FieldBinding
from agents.common.handoff import sha256, read_verified
from agents.common.mappings import mapping_id
from agent.evidence import semantic_options, time_options, identifier_options
from agent import settings
from agents.common.interpretation import assess


ROLES = {'IndivID': 'individual_id', 'TimeDays': 'time', 'BiomarkerQuantity': 'measurement'}


def decision_schema(context):
    """Bind known choices into structured output instead of asking for quotations."""
    from typing import Annotated, Literal, Union
    from pydantic import Field, create_model
    from agent.ingestion_models import (ColumnChoice, ConstantChoice, EvidenceChoice, ManualDecision,
        SemanticFields, TableDecision, TableMutationDecision)
    fields = {}
    scoped_constant = create_model('SourceConstantChoice',__base__=ConstantChoice,
        evidence_scope=(Literal['selected_source','current_cohort','external_cohort','background','unknown'],...))
    policy = load_schema()['ingestion_policy']
    normalize = lambda s: ''.join(c for c in s.lower() if c.isalnum())
    active=context.get('active_source_index',0)
    active_id=context['sources'][active]['source_mapping_id']
    headers = set(context['sources'][active].get('table_profile', {}).get('headers', []))
    for name in sorted(set(SemanticFields.model_fields)|{'SampleSource'}):
        options=context.get('semantic_evidence_options',{}).get(name,[])
        types=[scoped_constant]
        indices=[i for i,o in enumerate(options) if o.get('source_mapping_id',active_id)==active_id]
        if indices:
            indexed = create_model(name+'EvidenceChoice', __base__=EvidenceChoice,
                                   evidence_index=(Literal[tuple(indices)], ...))
            types.append(indexed)
        from agent.extraction import metadata_columns as stated_columns
        measurement = (context['sources'][active].get('fixed_fields', {}).get('BiomarkerQuantity') or {}).get('column')
        columns = sorted(stated_columns(name, headers, measurement))
        if columns:
            column = create_model(name+'ColumnChoice', __base__=ColumnChoice, column=(Literal[tuple(columns)], ...))
            types.append(column)
        fields[name]=(Annotated[Union[tuple(types)],Field(discriminator='kind')] if len(types)>1 else types[0],...)
    semantics = create_model('BoundSemanticFields', __base__=SemanticFields, **fields)
    source=context['sources'][active]
    def metadata_columns(name):
        names={normalize(h) for h in [name,*policy.get('metadata_column_aliases',{}).get(name,[])]}
        candidates=source.get('table_profile',{}).get('identity_candidates',{}).get(name,[])
        return tuple(sorted(h for h in headers if normalize(h) in names or h in candidates))
    supported=(source.get('extraction_context') or {}).get('bindings',{}) if source.get('extraction_readiness',{}).get('status')=='ready' else {}
    optional_names=tuple(name for name,spec in load_schema()['fields'].items()
        if spec['tier']!='essential' and name not in fields and
        name not in {'StudyID','GlobalIndivID','GlobalSampleID','GlobalInfectionID'} and
        (metadata_columns(name) or name in supported))
    def optional_choice(name):
        columns=metadata_columns(name)
        if not columns:return scoped_constant
        column=create_model(name+'MetadataColumn',__base__=ColumnChoice,column=(Literal[columns],...))
        return Annotated[Union[column,scoped_constant],Field(discriminator='kind')]
    optional=create_model('OptionalMetadata',__config__={'extra':'forbid'},
        **{name:(optional_choice(name)|None,None) for name in optional_names})
    choices = {'semantic_fields': (semantics, ...),
               'optional_fields':(optional,...),
               'source_index': (Literal[active], ...),
               'cohort': (str,...),'cohort_quote': (str,...),
               'source_origin':(Literal['primary','reused','mixed','model_derived','unknown'],...),
               'source_doi':(str,...),'raw_scale':(Literal['linear','log10','cycle_threshold','categorical','unknown'],...),
               'raw_units':(str,...)}
    times=[i for i,o in enumerate(context.get('time_evidence_options',[])) if o.get('source_mapping_id',active_id)==active_id]
    if times:
        choices['time_evidence_index'] = (Literal[tuple(times)], ...)
    if context.get('identifier_evidence_options'):
        if any(s.get('table_profile', {}).get('annotated_individual_rows') for s in context['sources']):
            choices['identifier_evidence_index'] = (Literal[tuple(range(len(context['identifier_evidence_options'])))], ...)
    mutation = create_model('BoundTableMutationDecision', __base__=TableMutationDecision, **choices)
    mutation._requires_source_context = True
    return create_model('BoundTableDecision', __base__=TableDecision,
        decision=(Annotated[Union[mutation, ManualDecision], Field(discriminator='action')], ...))


def ceiling_profile(data, header, measurement, paper_text):
    """A likely Ct no-detection value in the selected column, with any exact paper sentences stating it."""
    from agent.extraction import ceiling_candidate, ceiling_evidence
    if measurement not in header:
        return None
    position = header.index(measurement)
    found = ceiling_candidate(str(row[position]).strip() for row in data
                              if len(row) == len(header) and row[position] is not None)
    return {**found, 'evidence': ceiling_evidence(paper_text, found['value'])} if found else None


def _canonical_cell(value):
    """A cell as compared across files: numbers by value ('25.0' == '25'), text stripped."""
    text = str(value).strip()
    try:
        return repr(float(text))
    except ValueError:
        return text


def same_series(sources):
    """Drop sources whose measured series (individual, time, value) repeats a better-ranked source's:
    the same data shipped twice (Ke2022: data_samples.csv and the xlsx sheet data_samples). Each kept
    source lists the duplicates it stands for. Returns the kept sources in their original order."""
    kept, by_series = [], {}
    for source in sorted(sources, key=source_rank, reverse=True):
        fingerprint = (source.get('table_profile') or {}).get('series_sha256')
        if fingerprint and fingerprint in by_series:
            by_series[fingerprint].setdefault('duplicate_sources', []).append(
                {k: source.get(k) for k in ('source_mapping_id', 'file', 'sheet')})
            continue
        if fingerprint:
            by_series[fingerprint] = source
        kept.append(source)
    order = {id(s): i for i, s in enumerate(sources)}
    return sorted(kept, key=lambda s: order[id(s)])


MAX_CATEGORIES = 20      # a column with more distinct values is a measurement or an ID, not a category
SEPARATES = 0.95         # share of same-time repeat groups a column (or pair) must tell apart


def distinguishing_columns(header, data, columns):
    """Category columns that tell apart rows repeated at the same individual and time (gene target,
    swab type, replicate label, platform): one column separating >= SEPARATES of the repeat groups, else
    the best pair. Returns [{'column', 'values'}] (empty when rows do not repeat or nothing separates)."""
    from agent.extraction import MISSING
    keys = [columns.get(k) for k in ('individual_id', 'time')]
    if not all(k in header for k in keys) or columns.get('measurement') not in header:
        return []
    positions, quantity = [header.index(k) for k in keys], header.index(columns['measurement'])
    groups = {}
    for row in data:
        if len(row) == len(header) and row[quantity] is not None and str(row[quantity]).strip() not in MISSING:
            groups.setdefault(tuple(str(row[i]) for i in positions), []).append(row)
    repeats = [rows for rows in groups.values() if len(rows) > 1]
    if not repeats:
        return []
    skip = set(columns.values())
    candidates = []
    for i, name in enumerate(header):
        if name in skip or not str(name).strip():
            continue
        cells = [str(r[i]) for r in data if len(r) == len(header) and r[i] not in (None, '')]
        values = set(cells)
        # A category repeats across rows; a value unique to every row is a row ID, not a distinction.
        if 1 < len(values) <= MAX_CATEGORIES and len(values) < len(cells):
            candidates.append(i)
    def share(cols):
        return sum(len({tuple(str(r[c]) for c in cols) for r in rows}) == len(rows) for rows in repeats) / len(repeats)
    def textual(c):   # between equivalent columns prefer words ('Dry', 'VTM') over numeric codes ('0.0', '1.0')
        values = {str(r[c]) for r in data if len(r) == len(header) and r[c] not in (None, '')}
        return sum(not re.fullmatch(r'[-+]?\d+(?:\.\d+)?', v) for v in values) / max(1, len(values))
    candidates = sorted(candidates, key=textual, reverse=True)
    singles = sorted(((share([c]), textual(c), c) for c in candidates), reverse=True)
    singles = [(sh, c) for sh, _, c in singles]
    chosen = []
    if singles and singles[0][0] >= SEPARATES:
        chosen = [singles[0][1]]
    else:
        top = [c for _, c in singles[:6]]
        pairs = sorted(((share([a, b]), textual(a) + textual(b), (a, b)) for n, a in enumerate(top) for b in top[n + 1:]),
                       reverse=True)
        pairs = [(sh, ab) for sh, _, ab in pairs]
        if pairs and pairs[0][0] >= SEPARATES:
            chosen = list(pairs[0][1])
    return [{'column': header[c], 'values': sorted({str(r[c]) for r in data if len(r) == len(header)
                                                     and r[c] not in (None, '')})[:MAX_CATEGORIES]} for c in chosen]


ROW_DISTINCTION_FIELDS = ['AssayTargets', 'SampleMethod', 'SampleSource', 'ReadoutPlatform', 'replicate']
DISTINCTION_SYSTEM = (
    'Rows of a data table repeat at the same individual and time; the listed columns tell them apart. '
    'For each column choose what it records: AssayTargets (gene or assay target), SampleMethod (how the '
    'sample was collected or stored, e.g. dry swab vs transport medium), SampleSource (specimen or body '
    'site), ReadoutPlatform (instrument or test platform), or replicate (repeated samples of the same kind, '
    'e.g. duplicate swabs). Answer only with the choice per column.')


_NOT_TARGETS = {'ct', 'cq', 'cn', 'rt', 'pcr', 'qpcr', 'dna', 'rna', 'sars', 'cov', 'the', 'and', 'or'}


def target_names(codes, paper):
    """({code: target name}, quote) for gene-target codes that CONTAIN a target the paper names in one
    sentence about genes/targets ('ORF1ab, N, and S gene Ct values were used' -> ct_n_gene: N, ct_s_gene: S).
    Codes containing no named target ('ct_value') are kept as they are."""
    from agents.common.interpretation import paper_sentences
    for sentence in paper_sentences(paper or ''):
        if not re.search(r'(?i)\bgenes?\b|\btargets?\b', sentence):
            continue
        names = [t for t in re.findall(r'\b([A-Z][A-Za-z0-9]{0,6})\b', sentence) if t.casefold() not in _NOT_TARGETS]
        if len(set(names)) < 2:
            continue
        mapping = {}
        for code in codes:
            parts = {x for x in re.split(r'[^a-z0-9]+', str(code).casefold()) if x}
            hits = [n for n in dict.fromkeys(names) if n.casefold() in parts]
            mapping[code] = hits[0] if len(hits) == 1 else code
        if any(mapping[c] != c for c in codes):
            return mapping, sentence
    return {}, ''


def choose_row_distinctions(columns, measurement, pathogen, complete):
    """Ask the Mapper's model which KB field each distinguishing column records. Returns {column: field}."""
    from agents.common import pathogens
    if not columns or complete is None:
        return {}
    names = [c['column'] for c in columns]
    schema = {'title': 'RowDistinctions', 'type': 'object', 'additionalProperties': False, 'required': names,
              'properties': {n: {'type': 'string', 'enum': ROW_DISTINCTION_FIELDS} for n in names}}
    user = json.dumps({'measurement_column': measurement, 'columns': columns,
                       'pathogen_background': pathogens.context([pathogen] if pathogen else None)}, ensure_ascii=False)
    answer = complete(DISTINCTION_SYSTEM, user, schema) or {}
    return {n: answer[n] for n in names if answer.get(n) in ROW_DISTINCTION_FIELDS}


def table_profile(artifact, state):
    if not state.get('paper_path'):
        return {}
    from agent.extraction import _table, MISSING, number
    location = artifact['source'].get('location') or {}
    try:
        raw = read_verified(Path(state['paper_path']).resolve().parent, artifact)
        header, data = _table(raw, Path(artifact['path']).suffix.lower(),
                              SimpleNamespace(sheet=location.get('sheet'), header_row=location.get('row_offset',0)+1))
        columns = artifact['source'].get('columns') or {}
        id_column = columns.get('individual_id')
        identifiers = [str(row[header.index(id_column)]) for row in data if len(row)==len(header)] if id_column in header else []
        keys=[columns.get(k) for k in ('individual_id','time')]
        identity_candidates={field:[c for c in header if c.lower().replace('_','') in names]
                             for field,names in {'InfectionID':{'infectionid','infectionevent','episodeid'},
                                                 'SampleID':{'sampleid','specimenid'},
                                                 'SampleSource':{'samplesource','sampletype','specimen','site'}}.items()}
        groups={}
        episode_groups={};numeric=[];nonnumeric=set();observed=0;series=[]
        if all(c in header for c in keys) and columns.get('measurement') in header:
            positions=[header.index(c) for c in keys];quantity=header.index(columns['measurement'])
            episode=identity_candidates['InfectionID'][0] if len(identity_candidates['InfectionID'])==1 else None
            for row in data:
                if len(row)!=len(header) or row[quantity] is None or str(row[quantity]).strip() in MISSING:continue
                value=str(row[quantity]);observed+=1
                key=tuple(str(row[i]) for i in positions);groups.setdefault(key,set()).add(value)
                series.append(tuple(_canonical_cell(x) for x in (*key, value)))
                if episode:episode_groups.setdefault((*key,str(row[header.index(episode)])),set()).add(value)
                try:numeric.append(number(value))
                except ValueError:nonnumeric.add(value)
        return {'source_rows': len(data), 'headers': header,
                'distinguishing_columns': distinguishing_columns(header, data, columns),
                'series_sha256': sha256(json.dumps(sorted(series)).encode()) if series else None,
                'identity_candidates':identity_candidates,
                'conflicting_individual_time_keys':sum(len(v)>1 for v in groups.values()),
                'conflicts_after_infection_id':sum(len(v)>1 for v in episode_groups.values()) if episode_groups else None,
                'measurement_summary':{'nonmissing':observed,'numeric_count':len(numeric),
                    'minimum':str(min(numeric)) if numeric else None,'maximum':str(max(numeric)) if numeric else None,
                    'nonnumeric_examples':sorted(nonnumeric)[:5]},
                'annotated_individual_rows': sum(v.rstrip().endswith('*') for v in identifiers),
                'detection_ceiling': ceiling_profile(data, header, columns.get('measurement'), state.get('paper_text') or ''),
                'unmapped_columns': [c for c in header if c not in columns.values()]}
    except (OSError, ValueError, KeyError) as exc:
        return {'error': str(exc)}


def _mapper_complete():
    """Structured model call for the Mapper's own model role (action.mapper_model, default the main
    model qwen3:14b); None when disabled (KB_MAPPER=off)."""
    import os
    if os.environ.get('KB_MAPPER', 'on').lower() in ('off', '0', 'false'):
        return None
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_core.exceptions import OutputParserException
    from pydantic import ValidationError
    from agent import llm as llm_module
    from agents.common.interpretation import model_context_schema
    chat = llm_module.make_chat_model('mapper')
    _NUDGE = ('\n\nYour previous reply was not valid JSON for the schema. Reply with ONE JSON object '
              'that matches the schema exactly: no prose, no markdown fences, all required fields.')
    def complete(system, user, schema=None):
        model = llm_module.structured(chat, schema or model_context_schema(), 'mapper')
        # A local qwen3 model occasionally emits prose or a truncated object that the structured
        # parser rejects (OutputParserException). Retry with an explicit nudge, then give up by
        # returning None rather than raising: the Mapper tolerates None (complete(...) or {}) and
        # keeps whatever deterministic repair it already made, instead of losing the whole amendment.
        for attempt in range(3):
            try:
                out = model.invoke([SystemMessage(system), HumanMessage(user + (_NUDGE if attempt else ''))])
            except (OutputParserException, ValidationError):
                continue
            if out is None:
                continue
            return out if isinstance(out, dict) else out.model_dump()
        return None
    return complete


def _amend_mapping(candidate, source, state):
    """Let the Mapper repair a needs_mapping source. A ready amendment replaces the screened
    interpretation for this plan only and is kept on the candidate (before/after) so it is shown
    and approved together with the final diff; the screening record is not changed."""
    from agent.mapper import map_source
    try:
        complete = state.get('mapper_complete') or _mapper_complete()
        if complete is None:
            return
        result = map_source(candidate['extraction_context'], source, state.get('paper_text') or '', complete=complete)
    except Exception as exc:   # a failed repair leaves the source needs_mapping, as before
        candidate['mapping_amendment'] = {'status': 'failed', 'error': f'{type(exc).__name__}: {exc}'}
        return
    candidate['mapping_amendment'] = {'status': result['status'], 'method': result['method'],
                                      'issues_before': candidate['extraction_readiness'].get('issues', []),
                                      'issues_after': result['issues'], 'changes': result['changes']}
    if result['status'] == 'ready':
        candidate['extraction_context'] = result['context']
        candidate['extraction_readiness'] = {'status': 'ready', 'issues': [], 'amended_by': 'mapper'}
    elif result['changes']:
        # A partial repair still resolved issues: keep it so extraction and the verifier see the
        # repaired quotes and only the issues that remain.
        candidate['extraction_context'] = result['context']
        candidate['extraction_readiness'] = {'status': result['status'], 'issues': result['issues'],
                                             'amended_by': 'mapper'}


# Fix 1: when several verified tables exist, extract the most useful one first.
_RAW_LOAD = re.compile(r'(?i)load|\bct\b|ct_|_ct|\bcq\b|cop(?:y|ies)|rna|titr?e|viremia|viraemia|pfu|tcid|ffu|genome')
_DERIVED = re.compile(r'(?i)probabilit|predict|fitted|\bfit\b|_fit|model|simulat|posterior|summary|mean_|median_|estimate')


def source_rank(candidate):
    """Order verified sources: ready to extract, then raw pathogen load over derived quantities
    (culture probability, model fits, summaries), then more observed values."""
    measurement = ((candidate.get('fixed_fields') or {}).get('BiomarkerQuantity') or {}).get('column') or ''
    name = f"{measurement} {candidate.get('file') or ''} {candidate.get('sheet') or ''}"
    profile = (candidate.get('table_profile') or {}).get('measurement_summary') or {}
    return (candidate.get('extraction_readiness', {}).get('status') == 'ready',
            not _DERIVED.search(name), bool(_RAW_LOAD.search(measurement)),
            int(profile.get('numeric_count') or 0))


def prefer_offset_time(handoff, paper_dir):
    """Before planning: record the real header row of a table with title rows above it; and when a verified long table's time column holds calendar dates and the same table
    has a numeric 'since' offset column (Russell2024: swab_date vs t_since_first_pos), use the offset
    column with the reference event its header declares. The change is recorded on the source
    (time_column_change) and reported as a decision to confirm. Returns the (copied) handoff."""
    from copy import deepcopy
    from agent.extraction import _table
    from agents.common.interpretation import offset_time_column
    handoff = deepcopy(handoff or {})
    from agents.screening.core.data_access import header_index
    for artifact in handoff.get('artifacts', []):
        source = artifact.get('source') or {}
        columns = source.get('columns') or {}
        location = source.get('location') or {}
        preview = source.get('preview')
        skip = header_index(preview) if isinstance(preview, list) and len(preview) > 1 else 0
        if source.get('status') == 'verified' and skip and not location.get('row_offset'):
            # Title rows above the header (records screened before the header row was recorded).
            source['header_row_change'] = {'from': 0, 'to': skip}
            source['location'] = location = {**location, 'row_offset': skip}
        if source.get('status') != 'verified' or str(columns.get('individual_id', '')).startswith('(each column'):
            continue
        try:
            raw = read_verified(Path(paper_dir), artifact)
            header, data = _table(raw, Path(artifact['path']).suffix.lower(),
                                  SimpleNamespace(sheet=location.get('sheet'), header_row=location.get('row_offset', 0) + 1))
        except Exception:   # unreadable here: extraction reports it as before
            continue
        better = offset_time_column(columns, header, data, columns.get('individual_id'))
        if better:
            column, unit, anchor = better
            source['time_column_change'] = {'from': columns['time'], 'to': column, 'anchor': anchor}
            source['columns'] = {**columns, 'time': column}
            context = source.get('extraction_context')
            if isinstance(context, dict):
                source['extraction_context'] = {**context, 'time_unit': unit, 'time_anchor': anchor,
                                                'time_quote': column, 'time_quote_source': 'table_header'}
            source.pop('extraction_readiness', None)   # reassessed with the new column
            continue
        # No numeric 'since' offset column, but the time column itself holds calendar dates: align
        # each individual's samples to that individual's earliest sampling date (first_sample origin),
        # so the day axis is computable instead of dropping every row. Recorded so planning sets the
        # fallback and the decision is reported for confirmation.
        if date_valued_time_column(columns, header, data):
            # No biological anchor is stated for a pure calendar-date axis; the only defensible
            # numeric day axis is each individual's elapsed days from its OWN earliest sample (a
            # table-relative epoch). Record that honest anchor so validation permits the alignment
            # and the reviewer sees exactly what day 0 means.
            anchor = 'earliest sample per individual (table-relative date epoch; no stated biological anchor)'
            source['date_alignment'] = {'time_column': columns['time'], 'basis': 'first_sample', 'anchor': anchor}
            context = source.get('extraction_context')
            if isinstance(context, dict):
                source['extraction_context'] = {**context, 'time_unit': 'days', 'time_anchor': anchor,
                                                'time_quote': anchor, 'time_quote_source': 'table_header'}
            source.pop('extraction_readiness', None)
    return handoff


def date_valued_time_column(columns, header, rows):
    """True when the selected time column holds calendar dates (so it needs date alignment, not a
    numeric day axis) and the table has no better numeric offset column was found by the caller."""
    from agents.common.interpretation import _DATE_VALUE
    time = (columns or {}).get('time')
    if not time or time not in header:
        return False
    i = header.index(time)
    values = [str(r[i]).strip() for r in rows if len(r) == len(header) and r[i] not in (None, '') and str(r[i]).strip()]
    return bool(values) and sum(bool(_DATE_VALUE.match(v)) for v in values) >= 0.8 * len(values)


def _pathogen_background(semantics):
    """Background for the pathogens this paper's evidence names (context only, never evidence)."""
    from agents.common import pathogens
    names = sorted({o.get('value') for o in semantics.get('Pathogen') or [] if o.get('value')})
    return pathogens.context(names) if names else pathogens.context()


def build_context(state):
    schema = load_schema()
    frame = load_kb()
    sources, signatures = [], set()
    for artifact in (state.get('handoff') or {}).get('artifacts', []):
        source = artifact.get('source') or {}
        if source.get('status') != 'verified' or source.get('scientific_relevance') != 'relevant':
            continue
        location, columns = source.get('location') or {}, source.get('columns') or {}
        wide = columns.get('individual_id', '').startswith('(each column is an individual)')
        fixed = {field: {'column': columns[role]} for field, role in ROLES.items()
                 if columns.get(role) and (not wide or field == 'TimeDays')}
        individuals = {}
        if wide:
            head = source.get('preview') or []
            if isinstance(head, list):
                for row in head[:4]:
                    if isinstance(row, list) and columns.get('time') in row:
                        individuals = {str(c).strip(): str(c).strip() for c in row
                                       if c is not None and str(c).strip() and c != columns['time']}
                        break
        candidate = {'source_mapping_id': mapping_id(artifact),
                     'artifact_sha256': artifact['sha256'], 'file': location.get('file'),
                     'sheet': location.get('sheet'), 'header_row': location.get('row_offset', 0) + 1,
                     'layout': 'wide' if wide else 'long', 'fixed_fields': fixed,
                     'individual_columns': individuals,
                     'preview': (source.get('preview') or [])[:4],
                     'complete_mapping': bool(individuals and 'TimeDays' in fixed) if wide else set(fixed) == set(ROLES)}
        signature = json.dumps({k: candidate[k] for k in ('artifact_sha256','sheet','header_row','fixed_fields','individual_columns')}, sort_keys=True)
        if signature not in signatures:
            signatures.add(signature)
            candidate['source_index'] = len(sources)
            candidate['table_profile'] = table_profile(artifact, state)
            review=((state.get('screening') or {}).get('source_reviews') or {}).get(source.get('source_review_id'),{})
            candidate['screening_interpretation']={who:{k:(review.get(who) or {}).get(k) for k in ('units','assay','reason')}
                                                 for who in ('reader','critic')} if review else {}
            candidate['extraction_context']=source.get('extraction_context') or review.get('extraction_context') or {}
            candidate['extraction_readiness']=assess(candidate['extraction_context'],source,state.get('paper_text') or '')
            screened_readiness=source.get('extraction_readiness') or review.get('extraction_readiness') or {}
            if screened_readiness.get('status')=='needs_review':
                candidate['extraction_readiness']={'status':'needs_review','issues':screened_readiness.get('issues',[])}
            if candidate['extraction_readiness'].get('status')=='needs_mapping':
                _amend_mapping(candidate, source, state)
            distinct = (candidate['table_profile'] or {}).get('distinguishing_columns') or []
            if distinct:
                try:
                    complete = state.get('mapper_complete') or _mapper_complete()
                    pathogen = ((candidate['extraction_context'].get('bindings') or {}).get('Pathogen') or {}).get('value')
                    candidate['row_distinctions'] = choose_row_distinctions(distinct, columns.get('measurement'), pathogen, complete)
                    for d in distinct:   # gene-target codes the paper names: mapped, with its sentence as evidence
                        if candidate['row_distinctions'].get(d['column']) == 'AssayTargets':
                            mapping, quote = target_names(d['values'], state.get('paper_text') or '')
                            if mapping:
                                candidate.setdefault('category_maps', {})[d['column']] = {'map': mapping, 'quote': quote}
                except Exception as exc:   # no choice: extraction reports the repeats as before
                    candidate['row_distinctions'] = {}
                    candidate['row_distinctions_error'] = f'{type(exc).__name__}: {exc}'
            # Offer the planner the (possibly Mapper-amended) interpretation, not screening's original quotes.
            candidate['semantic_evidence_options']=semantic_options(state.get('paper_text') or '',
                                                                    {**source,'extraction_context':candidate['extraction_context']},review)
            contract=candidate['extraction_context']
            candidate['time_evidence_options']=([{**{k:contract[k] for k in ('time_unit','time_anchor','time_quote')},
                                                 'time_quote_source':contract.get('time_quote_source','paper')}]
                                                if candidate['extraction_readiness']['status']=='ready' else
                                                time_options(state.get('paper_text') or '',columns))
            sources.append(candidate)
    sources = same_series(sources)
    for i, source in enumerate(sources):
        source['source_index'] = i
    doi = ((state.get('screening') or {}).get('paper') or {}).get('doi') or ''
    from agent.extraction import _doi
    records = frame.reindex(columns=['StudyID','DOI']).fillna('').to_dict('records')
    namespaces = sorted({str(row['StudyID']) for row in records
                         if _doi(str(row.get('DOI', ''))) == _doi(doi) and row.get('StudyID')}) if doi else []
    study_id = namespaces[0] if len(namespaces) == 1 else 'opkc_' + sha256(_doi(doi).encode())[:16]
    namespace_error = 'DOI has multiple namespaces; explicit lineage review required' if len(namespaces) > 1 else None
    if any(str(row.get('StudyID', '')) == study_id and _doi(str(row.get('DOI', ''))) != _doi(doi)
           for row in records):
        namespace_error = 'Study namespace belongs to another DOI; explicit lineage review required'
    semantics={};times=[]
    for source in sources:
        for field,options in source.pop('semantic_evidence_options').items():
            semantics.setdefault(field,[]).extend({**o,'source_mapping_id':source['source_mapping_id']} for o in options)
        offset=len(times)
        times.extend({**o,'source_mapping_id':source['source_mapping_id'],'time_evidence_index':offset+i}
                     for i,o in enumerate(source.pop('time_evidence_options')))
    screened=((state.get('screening') or {}).get('data_access') or {}).get('sources',[])
    readiness='needs_digitization' if not sources and any(s.get('extraction_method')=='digitize_figure' for s in screened) else 'needs_source_bytes' if not sources and state.get('handoff') else 'needs_mapping'
    active=max(range(len(sources)),key=lambda i:source_rank(sources[i])) if sources else 0
    if state.get('source_mapping_id'):
        matches=[i for i,s in enumerate(sources) if s['source_mapping_id']==state['source_mapping_id']
                 or state['source_mapping_id'] in {d.get('source_mapping_id') for d in s.get('duplicate_sources') or []}]
        if not matches:raise ValueError('Requested source mapping is not in the verified handoff')
        active=matches[0]
    return {'kb': {'row_count': len(frame), 'sha256': sha256(settings.kb_path().read_bytes())},
            'active_source_index':active,
            # Fix 1: every other verified table stays visible, best first, so it can be extracted next.
            'other_sources':[{k:sources[i].get(k) for k in ('source_mapping_id','file','sheet')}
                             | {'readiness':sources[i]['extraction_readiness'].get('status'),
                                'measurement':((sources[i].get('fixed_fields') or {}).get('BiomarkerQuantity') or {}).get('column')}
                             for i in sorted(range(len(sources)),key=lambda i:source_rank(sources[i]),reverse=True) if i!=active],
            'schema': {'version': schema['version'], 'sha256':sha256(settings.schema_path().read_bytes()), 'canonical_fields': list(schema['fields']),
                       'field_definitions': {k: v['definition'] for k, v in schema['fields'].items()
                                             if v['tier'] == 'essential'}},
            'metadata': {'DOI': doi, 'study_id': study_id,
                         'namespace_error': namespace_error,
                         'code_owned_fields': ['DOI','StudyID','GlobalIndivID','GlobalSampleID','GlobalInfectionID']},
            'coverage': {'scope': 'selected measurement only',
                         'readiness':readiness,
                         'verified_mapping_ids': [s['source_mapping_id'] for s in sources],
                         'whole_study_complete': False},
            'semantic_evidence_options': semantics,
            'time_evidence_options': times,
            'identifier_evidence_options': identifier_options(state.get('paper_text') or ''),
            'normalization_policy': schema['ingestion_policy'].get('semantic_aliases', {}),
            'pathogen_background': _pathogen_background(semantics),
            'sources': sources}


def prefill(proposal, context):
    """Fill omitted known inputs; never replace a conflicting model interpretation."""
    plan = proposal.extraction_plan
    if plan is None:
        return proposal, []
    candidates = [s for s in context['sources']
                  if (not plan.artifact_sha256 or s['artifact_sha256'] == plan.artifact_sha256)
                  and (plan.sheet is None or s['sheet'] == plan.sheet)
                  and (not plan.source_mapping_id or s['source_mapping_id'] == plan.source_mapping_id)]
    if len(candidates) != 1:
        return proposal, ['extraction_plan.artifact_sha256/sheet: select exactly one verified source from the supplied sources; ambiguous choices are not filled']
    source = candidates[0]
    fields = {**{k: FieldBinding(**v) for k, v in source['fixed_fields'].items()}, **plan.fields}
    from agent.extraction import IDENTITY_COLUMN_FIELDS, metadata_columns as stated_columns
    headers = (source.get('table_profile') or {}).get('headers') or []
    for name in IDENTITY_COLUMN_FIELDS:
        found = stated_columns(name, headers) if name not in fields else []
        if len(found) == 1:
            fields[name] = FieldBinding(column=found[0])
    replicate = None
    for column, field in (source.get('row_distinctions') or {}).items():
        if field == 'replicate':
            replicate = column
        elif field not in fields or fields[field].column is None:
            # The column states this KB field per row; it replaces a paper-wide constant for the same field
            # (Wongnak2024: Swab_ID 'Left_tonsil_1' as SampleSource, more specific than 'oropharyngeal swab').
            category = (source.get('category_maps') or {}).get(column) or {}
            fields[field] = FieldBinding(column=column, value_map=category.get('map') or {}, quote=category.get('quote') or '')
    if source.get('layout') == 'wide':
        # A wide table's IDs and values come only from its individual columns: drop IndivID/quantity
        # bindings a model copied from screening's '(each column is an individual): ...' marker.
        for name in ('IndivID', 'BiomarkerQuantity'):
            fields.pop(name, None)
    values = {**plan.model_dump(), 'fields': {k: v.model_dump() for k, v in fields.items()},
              'artifact_sha256': plan.artifact_sha256 or source['artifact_sha256'],
              'source_mapping_id': source['source_mapping_id'],
              'sheet': plan.sheet if plan.sheet is not None else source['sheet']}
    if 'header_row' not in plan.model_fields_set:
        values['header_row'] = source['header_row']
    if replicate:
        values['replicate_column'] = replicate
    if 'individual_columns' not in plan.model_fields_set or (source.get('layout') == 'wide' and not plan.individual_columns):
        values['individual_columns'] = source['individual_columns']
    return proposal.model_copy(update={'extraction_plan': ExtractionPlan.model_validate(values)}), []


def _units_follow_raw(fields, source_context, context):
    """Values that are not converted keep their raw units: a plan that writes linear units for log10 raw
    values (s41564-024: raw 'log10(GE per ml)', Units 'GE per ml') takes the raw units, with an exact
    sentence from the paper's own evidence options. Unchanged when no such sentence exists."""
    from agent.evidence import canonical_value
    units, quantity = fields.get('Units'), fields.get('BiomarkerQuantity')
    if not (units and units.value is not None and source_context):
        return
    if quantity and (quantity.transform != 'identity' or (quantity.scale, quantity.offset) != ('1', '0')):
        return
    raw = canonical_value('Units', source_context.get('raw_units') or '')
    if not raw or canonical_value('Units', units.value) == raw:
        return
    option = next((o for o in (context.get('semantic_evidence_options') or {}).get('Units') or []
                   if canonical_value('Units', o.get('value') or '') == raw and o.get('quote')), None)
    if option:
        fields['Units'] = FieldBinding(value=raw, quote=option['quote'], evidence_scope='selected_source')
        return
    # No separate Units evidence option, but the source contract already records the raw units and a
    # log/cycle scale that an unconverted quantity must keep. Writing linear units for log10 raw values
    # mislabels the scale (e.g. s41564-024 / elife.92606: raw 'log10(GE per ml)' / 'log10(copies/mL)'
    # written as 'copies/mL'). Take the raw units, carrying the source_context's own units quote.
    if source_context.get('raw_scale') in ('log10', 'cycle_threshold'):
        quote = (source_context.get('raw_units_quote') or (source_context.get('bindings') or {})
                 .get('Units', {}).get('quote') or units.quote or '')
        fields['Units'] = FieldBinding(value=raw, quote=quote, evidence_scope='selected_source')


# Assay families that cannot be the quantitation assay for a molecular pathogen-load measurement
# (RNA copies / log10 copies / Ct). An antigen or serological test detects protein/antibody, not the
# viral RNA load being extracted; picking it contradicts the measurement (elife.92606 baseline: the
# viremia column is RT-qPCR, not the NS1 antigen test mentioned for case definition).
_NON_MOLECULAR_ASSAY = re.compile(r'(?i)\b(antigen|ns1|elisa|serolog|antibod|lateral.?flow|rapid.?(?:diagnostic|test)|rdt)\b')
_MOLECULAR_ASSAY = re.compile(r'(?i)rt.?q?pcr|\bpcr\b|qpcr|reverse.?transcription|nucleic.?acid|molecular')


def _assay_follows_measurement(fields, source_context, context):
    """A quantitative molecular pathogen-load measurement (log10/Ct/copies) cannot be reported by an
    antigen/serology assay. If AssayType resolved to such a non-molecular test, replace it with an
    RT-PCR/RT-qPCR candidate from the paper's own evidence options when one exists."""
    from agent.evidence import canonical_value
    assay = fields.get('AssayType')
    if not assay or assay.value is None or not _NON_MOLECULAR_ASSAY.search(assay.value):
        return
    raw_units = canonical_value('Units', (source_context or {}).get('raw_units') or '')
    molecular_measurement = ((source_context or {}).get('raw_scale') in ('log10', 'cycle_threshold')
                             or raw_units in {'Ct', 'Cq', 'CN'} or 'copies' in raw_units.lower())
    if not molecular_measurement:
        return
    options = (context.get('semantic_evidence_options') or {}).get('AssayType') or []
    pcr = next((o for o in options if o.get('value') and _MOLECULAR_ASSAY.search(o['value']) and o.get('quote')), None)
    if pcr:
        fields['AssayType'] = FieldBinding(value=pcr['value'], quote=pcr['quote'], evidence_scope='selected_source')


# Semantic fields whose constant value must be stated verbatim (or by a schema alias) in its quote.
# When the model names a value its own quote does not support but the quote DOES name exactly one
# valid canonical value, snap to the evidenced value instead of failing: this yields the correct
# row the paper actually states (e.g. Units='copies/mL' with a 'genome equivalents per ml' quote ->
# the canonical copies/mL the quote names; AssayType mis-worded -> the assay the quote names).
_RECOVERABLE_CONSTANT_FIELDS = ('Units', 'Biomarker', 'AssayType', 'IndivSpecies', 'Pathogen', 'SampleSource')


def _recover_constants_from_quotes(fields):
    """Correct a mis-stated semantic constant to the single canonical value its quote supports.

    Only acts on constant bindings (value set, no column) whose current value is NOT supported by
    the quote; leaves a value the quote already supports, and leaves an ambiguous quote (several
    canonical values present) untouched so the model/verifier still resolves it. In-place."""
    from agent.evidence import supporting_term, canonical_value, canonical_from_quote
    bound = {f: canonical_value(f, b.value) for f, b in fields.items() if b.value is not None}
    for name in _RECOVERABLE_CONSTANT_FIELDS:
        binding = fields.get(name)
        if binding is None or binding.column is not None or binding.value is None or not binding.quote:
            continue
        if supporting_term(name, canonical_value(name, binding.value), binding.quote, bound=bound):
            continue   # the quote already supports the stated value
        recovered = canonical_from_quote(name, binding.quote, bound=bound)
        if recovered and canonical_value(name, binding.value) != recovered:
            fields[name] = binding.model_copy(update={'value': recovered})
            bound[name] = recovered


def assemble(decision, context):
    """Translate a narrow model decision into the existing proposal contract."""
    from agent.models import Evidence, KBChangeProposal, RowTarget
    choice = decision.decision
    common = {key: getattr(choice, key) for key in (
        'action', 'reasoning_summary', 'confidence', 'unresolved_questions', 'risks')}
    if choice.action not in {'recruit', 'revise'}:
        return KBChangeProposal(**common,
            evidence=[Evidence(evidence_id=f'manual-{i}', quote=quote) for i, quote in enumerate(choice.source_quotes)],
            target_rows=[RowTarget(match=target) for target in choice.target_rows])
    if choice.source_index >= len(context['sources']):
        raise ValueError('source_index: choose one of the supplied source_index values')
    source = context['sources'][choice.source_index]
    metadata = context.get('metadata') or {}
    if metadata.get('namespace_error'):
        raise ValueError(metadata['namespace_error'])
    study_id = metadata.get('study_id') or choice.study_id
    identifiers = {'identifier_cleanup': choice.identifier_cleanup, 'identifier_quote': choice.identifier_quote}
    if choice.identifier_evidence_index is not None:
        options = context.get('identifier_evidence_options') or []
        if choice.identifier_evidence_index >= len(options):
            raise ValueError('identifier_evidence_index: select an existing supplied option')
        identifiers = options[choice.identifier_evidence_index]
    time = {'time_unit': choice.time_unit, 'time_anchor': choice.time_anchor, 'time_quote': choice.time_quote,
            'time_quote_source':choice.time_quote_source}
    if choice.time_evidence_index is not None:
        options = context.get('time_evidence_options') or []
        if choice.time_evidence_index >= len(options):
            raise ValueError('time_evidence_index: select an existing supplied time option')
        selected=options[choice.time_evidence_index]
        if selected.get('source_mapping_id') not in (None,source['source_mapping_id']):
            raise ValueError('time_evidence_index belongs to a different selected measurement')
        time={key:selected.get(key,'paper' if key=='time_quote_source' else '') for key in time}
    fields = {}
    for name, binding in choice.semantic_fields:
        if binding.kind == 'evidence':
            options = (context.get('semantic_evidence_options') or {}).get(name, [])
            if binding.evidence_index >= len(options):
                raise ValueError(f'fields.{name}.evidence_index: choose an existing evidence option for this field')
            selected=options[binding.evidence_index]
            if selected.get('source_mapping_id') not in (None,source['source_mapping_id']):
                raise ValueError(f'fields.{name}: evidence belongs to another source mapping')
            values={k:v for k,v in selected.items() if k in {'value','column','quote'}}
            values['evidence_scope']='selected_source'
        else:
            values = binding.model_dump(exclude={'kind'})
        fields[name] = FieldBinding(**values)
    optional_fields=choice.optional_fields
    if hasattr(optional_fields,'model_dump'):
        optional_fields=optional_fields.model_dump(exclude_none=True)
    optional_fields={name:binding if isinstance(binding,FieldBinding) else
                     FieldBinding(**{k:v for k,v in (binding if isinstance(binding,dict) else
                         binding.model_dump()).items() if k!='kind'})
                     for name,binding in optional_fields.items()}
    duplicate = fields.keys() & optional_fields.keys()
    if duplicate:
        raise ValueError('optional_fields: must not override semantic_fields: ' + ', '.join(sorted(duplicate)))
    fields.update(optional_fields)
    _recover_constants_from_quotes(fields)
    if choice.quantity_transform!='identity' or (choice.quantity_scale,choice.quantity_offset)!=('1','0'):
        raw=(source['fixed_fields'].get('BiomarkerQuantity') or {}).get('column')
        if not raw:raise ValueError('Wide quantity transforms need a reviewed stream mapping; preserve raw values')
        fields['BiomarkerQuantity']=FieldBinding(column=raw,transform=choice.quantity_transform,scale=choice.quantity_scale,
            offset=choice.quantity_offset,quote=choice.quantity_quote,evidence_scope='selected_source')
    source_context=None
    if source.get('extraction_readiness',{}).get('status')=='ready':
        source_context=dict(source['extraction_context'])
        from agent.evidence import canonical_value
        for name,binding in source_context['bindings'].items():
            if name!='Units' and name in fields and binding.get('value') is not None and fields[name].value is not None and canonical_value(name,binding['value'])!=canonical_value(name,fields[name].value):
                raise ValueError(f'fields.{name}: contradicts the screened source contract; request a targeted source-mapping amendment')
            fields.setdefault(name,FieldBinding(**{k:v for k,v in binding.items() if k in {'value','column','quote'}},evidence_scope=binding['scope']))
        # Constants merged from the screened/Mapper contract can also mis-state a value their quote does
        # not support (elife.92606: Units 'log10(copies/mL)' from a 'copies per mL' quote). Correct them
        # to the value the evidence names, so a sound extraction reaches approval instead of failing.
        _recover_constants_from_quotes(fields)
    elif getattr(type(choice),'_requires_source_context',False) or choice.cohort:
        source_context={'cohort':choice.cohort,'cohort_quote':choice.cohort_quote,'origin':choice.source_origin,
            'source_doi':choice.source_doi,'raw_scale':choice.raw_scale,'raw_units':choice.raw_units,'issues':[],**time,
            'bindings':{k:{**({'column':b.column} if b.column is not None else {'value':b.value}),
                           'quote':b.quote,'scope':b.evidence_scope if b.value is not None else 'selected_source'}
                        for k,b in fields.items()}}
    _units_follow_raw(fields, source_context, context)
    _assay_follows_measurement(fields, source_context, context)
    # Code-owned, like study_id: attach an evidenced no-detection ceiling; extraction re-validates it.
    ceiling = (source.get('table_profile') or {}).get('detection_ceiling') or {}
    if ceiling.get('evidence'):
        identifiers = {**identifiers, 'detection_ceiling': ceiling['value'],
                       'detection_ceiling_quote': ceiling['evidence'][0]}
    # Calendar-date time column with no numeric offset alternative: default to first_sample date
    # alignment (set by prefer_offset_time) unless the model already chose an explicit origin. This
    # makes a pure-date axis computable instead of dropping every row.
    time_origin_fallback = choice.time_origin_fallback
    if (source.get('date_alignment') and not choice.time_origin_column
            and choice.time_origin_fallback == 'none'):
        time_origin_fallback = 'first_sample'
    plan = ExtractionPlan(artifact_sha256=source['artifact_sha256'], study_id=study_id,
        source_mapping_id=source['source_mapping_id'],
        fields=fields, sheet=source['sheet'], header_row=source['header_row'],
        individual_columns=source['individual_columns'], **time,
        **identifiers,source_context=source_context,time_origin_column=choice.time_origin_column,
        time_origin_fallback=time_origin_fallback)
    return KBChangeProposal(**common, study_id=study_id, extraction_plan=plan)
