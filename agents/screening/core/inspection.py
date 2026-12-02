"""Mandatory bounded data inspection, using file identities supplied by tools."""
import json
import re
from . import prompts
from .vocabulary import field_mapping_ok

from .data_access import WIDE, inspect_source, table_header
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


TABULAR = {'.csv', '.tsv', '.xlsx', '.rds', '.json'}
PREVIEWABLE = TABULAR | {'table', 'figure'}
_STORED_PREFIX = re.compile(r'^[0-9a-f]{64}-')
# Files from a cited tool's test/example folders or docs are not the study's observations.
_ANCILLARY_PATH = re.compile(r'(?i)(?:^|[/_.-])(?:tests?|test-data|examples?|fixtures?|docs?|vignettes?)(?:[/_.-]|$)')
# '(?<![a-z])fig', not '\bfig': an underscore is a word character, so '\bfig' skipped 'SI_Fig_4A_data.xlsx'
# while catching 'Fig_2A_data.xlsx' (Savela 2022: SI storage tables were previewed, the Fig 2 kinetics never).
_ANCILLARY_NAME = re.compile(r'(?i)calibrat|readme|_lod|code|param|simulat|predict|residual|posterior|prior|'
                             r'mcmc|trace|summary|figure|(?<![a-z])fig[_ s-]?\d')
# Supplementary-figure data come after main-figure data among figure-named files.
_SI_FIGURE = re.compile(r'(?i)(?<![a-z])(?:si|supp\w*)[_ -]*fig|(?<![a-z])fig(?:ure)?[_ -]*s\d|extended[_ -]*data[_ -]*fig')
# Superseded copies inside a repository (Wongnak 2024: Analysis_Data/Archive/ held an older, larger table).
_ARCHIVE_PATH = re.compile(r'(?i)/(?:archived?|archives|old|deprecated|superseded|backups?)/')
_DATA_NAME = re.compile(r'(?i)raw|data|individual|patient|participant|subject|viral|load|\bct\b|ct_|pcr|'
                        r'shedding|kinetic|longitudinal|swab|sample')
_SUPPLEMENT = re.compile(r'(?i)/bin/|suppl|supplementary|\bmoesm|\.s\d{3}\b')


def _priority(source):
    """Preview order: tables first, then the paper's own data files ahead of ancillary files.

    Stored names start with a sha256, so alphabetical order alone is effectively random."""
    file = source.get('file', '')
    name = _STORED_PREFIX.sub('', file.rsplit('/', 1)[-1]).lower()
    url = (source.get('url') or '').lower()
    ancillary = bool(_ANCILLARY_PATH.search(url) or _ANCILLARY_NAME.search(name) or _OUTPUT_PATH.search(url)
                     or _ARCHIVE_PATH.search(url))
    supplement = bool(_SUPPLEMENT.search(url) or _SUPPLEMENT.search(name))
    data_folder = bool(_DATA_PATH.search(url))
    # Fix 2: files the paper names itself (data statement, captions, README) come first among tables.
    # Then tables whose header row names a pathogen measurement with an individual or time column
    # (scan_headers, no model call); among those, larger tables first: a per-arm subset is smaller
    # than the table it was cut from (Wongnak: 548 vs 1,164 patients).
    return (source['format'] not in TABULAR | {'table'}, not source.get('paper_named'),
            not source.get('kinetic_header'), ancillary, bool(_SI_FIGURE.search(name)),
            not (supplement or data_folder), -len(_DATA_NAME.findall(name)), -source.get('table_bytes', 0), name)


# Fix 3: inside repositories, data folders hold observations; code, results and figure folders do not.
_DATA_PATH = re.compile(r'(?i)/(?:[\w-]*[_-])?(?:data|raw|rawdata|input|inputs)/|/data[_-]?inference/')
_OUTPUT_PATH = re.compile(r'(?i)/(?:results?|outputs?|figures?|figs?|plots?|code|scripts?|src|models?|fits?|'
                          r'simulations?|posteriors?)/')


def mark_paper_named(sources, paper_text):
    """Flag sources whose original filename appears in the paper text (e.g. 'trajectories.csv' in the data
    availability statement); they are previewed first."""
    text = (paper_text or '').casefold()
    for source in sources:
        name = _STORED_PREFIX.sub('', str(source.get('file') or '').rsplit('/', 1)[-1]).casefold()
        stem = name.rsplit('.', 1)[0]
        # The full name, or a distinctive stem: plain words ('symptoms', 'combined') are not file references.
        distinctive = len(stem) >= 8 and bool(re.search(r'[_\-\d]', stem))
        if name and (name in text or (distinctive and stem in text)):
            source['paper_named'] = True
    return sources


PREVIEW_COLUMNS = 20
# Headers that name a pathogen measurement; on wide-header tables these must stay visible.
_MEASUREMENT_HEADER = re.compile(
    r'(?i)\bct\b|_ct\b|\bct_|\bcq\b|cycle.?threshold|viral.?load|\bvl\b|log10|cop(?:y|ies)|titr?e|titer|'
    r'\bpfu\b|\bffu\b|tcid|\brna\b|q?pcr|genome|shedding|antigen')
# Individual and time headers past the cut must stay visible too (eLife 81849: PersonID was column 35).
_ID_HEADER = re.compile(r'(?i)(?:^|_|\b)(?:person|participant|patient|subject|animal|individual|case)?_?id\b'
                        r'|(?:^|_|\b)(?:person|participant|patient|subject|animal|individual)(?:$|_|\b)')
_TIME_HEADER = re.compile(r'(?i)(?:^|_|\b)(?:day|days|time|dpi|hpi|dpos|visit|timepoint|since)(?:$|_|\b)')


def preview_columns(header, limit=PREVIEW_COLUMNS):
    """Indices of the columns whose values a model sees: all of them up to `limit`, otherwise the
    measurement-like headers plus the leading (usually ID/time) columns, in table order.

    Wongnak 2024's 31-column table had log10_viral_load at column 28; cutting at 20 hid it, the
    mapping left the value column empty and the paper's own public data never verified."""
    if len(header) <= limit:
        return list(range(len(header)))
    def matching(pattern, n):
        return [j for j, h in enumerate(header) if pattern.search(str(h or ''))][:n]
    chosen = []
    for j in matching(_MEASUREMENT_HEADER, limit // 2) + matching(_ID_HEADER, 3) + matching(_TIME_HEADER, 3):
        if j not in chosen:
            chosen.append(j)
    chosen += [j for j in range(len(header)) if j not in chosen][:limit - len(chosen)]
    return sorted(chosen)


MAX_HEADER_SCAN = 150             # tables whose header row is read before ranking
MAX_HEADER_SCAN_BYTES = 50_000_000


def kinetic_header(header):
    """A header row naming a pathogen measurement plus an individual or time column."""
    cells = [str(h or '') for h in header]
    return (any(_MEASUREMENT_HEADER.search(h) for h in cells)
            and any(_ID_HEADER.search(h) or _TIME_HEADER.search(h) for h in cells))


def scan_headers(box, sources):
    """Read the header row of each downloaded CSV/TSV/XLSX (local, no model call, no preview budget)
    and flag tables that look like individual pathogen kinetics, with their size, for _priority."""
    import os
    scanned = 0
    for source in sources:
        if scanned >= MAX_HEADER_SCAN:
            break
        if not source.get('file') or source.get('format') not in {'.csv', '.tsv', '.xlsx'} or source.get('sheet'):
            continue
        scanned += 1
        try:
            result = box._t_peek_table(source['url'], source['file'])
        except Exception:
            continue
        if not isinstance(result, dict) or result.get('error'):
            continue
        path = result.get('local_path')
        try:
            size = os.path.getsize(path) if path else 0
        except OSError:
            size = 0
        if size > MAX_HEADER_SCAN_BYTES:
            continue
        _, header = table_header(result.get('head') or [])
        source['kinetic_header'] = kinetic_header(header)
        source['table_bytes'] = size
    return sources


def _preview_prompt(source):
    result = {k: v for k, v in source.items() if k != 'head'}
    head = source.get('head') or []
    _, header = table_header(head)
    keep = preview_columns(header)
    result['head'] = [[str('' if row[j] is None else row[j])[:80] for j in keep if j < len(row)] for row in head[:4]]
    if len(keep) < len(header):
        result['all_columns'] = header
        result['note'] = (f'values shown for {len(keep)} of {len(header)} columns (measurement-like headers first); '
                          'all_columns lists every header you may map')
    return result


def _source_identity(source):
    return source.get('sha256') or (source.get('url'), source.get('file'), source.get('section'), source.get('table'), source.get('figure'))


def _recovery_priority(source):
    name = (source.get('file', '') + ' ' + (source.get('sheet') or '')).lower()
    return (-source.get('sheet_score', 0),
            not bool(re.search(r'viral|load|qpcr|pcr|kinetic|titre|titer|dictionary|readme|metadata', name)), _priority(source))


_PATHOGEN = re.compile(r'(?i)vir(al|us)|\brna\b|q?pcr|\bct\b|\bcq\b|titer|titre|tcid|pfu|ffu|copies|genome|'
                       r'load|shedding|antigen|parasit|cfu|bacter')
_OTHER = re.compile(r'(?i)antibod|serolog|\big[gam]\b|\bhai\b|neutrali|s/p ratio|temperature|weight|yield|'
                    r'score|symptom|cytokine|cell count|differentially expressed|\bdegs?\b|gene expression|'
                    r'transcript|rna-?seq')
_FIGURE_NAME = re.compile(r'(?i)\b(?:extended\s*data\s*)?fig(?:ure)?[\s._-]*(s?\d+)\s*([a-z])?\b')
EXTRA_PREVIEWS_PER = 100   # one extra preview per this many downloaded tables
MAX_EXTRA_PREVIEWS = 4
SMALL_REPO_SLACK = 4       # open every table when at most this many exceed the preview budget
MAX_SIBLINGS = 12          # extra verified files from the sibling sweep (they share their template's review)
MAX_SIBLING_SCAN = 80      # headers read (locally, no model) while looking for siblings


def figure_caption(paper, name):
    """The paper's caption for the figure a sheet or file is named after ('Figure 1B', 'Fig_4b'), or ''.

    Source-data sheets often hold only a time column and participant IDs; the caption says what
    the values are (e.g. viremia by RT-PCR), which the sheet itself does not."""
    match = _FIGURE_NAME.search(name or '')
    if not match:
        return ''
    number = match.group(1)
    found = re.search(r'(?im)^[#*\s]*(?:extended\s+data\s+)?fig(?:ure)?\.?\s*' + re.escape(number) + r'\b[^\n]*',
                      paper.get('text', ''))
    return ' '.join(found.group(0).replace('**', '').strip('#* ').split())[:400] if found else ''
MAX_SHEET_SCAN = 40


def rank_sheets(box, source, sheets, current):
    """Other sheets of a workbook, most likely pathogen-measurement sheets first.

    Scores each sheet's name and first rows (titles, headers); reading them is local and
    makes no model call, so this does not spend the preview budget."""
    scores = {}
    for name in [s for s in sheets if s != current][:MAX_SHEET_SCAN]:
        try:
            head = box._t_peek_table(source['url'], source['file'], sheet=name).get('head') or []
        except Exception:
            head = []
        text = name + ' ' + ' '.join(str(c) for row in head[:3] for c in row if c)
        scores[name] = len(_PATHOGEN.findall(text)) - len(_OTHER.findall(text))
    return sorted(scores, key=lambda s: -scores[s]), scores


def inspect_data(state, ctx):
    from copy import deepcopy
    from .steps import _paper, _done
    prior = state.get('inspection') or {}
    recovering = bool(prior) and state['replans'] > prior.get('last_replan', 0)
    if prior and not recovering:
        return _done('inspect_data', 'reuse completed bounded inspection')
    paper = _paper(state['paper_id'], ctx)
    attempt = f"inspect-r{state['replans']}" if recovering else 'inspect'
    box = ToolBox(paper, 'locator', attempt, backend=getattr(ctx, 'tool_backend', None),
                  ctx=ctx, tier=state.get('tier', 'small'))
    catalog = prior['catalog'] if recovering else box.call('list_data_sources', {})['result']
    inventory, previews = deepcopy(prior.get('inventory', [])), deepcopy(prior.get('previews', []))
    start = len(previews)
    budget = min(2, max(0, ctx.cfg.max_followup_previews - prior.get('followup_previews', 0))) if recovering else ctx.cfg.max_inspection_previews
    if not recovering:
        tables = sum(1 for x in catalog.get('sources', []) if x.get('format') in TABULAR)
        budget += min(MAX_EXTRA_PREVIEWS, tables // EXTRA_PREVIEWS_PER)   # very large repositories
    representatives, seen = [], set()
    for source in catalog.get('sources', []):
        identity = _source_identity(source)
        if identity in seen:
            if not recovering:inventory.append({**source, 'status': 'duplicate'})
        else:
            representatives.append(dict(source));seen.add(identity)
    if not recovering:
        # A few tables over budget (Eales 2025: 7 tables, budget 6, Caserta_Fig2b never opened): open them all.
        tabular = sum(1 for x in representatives if x.get('format') in TABULAR)
        if budget < tabular <= budget + SMALL_REPO_SLACK:
            budget = tabular
    queue = []
    visited = {(_source_identity(x), x.get('sheet'), x.get('row_offset', 0)) for x in previews}
    for source in representatives:
        old = [x for x in previews if _source_identity(x) == _source_identity(source)]
        if recovering and old:
            sheets = old[0].get('sheets', [])
            scores = old[0].get('sheet_scores', {})
            queue += [{**source, 'sheet': sheet, 'sheet_score': scores.get(sheet, 0)} for sheet in sheets
                      if (_source_identity(source), sheet, 0) not in visited]
            # Retry an inconclusive sampled trajectory with a new bounded row window.
            ids = {x['source_id'] for x in old}
            if any(e.get('source_id') in ids and 'repeated' in str(e.get('reason', ''))
                   for e in prior.get('mapping_errors', []) if isinstance(e, dict)):
                for sample in old:
                    if sample.get('file'):
                        queue.append({**source, 'sheet': sample.get('sheet'), 'row_offset': sample.get('row_offset', 0)+11})
        elif not recovering or not old:
            queue.append(source)
    mark_paper_named(queue, paper.get('text', ''))
    if not recovering:
        scan_headers(box, queue)
    queue.sort(key=_recovery_priority if recovering else _priority)
    while queue:
        source = queue.pop(0)
        if source['format'] not in PREVIEWABLE:
            if not recovering:inventory.append({**source, 'status': 'unsupported_format'})
            continue
        key = (_source_identity(source), source.get('sheet'), source.get('row_offset', 0))
        if key in visited:continue
        if len(previews)-start >= budget:
            if not recovering:inventory.append({**source, 'status': 'budget_limited'})
            continue
        if source.get('file'):
            args = {'url': source['url'], 'file': source['file']}
            args.update({k: source[k] for k in ('sheet', 'row_offset') if source.get(k)})
            result = box.call('peek_table', args)['result']
            sheet, sheets = result.get('sheet'), result.get('sheets', [])
            key = (_source_identity(source), sheet, source.get('row_offset', 0))
            if key in visited:continue
            sid = source['source_id']
            if source.get('sheet') is not None:sid += f"-sheet-{sheets.index(sheet)}" if sheet in sheets else '-sheet-unknown'
            if source.get('row_offset'):sid += f"-rows-{source['row_offset']}"
            preview = {**source, 'source_id': sid, 'sheet': sheet, 'sheets': sheets,
                       'row_offset': source.get('row_offset', 0), 'head': result.get('head', []), 'error': result.get('error')}
            if not recovering and source.get('sheet') is None and len(sheets) > 1:
                ranked, scores = rank_sheets(box, source, sheets, sheet)
                preview['sheet_scores'] = scores
                # Sheets that look like other measurements (antibodies, gene expression) are not queued.
                queue[:0] = [{**source, 'sheet': x, 'sheet_score': scores[x]} for x in ranked if scores[x] >= 0][:2]
            status = 'inaccessible' if preview['error'] else 'previewed'
        elif source['format'] == 'table':
            result = inspect_source(box, section=source['section'], table=source['table'], relevance_quote=source['relevance_quote'])
            preview = {**source, 'head': result.get('preview', []), 'error': result.get('reason')}
            status = 'previewed' if preview['head'] else 'unpreviewable'
        else:
            preview = {**source, 'head': [], 'error': None};status = 'caption_only'
        visited.add(key);previews.append(preview)
        inventory = [entry for entry in inventory if not (entry['source_id'] == preview['source_id'] and entry['status'] == 'budget_limited')]
        inventory.append({k: v for k, v in {**preview, 'status': status}.items() if k != 'head'})
    usable = {s['source_id']: s for s in previews[start:] if s.get('head') or s['format'] == 'figure'}
    errors, verified, decisions, unread = [], [], [], {}
    if usable:
        columns = sorted({cell for source in usable.values() for cell in table_header(source.get('head') or [])[1] if cell})
        schema = {'type': 'object', 'properties': {'mappings': {'type': 'array', 'maxItems': budget,
            'items': {'type': 'object', 'properties': {
                'source_id': {'enum': list(usable)}, 'relevance': {'enum': ['individual_kinetics', 'other', 'uncertain']},
                **{k: {'enum': [''] + columns + ([WIDE] if k != 'time_column' else [])}
                   for k in ('id_column', 'time_column', 'value_column')},
                'reason': {'type': 'string', 'maxLength': 240}},
                'required': ['source_id', 'relevance', 'id_column', 'time_column', 'value_column', 'reason'],
                'additionalProperties': False}}}, 'required': ['mappings']}
        for s in usable.values():
            caption = figure_caption(paper, (s.get('sheet') or '') + ' ' + (s.get('file') or '').rsplit('/', 1)[-1])
            if caption:
                s['figure_caption'] = caption
        user = f"Paper: {paper['meta']['title']}\nSOURCES:\n" + json.dumps([_preview_prompt(s) for s in usable.values()])
        for attempt in range(ctx.cfg.max_mapping_attempts):
            out = ctx.llm.complete('locator.map_sources', paper['id'],
                'Select relevant individual-level pathogen kinetics sources from the actual previews. '
                'A figure_caption, when present, is the paper\'s caption for the figure the sheet holds data for: use '
                'it to tell what the values measure (a sheet of participant columns may hold viremia by RT-PCR). '
                'Use only supplied source IDs and exact headers. Map the individual identifier, time and pathogen '
                'measurement columns. Calibration/assay-storage experiments, model code, aggregate data and pooled host samples '
                'are not individual-host kinetics. Pooled vector surveillance is in scope: a mosquito/tick pool table '
                'with a trap or site identifier, a collection date and a pathogen measurement (Ct, positive pools) is '
                'individual_kinetics with the trap/site as id_column. Do not infer clinical day 0 from storage time. '
                'A calendar-date time column (one date per sample) does not make a source irrelevant: map it as '
                'time_column (prefer the sampling date over a per-individual constant such as days in milk at '
                'diagnosis); days are aligned later to an event-date column or the first sample. '
                'Use other or uncertain when appropriate. For figures use empty column names. '
                f'When each column holds one individual (wide table), set id_column and value_column to "{WIDE}" '
                'and time_column to the time header.' + prompts.FIELD_GUIDE,
                user + ('\nPrevious mapping errors: ' + json.dumps(errors) if attempt else ''), schema, tier=state.get('tier', 'small'))
            decisions.extend(out.get('mappings', []))
            new_errors = []
            for mapping in out.get('mappings', []):
                source = usable.get(mapping.get('source_id'))
                if source is None:
                    new_errors.append('unknown source_id; choose only a supplied source')
                    continue
                entries = [e for e in inventory if e['source_id'] == source['source_id']]
                relevance, reason = mapping.get('relevance'), mapping.get('reason')
                if relevance == 'other' and source['source_id'] in unread:
                    # Chosen as kinetics earlier but failed the deterministic check: a retry that gives up is
                    # not evidence of irrelevance (Waickman 2024 lost its source data this way). Keep it open.
                    relevance = 'uncertain'
                    failure = unread[source['source_id']]['result'].get('reason', '')
                    reason = f'selected as individual kinetics, then not verified: {failure}; retry said: {reason}'[:400]
                    # Still a candidate for record_unread_layout below when the failure was the layout.
                    new_errors.append({'source_id': source['source_id'], 'reason': failure})
                for entry in entries:
                    entry.update(relevance=relevance, reason=reason,
                                 status='irrelevant' if relevance == 'other' else 'uncertain')
                if relevance != 'individual_kinetics':
                    continue
                args = {k: source[k] for k in ('url', 'file', 'section', 'table', 'figure', 'relevance_quote', 'sheet', 'row_offset') if source.get(k)}
                args.update({k: mapping.get(k, '') for k in ('id_column', 'time_column', 'value_column')})
                call = box.call('verify_data_access', args)
                for entry in entries:
                    entry['status'] = call['result'].get('status', 'unverified')
                    entry['reason'] = call['result'].get('reason', mapping.get('reason'))
                if call['result'].get('status') in {'verified', 'source_verified'}:
                    verified.append(call)
                else:
                    new_errors.append({'source_id': source['source_id'], 'reason': call['result'].get('reason', call['result'].get('error'))})
                    unread[source['source_id']] = call
            errors = new_errors
            if verified or not errors:
                break
        if not verified:
            verified += [record_unread_layout(box, call) for sid, call in unread.items()
                         if sid in {e['source_id'] for e in errors if isinstance(e, dict)} and unread_layout(call['result'])]
        elif not recovering:
            verified += sweep_siblings(box, representatives, previews, inventory, verified)
    status = ('budget_limited' if any(s['status'] == 'budget_limited' for s in inventory) else
              'blocked' if catalog.get('error') else 'complete')
    # A verified source shows repeated individual measurements: correct an excluding granularity here,
    # before reconciliation and source review skip the paper as excluded (the verifier keeps a backstop).
    from .steps import granularity_from_verified_source
    corrected = granularity_from_verified_source(state.get('facts') or {}, (state.get('tool_log') or []) + box.calls)
    note = (f"; granularity=individual_longitudinal from verified source "
            f"{corrected['granularity']['evidence'][0]['tool_call_id']} "
            f"(reader said {state['facts']['granularity']['value']})" if corrected else '')
    return {**({'facts': corrected} if corrected else {}),
            'inspection': {'status': status, 'inventory': inventory, 'previews': previews,
                           'mapping_errors': prior.get('mapping_errors', []) + errors, 'mapping_decisions': prior.get('mapping_decisions', []) + decisions,
                           'catalog': catalog, 'last_replan': state['replans'], 'last_new_previews': len(previews)-start,
                           'followup_previews': prior.get('followup_previews', 0) + (len(previews)-start if recovering else 0),
                           'recovery_attempts': prior.get('recovery_attempts', []) + ([{'replan': state['replans'], 'fields': state.get('missing_fields', []), 'new_previews': len(previews)-start}] if recovering else []),
                           'acquisition_status': catalog.get('status'),
                           'source_errors': catalog.get('source_errors', []) + ([catalog['error']] if catalog.get('error') else []),
                           'verified_sources': prior.get('verified_sources', 0) + len(verified)},
            'tool_log': box.calls,
            **_done('inspect_data', f'{len(previews)} previews; {len(verified)} verified sources; {status}{note}')}


def _value_match(value, header):
    """The verified measurement header in a sibling: the same name, or one that contains it
    ('Viral Load N1 (copies/mL)' -> 'Adjusted Viral Load N1 (copies/mL)')."""
    if value in header:
        return value
    key = value.strip().lower()
    hits = [h for h in header if key and key in h.strip().lower()]
    return hits[0] if len(hits) == 1 else None


def sweep_siblings(box, representatives, previews, inventory, verified):
    """Verified calls for downloaded tables that share a verified long table's columns.

    Inspection stops at the first verified source, but a repository often splits one cohort's
    measurements across files with the same layout (Savela 2022 on CaltechDATA: Fig_2A..2G and SI_Fig_4*
    all have Participant / Days Post-Enrollment / viral-load columns; OPKC ingested Fig 2A and SI Fig 4G).
    Headers are read locally and checked by code with the verified mapping: no model call. Each sibling
    shares the source review of the verified call it copies (no extra Reader/Critic calls)."""
    from .data_access import table_header
    templates = []
    for call in verified:
        args, result = call.get('args') or {}, call.get('result') or {}
        cols = result.get('columns') or {}
        if result.get('layout') == 'wide' or not args.get('file') or result.get('status') != 'verified':
            continue
        ident = cols.get('individual_id') or args.get('id_column')
        time = cols.get('time') or args.get('time_column')
        value = cols.get('measurement') or args.get('value_column')
        if ident and time and value and (ident, time, value) not in [t[:3] for t in templates]:
            templates.append((ident, time, value, args['file'].rsplit('/', 1)[-1], call['id']))
    if not templates:
        return []
    opened = {_source_identity(p) for p in previews}
    found, scanned = [], 0
    # Files the paper names first (Savela: 'Fig. 2G' -> Fig_2G_data.xlsx), then by name for a stable order.
    for source in sorted(representatives, key=lambda s: (not s.get('paper_named'), s.get('file') or '')):
        if len(found) >= MAX_SIBLINGS or scanned >= MAX_SIBLING_SCAN:
            break
        if source.get('format') not in TABULAR or not source.get('file') or _source_identity(source) in opened:
            continue
        scanned += 1
        try:
            head = box._t_peek_table(source['url'], source['file']).get('head') or []
        except Exception:   # noqa: BLE001 -- an unreadable sibling is simply not swept
            continue
        header = table_header(head)[1]
        for ident, time, value, origin, template_id in templates:
            measure = _value_match(value, header)
            if ident not in header or time not in header or not measure:
                continue
            call = box.call('verify_data_access', {'url': source['url'], 'file': source['file'],
                                                    'id_column': ident, 'time_column': time, 'value_column': measure})
            if call['result'].get('status') == 'verified':
                call['sibling_of'] = template_id   # source review reuses the template's review
                found.append(call)
                note = {'status': 'verified', 'relevance': 'individual_kinetics', 'sibling_of': origin,
                        'reason': f'same individual/time columns as verified {origin} (checked by code)'}
                matched = [e for e in inventory if _source_identity(e) == _source_identity(source)]
                for entry in matched:
                    entry.update(note)
                if not matched:
                    inventory.append({**source, **note})
            break
    return found


# Structure-check failures that say the columns could not be mapped, not that the data are wrong.
# 'repeated measurements' failures are evidence against kinetics (Puhach 2022: one swab per person) and stay out.
_LAYOUT_FAILURE = re.compile(r'^(?:map individual_id, time and measurement|map the time column|'
                             r'individual, time and measurement must be distinct)')


def unread_layout(result):
    return (result.get('status') == 'unverified' and bool(result.get('location', {}).get('file'))
            and bool(_LAYOUT_FAILURE.match(str(result.get('reason') or ''))))


def record_unread_layout(box, call):
    """Record a downloaded public table the Locator judged to hold individual kinetics but whose layout the
    structure check cannot read (Halwe 2024 Fig 3C: one row per cow, one column per day; Caserta 2024
    Fig 1a: side-by-side sample-type blocks). It goes to source review like a figure location: if
    Reader/Critic find it relevant, the paper gets DE with a curator mapping task instead of R6 DME."""
    result = {**call['result'], 'status': 'source_verified', 'access': 'public', 'method_status': 'suggested',
              'verification_scope': 'source_only', 'layout_unresolved': True,
              'reason': 'individual-kinetics table found; its layout is not one the structure check reads ('
                        + str(call['result'].get('reason') or '') + ')'}
    entry = {'id': f"{box.agent}-{box.attempt}-{len(box.calls) + 1}", 'agent': box.agent,
             'tool': 'verify_data_access', 'args': {**call['args'], 'layout_unresolved': True}, 'result': result,
             'recorded_by': 'inspection', 'from_call': call['id']}
    box.calls.append(entry)
    return entry


def _evidence_text(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _evidence_text(item)
    elif isinstance(value, list):
        for item in value:
            yield from _evidence_text(item)


SHORT_QUOTE = 12   # same threshold as a paper quote (quote_in_paper)


def field_evidence_ok(items, paper, log):
    """Every item is an exact quote: of the paper, or of the tool result it cites.

    A quote from a tool result shorter than SHORT_QUOTE must equal one complete text value
    there (a header cell, mapped column or axis label): a single-letter column such as `t`
    is precise evidence, while the same letter inside a path or sentence proves nothing.
    Longer quotes may be any part of the result's text.
    """
    from .paper import normalize, quote_in_paper
    from .tools import valid_tool_ref
    if not items:
        return False
    for item in items:
        quote = item.get('quote', '')
        ref = item.get('tool_call_id')
        if ref:
            if not valid_tool_ref(ref, log) or not quote.strip():
                return False
            result = next(c['result'] for c in log if c['id'] == ref)
            wanted = normalize(quote)
            if len(quote.strip()) < SHORT_QUOTE:
                if not any(wanted == normalize(text) for text in _evidence_text(result)):
                    return False
            elif not any(wanted in normalize(text) for text in _evidence_text(result)):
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
    from .schema import NECESSARY_FIELDS, owner_schema
    from .rules import derive_label
    from .steps import _paper, _done, _fmt_tool
    paper = _paper(state['paper_id'], ctx)
    label = derive_label({k: v['value'] for k, v in state['facts'].items()}, state['necessary'], state.get('data_coverage'))[0]
    sources = [c for c in state['tool_log'] if c['tool'] == 'verify_data_access'
               and c['result'].get('status') in {'verified', 'source_verified'}]
    if label in {'NA', 'MO', 'DAI'} and not sources:
        return {'reconciliation': {'status': 'not_required', 'reason': 'scientific exclusion or KB relation; no verified data preview'},
                **_done('reconcile_fields', 'no verified preview to reconcile for this exclusion/KB case')}
    box = ToolBox(paper, 'reader', f"reconcile{state['replans']}" + ("-post" if state.get("debate_round") == 3 else ""), backend=getattr(ctx, 'tool_backend', None))
    context = box.call('read_required_context', {'fields': state.get('missing_fields', []), 'offset': state['replans']*4})
    log = state['tool_log'] + box.calls
    schema = deepcopy(owner_schema('reader'))
    item = {'type': 'object', 'properties': {'evidence_id': {'type': 'string'}},
            'required': ['evidence_id'], 'additionalProperties': False}
    schema['properties']['necessary_evidence'] = {'type': 'object', 'properties': {
        k: {'type': 'array', 'items': item} for k in NECESSARY_FIELDS}, 'required': NECESSARY_FIELDS}
    schema['required'].append('necessary_evidence')
    candidates = {k: [] for k in NECESSARY_FIELDS}
    for field, snippets in context['result']['snippets'].items():
        candidates[field] += [{'quote': hit['quote'][:240], 'tool_call_id': context['id']}
                              for hit in snippets[:3]]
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
        answer = (result.get('visual_inspection') or {}).get('answer') or {}
        if result.get('method_status') == 'visually_verified':
            # The figure inspector copied axis text from the image; it is grounded in the paper.
            for field, key in [('Biomarker', 'y_axis_label'), ('Units', 'y_axis_units'), ('TimeDays', 'x_axis_label')]:
                if str(answer.get(key) or '').strip():
                    candidates[field].insert(0, {'quote': answer[key], 'tool_call_id': source['id']})
        measurement = columns.get('measurement', '')
        if re.search(r'(?i)copies|/m[lL]|log10|Ct|Cq|PFU|TCID', measurement):
            candidates['Units'].insert(0, {'quote': measurement, 'tool_call_id': source['id']})
    choices = {field: [{**proof, 'evidence_id': f'{field}:{i}'}
                       for i, proof in enumerate(items[:4])] for field, items in candidates.items()}
    for field, options in choices.items():
        field_schema = schema['properties']['necessary_evidence']['properties'][field]
        if options:
            field_schema['items'] = deepcopy(item)
            field_schema['items']['properties']['evidence_id']['enum'] = [option['evidence_id'] for option in options]
        else:
            field_schema['maxItems'] = 0
    schema['properties']['missing_reasons'] = {'type': 'object', 'properties': {
        k: {'type': 'string', 'maxLength': 200} for k in NECESSARY_FIELDS}, 'required': NECESSARY_FIELDS}
    schema['required'].append('missing_reasons')
    evidence = [_fmt_tool(c, 1200) for c in sources]
    user = (f"Paper: {paper['meta']['title']} (DOI {paper['meta']['doi']})\n"
            + 'Current reader facts: ' + json.dumps({k: v for k, v in state['facts'].items() if v.get('owner') == 'reader'})
            + '\nFields previously unresolved: ' + json.dumps([k for k in NECESSARY_FIELDS if state['necessary'].get(k) == 'missing'])
            + '\nFIELD_EVIDENCE_CHOICES:\n' + json.dumps(choices)
            + '\nVerified source previews:\n' + '\n'.join(evidence)
            + f"\nPaper context [{context['id']}]:\n" + json.dumps(context['result'], ensure_ascii=False))
    out = ctx.llm.complete('reader.reconcile', paper['id'], prompts.FACT_GUIDE + prompts.FIELD_GUIDE + '\n'
        'Reconcile your eligibility facts and every required field using the paper AND verified previews. '
        'A file with calibration or sample-storage data is not necessarily clinical kinetics. '
        'Do not infer day 0 onset/exposure from an undefined day or enrollment header alone. '
        'Units may be established by a measured-biomarker column header; IDs/time may be in the file, '
        'while species/assay/pathogen may be in the paper. New clinical record collection is not secondary reuse. '
        'Keep missing when uncertain. For every supported field select evidence_id values from that field in '
        'FIELD_EVIDENCE_CHOICES. The harness attaches original quotes and tool references. '
        'Do not generate quotes or tool IDs for necessary_evidence, or select IDs from another field. '
        'Exact text establishes provenance, not scientific sufficiency; select only evidence that supports the field. '
        'DOI is the source publication DOI, not StudyID. StudyID is encouraged, not essential. '
        'Biomarker names what is measured; BiomarkerQuantity is its numeric measurement. '
        'IndivSpecies is separate from IndivID. When the IndivID choice is the individual_id column of a '
        'verified table (including a trap/site column or the individual columns of a wide table), IndivID is '
        'present; no assignment plan is needed. IndivID may be assignable only if evidence shows '
        'how individuals can be reliably distinguished and identifier_assignments.IndivID explains the plan. '
        'Never assign identity from row order, pooled host samples, or invented patient linkage. '
        'For pooled vector surveillance the trap/site identifier is IndivID when each pool is linked to it. '
        'Use documented event-relative TimeDays, including first positive, enrollment or inoculation '
        'when explicitly defined; do not require symptom onset specifically. '
        'For every missing field explain the specific remaining gap in missing_reasons; '
        'explicitly reconsider supplied header evidence instead of repeating an earlier missing status. '
        'Missing reasons are empty for supported fields. '
        'Do not invent evidence, files, species, units or anchors. Keep quotes under 240 characters.',
        user, schema, tier=state.get('tier', 'small'))
    fields, evidence, rejected, why = {}, {}, [], {}
    assignments = validated_identifier_assignments(out.get('identifier_assignments', {}), paper, log)
    for field in NECESSARY_FIELDS:
        status = out.get('necessary', {}).get(field, 'missing')
        selected = out.get('necessary_evidence', {}).get(field, [])
        available = {item['evidence_id']: item for item in choices[field]}
        items = [{k: v for k, v in available[item['evidence_id']].items() if k != 'evidence_id'}
                 for item in selected if item.get('evidence_id') in available]
        unknown_ids = len(items) != len(selected)
        if unknown_ids:
            items = []
        if (status in {'present', 'derivable'} or field == 'IndivID' and status == 'assignable' and 'IndivID' in assignments) and field_mapping_ok(field, items, paper, log):
            fields[field], evidence[field] = status, items
        else:
            fields[field] = 'missing'
            if status != 'missing':
                rejected.append(field)
                why[field] = ('selected evidence IDs are not among this field\'s choices' if unknown_ids else
                              'no evidence selected' if not selected else
                              'assignable without a validated identifier-assignment plan' if status == 'assignable' else
                              f'status {status!r} is not accepted' if status not in {'present', 'derivable'} else
                              'selected evidence failed the exact-quote or tool-reference check')
    old_quotes = {hit['quote'] for c in state['tool_log'] if c['tool'] == 'read_required_context'
                  for hits in c['result'].get('snippets', {}).values() for hit in hits}
    new_hits = sum(hit['quote'] not in old_quotes for hits in context['result']['snippets'].values() for hit in hits)
    facts = {k: {**v, 'owner': 'reader'} for k, v in out.get('facts', {}).items()
             if k in {'in_domain', 'empirical', 'granularity'}}
    # Reconciliation must not restore an excluding granularity that a verified source contradicts.
    from .steps import granularity_from_verified_source
    facts.update(granularity_from_verified_source({**state.get('facts', {}), **facts}, state['tool_log'] + box.calls))
    return {'facts': facts if state.get('debate_round', 0) != 3 else {}, 'necessary': fields, 'necessary_evidence': evidence,
            'identifier_assignments': assignments,
            'reconciliation': {'status': 'complete', 'new_context_hits': new_hits, 'rejected_fields': rejected,
                               'missing_reasons': {k: ('Rejected: ' + why.get(k, 'evidence check failed') if k in rejected else
                                    out.get('missing_reasons', {}).get(k) or 'Field not established with valid evidence')
                                                   for k, v in fields.items() if v == 'missing'},
                               'context_tool_call_id': context['id'], 'source_tool_call_ids': [c['id'] for c in sources],
                               'evidence_choices': choices},
            'tool_log': box.calls, **_done('reconcile_fields',
                f"{sum(v != 'missing' for v in fields.values())}/{len(fields)} fields supported; rejected {rejected}")}
