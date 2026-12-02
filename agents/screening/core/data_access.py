"""Source previews and deterministic access checks; extraction is a later stage."""
import csv
import io
import json
import re
from pathlib import PurePosixPath

from .paper import normalize


WIDE = '(each column is an individual)'
_VALUE = re.compile(r'^\s*[<>≤≥]?\s*-?\d')


def header_index(head):
    """Index of the header row, skipping leading title rows that have fewer than two filled cells."""
    for i, row in enumerate(head[:4]):
        if sum(1 for cell in row if str(cell or '').strip()) >= 2:
            return i
    return 0


def table_header(head):
    """(title text above the header, header cells) of a preview."""
    if not isinstance(head, list) or not head:
        return '', []
    i = header_index(head)
    title = ' '.join(str(c).strip() for row in head[:i] for c in row if str(c or '').strip())
    return title, [str(x or '').strip() for x in head[i]]


_ID_LIKE = re.compile(r'(?i)\d|#|\b(?:case|patient|participant|subject|volunteer|donor|animal|cow|ferret|macaque|'
                      r'mouse|pig|id|p\d|s\d|trap|site)\b')
_VARIABLE = re.compile(r'(?i)^(?:age|sex|gender|study|serotype|serology|code|doi|plt|platelets?|viremia|viraemia|ns1|'
                       r'titer|titre|ct|load|value|mean|median|sd|se|group|treatment|dose|weight|temperature|score|'
                       r'result|status|outcome|unit|units|date|time|day|days|hours?|notes?|comments?)\b')


def _looks_like_individual(name):
    """A wide-table column header that names one individual (Cow #4, Case 2, P01), not a variable."""
    name = name.strip()
    return (0 < len(name) <= 40 and not _VARIABLE.match(name) and bool(_ID_LIKE.search(name))
            and len(name.split()) <= 5)


def _mostly_individuals(header, time):
    """The wide-table test of _verify_wide: at least two and 80% of the non-time headers name individuals."""
    names = [h for h in header if h and h != time]
    return sum(_looks_like_individual(h) for h in names) >= max(2, len(names) * 0.8)


def _verify_wide(head, i, result, columns):
    """Wide layout: a time column plus one column per individual, values in the cells."""
    title, header = table_header(head)
    time = columns.get('time', '')
    if not time or time not in header:
        return {**result, 'reason': 'map the time column to an exact preview header for a wide table'}
    t = header.index(time)
    individuals = [(j, name) for j, name in enumerate(header) if name and j != t]
    if not individuals or sum(_looks_like_individual(n) for _, n in individuals) < max(2, len(individuals) * 0.8):
        return {**result, 'reason': 'wide layout needs one column per individual (e.g. "Cow #4", "Case 2", "P01"); '
                                    'these headers look like variables, so map a long table instead'}
    counts = {name: sum(1 for row in head[i + 1:] if len(row) > j and str(row[t] or '').strip()
                        and _VALUE.match(str(row[j] or ''))) for j, name in individuals}
    if not any(n >= 2 for n in counts.values()):
        return {**result, 'reason': 'wide preview does not show repeated numeric measurements for an individual column'}
    shown = ', '.join(name for _, name in individuals[:8]) + (' …' if len(individuals) > 8 else '')
    return {**result, 'status': 'verified', 'access': 'public', 'method_status': 'preview_verified',
            'layout': 'wide', 'columns': {'individual_id': f'{WIDE}: {shown}', 'time': time,
                                          'measurement': columns.get('measurement') if columns.get('measurement') not in ('', WIDE) else (title or 'cell values')}}


def verify_table(head, location, columns, method):
    """Verify mapped columns and repeated individual measurements in a small preview.

    Long tables map individual, time and measurement columns. Wide tables (one column per
    individual) set individual_id to WIDE and map only the time column. Title rows above
    the header are skipped.
    """
    if isinstance(head, str):
        head = list(csv.reader(io.StringIO(head)))
    result = {'status': 'unverified', 'location': location, 'preview': head,
              'extraction_method': method, 'method_status': 'suggested',
              'columns': columns, 'verification_scope': 'structure_only'}
    if not isinstance(head, list) or len(head) < 3:
        return {**result, 'reason': 'preview needs a header and repeated measurements'}
    i = header_index(head)
    if i:   # title rows above the header: record where the header really is, for extraction
        location = {**location, 'row_offset': int(location.get('row_offset') or 0) + i}
        result['location'] = location
    if set(columns) == {'individual_id', 'time', 'measurement'} and columns['individual_id'] == WIDE:
        return _verify_wide(head, i, result, columns)
    header = [str(x or '').strip() for x in head[i]]
    ident, time, value = (str(columns.get(k) or '').strip() for k in ('individual_id', 'time', 'measurement'))
    if (ident and value and ident in header and value in header and time in header
            and _looks_like_individual(ident) and _looks_like_individual(value)
            and (ident == value or _mostly_individuals(header, time))):
        # Individual-named headers mapped as id and value -- the same one, or two of them in a sheet whose
        # columns are nearly all individuals (Waickman 2024: id '301', value '302' in a Day x participant
        # sheet; not Savela 2022's long 'Participant' / 'Viral Load N1' table): one column per individual.
        return _verify_wide(head, i, result, {**columns, 'individual_id': WIDE, 'measurement': WIDE})
    if set(columns) != {'individual_id', 'time', 'measurement'} or any(
            not value or value not in header for value in columns.values()):
        return {**result, 'reason': 'map individual_id, time and measurement to exact preview headers '
                                    f'(or individual_id={WIDE!r} when each column is one individual)'}
    if re.fullmatch(r'(?i)(?:original|source)[_ ]study',columns['individual_id']):
        return {**result,'reason':'original/source study identifies a study, not an individual'}
    indices = {k: header.index(v) for k, v in columns.items()}
    if len(set(indices.values())) != 3:
        return {**result, 'reason': 'individual, time and measurement must be distinct columns'}
    seen = {}
    for row in head[i + 1:]:
        if len(row) <= max(indices.values()):
            continue
        ident, time, value = (row[indices[k]] for k in ('individual_id', 'time', 'measurement'))
        if ident in (None, '') or time in (None, '') or value in (None, ''):
            continue
        seen.setdefault(str(ident), set()).add(str(time))
    if not any(len(times) >= 2 for times in seen.values()):
        others = [h for j, h in enumerate(header) if h and j != indices['time'] and _looks_like_individual(h)]
        hint = (f'; headers such as {", ".join(others[:4])} look like one column per individual: set id_column '
                f'and value_column to {WIDE!r}' if _mostly_individuals(header, columns['time']) else '')
        return {**result, 'reason': 'preview does not demonstrate repeated measurements for an individual' + hint}
    return {**result, 'status': 'verified', 'access': 'public',
            'method_status': 'preview_verified'}


def _prefer_offset_time(head, columns):
    """A calendar-date time column is replaced by the table's own numeric 'since' offset column
    (agents.common.interpretation.offset_time_column); returns (columns, change or None)."""
    from agents.common.interpretation import offset_time_column
    if isinstance(head, str):
        head = list(csv.reader(io.StringIO(head)))
    if not isinstance(head, list) or len(head) < 3 or columns.get('individual_id') == WIDE:
        return columns, None
    i = header_index(head)
    header = [str(c) if c is not None else '' for c in head[i]]
    better = offset_time_column(columns, header, head[i + 1:], columns.get('individual_id'))
    if not better:
        return columns, None
    return {**columns, 'time': better[0]}, {'from': columns['time'], 'to': better[0], 'anchor': better[2]}


def inspect_source(box, url='', file='', section='', table='', figure='',
                   id_column='', time_column='', value_column='', relevance_quote='', sheet='', row_offset=0):
    columns = dict(individual_id=id_column, time=time_column, measurement=value_column)
    if file:
        if box.backend is None and url.rstrip('/') not in {
                u.rstrip('.,/') for u in re.findall(r'https?://[^\s)>\]]+', box.paper.get('text', ''))}:
            return {'status': 'unverified', 'reason': 'source is not linked to this paper'}
        preview = box._t_peek_table(url, file, **({'sheet': sheet} if sheet else {}), **({'row_offset': row_offset} if row_offset else {}))
        if preview.get('error'):
            return {'status': 'unverified', 'location': {'url': url, 'file': file},
                    'reason': preview['error'], 'method_status': 'suggested'}
        file = preview.get('file') or file   # the exact acquired path, when a shorter name was given
        suffix = PurePosixPath(file).suffix.lower()
        method = {'.xlsx': 'read_spreadsheet', '.rds': 'read_rds', '.json': 'read_json'}.get(suffix, 'read_csv')
        location = {'url': url, 'file': file}
        for key in ('sheet', 'local_path', 'sha256', 'row_offset'):
            if preview.get(key):
                location[key] = preview[key]
        columns, change = _prefer_offset_time(preview.get('head'), columns)
        result = verify_table(preview.get('head'), location, columns, method)
        if change:
            result['time_column_change'] = change
        if (result['status'] != 'verified' and 'repeated' in str(result.get('reason'))
                and preview.get('local_path')):   # long or wide ('repeated numeric measurements')
            # Rows are often sorted one per individual first: look for repeats in the whole file.
            from agents.common.tables import read_table_rows
            try:
                rows = read_table_rows(preview['local_path'], preview.get('sheet'))
            except (ValueError, OSError):
                rows = None
            full = verify_table(rows, location, columns, method) if rows else result
            if full['status'] == 'verified':
                result = {**full, 'preview': preview.get('head'), 'repeats_found_in': 'full_table'}
        return result
    marker = table or figure
    if not marker:
        return {'status': 'unverified', 'reason': 'nothing to verify: pass file= (an acquired CSV/TSV/XLSX/RDS '
                'table from list_data_sources) with id_column, time_column and value_column, or section with '
                'table= or figure= naming a caption in the paper; a repository URL alone cannot be verified'}
    body = figure_caption(box, section, marker)
    if body is None:
        return {'status': 'unverified', 'reason': 'named table/figure caption not found in the validated paper'}
    if not relevance_quote or len(relevance_quote) < 30 or normalize(relevance_quote) not in normalize(body):
        return {'status': 'unverified', 'reason': 'provide an exact source quote identifying the relevant data'}
    location = {'paper_id': box.paper['id'], 'section': section,
                'table' if table else 'figure': marker}
    if figure:
        # Caption access is not visual inspection of axes, scales or plotted points.
        caption_only = {'status': 'source_verified', 'access': 'public', 'location': location,
                        'preview': relevance_quote, 'extraction_method': 'digitize_figure',
                        'method_status': 'suggested', 'verification_scope': 'caption_only',
                        'reason': 'figure location found; visual confirmation of individual trajectories and axes required'}
        if getattr(box, 'ctx', None) is None:
            return caption_only
        from .figures import inspect
        visual = inspect(box.paper, box.ctx, figure, body, box.tier)
        if visual['status'] == 'verified':
            return {**caption_only, 'status': 'verified', 'location': {**location, 'page': visual['image']['page']},
                    'method_status': 'visually_verified', 'verification_scope': 'figure_image',
                    'reason': None, 'visual_inspection': visual}
        if visual['status'] == 'rejected':
            return {'status': 'unverified', 'location': location, 'visual_inspection': visual,
                    'reason': 'visual inspection: ' + '; '.join(visual['reasons'])}
        return {**caption_only, 'visual_inspection': visual,
                'reason': caption_only['reason'] + ' (visual check: ' + '; '.join(visual['reasons']) + ')'}
    lines = [line.strip() for line in body.splitlines() if '|' in line]
    rows = [[cell.strip() for cell in line.strip('|').split('|')] for line in lines
            if not all(c in '|:- \t' for c in line)]
    return verify_table(rows[:12], location, columns, 'parse_paper_table')


def figure_caption(box, section, marker):
    """Text of the named table/figure caption in the section, or None when it is not there."""
    body = next((v for k, v in box.paper['sections'].items() if normalize(k) == normalize(section)), '')
    match = re.search(r'(?im)^[#* \t]*' + re.escape(marker) + r'(?![\w])', body) if marker else None
    if not body or not match:
        return None
    rest = body[match.end():]
    boundary = re.search(r'(?im)^[#* \t]*(?:table|fig(?:ure)?\.?)\s+[sS]?\d+|^## ', rest)
    return body[match.start():match.end() + boundary.start()] if boundary else body[match.start():]


def assess_access(facts, tool_log, source_reviews=None):
    """Do not turn a filename or successful unrelated tool call into verified access."""
    source_reviews = source_reviews or {}
    access = facts.get('access', {})
    value = access.get('value', 'unknown')
    existence = facts.get('data_exists', {}).get('value')
    cited = {e.get('tool_call_id') for e in access.get('evidence', [])}
    checked = [e for e in tool_log if e.get('tool') == 'verify_data_access'
               and e.get('result', {}).get('status') == 'verified'
               and source_reviews.get(e['id'], {}).get('status') == 'relevant']
    sources = [{**e['result'], 'evidence_tool_call_id': e['id'], 'scientific_relevance': 'relevant',
                'source_review_id': source_reviews[e['id']]['representative_call_id'],
                'extraction_context': source_reviews[e['id']].get('extraction_context', {}),
                'extraction_readiness': source_reviews[e['id']].get('extraction_readiness',
                    {'status':'needs_mapping','issues':['Resolve source/cohort interpretation']})} for e in checked]
    figure_sources = [{**e['result'], 'evidence_tool_call_id': e['id'], 'scientific_relevance': 'relevant',
                       'source_review_id': source_reviews[e['id']]['representative_call_id'],
                       'extraction_context': source_reviews[e['id']].get('extraction_context', {}),
                       'extraction_readiness': ({'status':'needs_mapping','issues':['Map this table\'s layout (individual, time, '
                                                 'measurement) before extraction: ' + str(e['result'].get('reason') or '')]}
                                                if e['result'].get('layout_unresolved') else
                                                {'status':'needs_digitization','issues':['Retain complete source-backed digitized observations']})} for e in tool_log
                      if e.get('tool') == 'verify_data_access'
                      and e.get('result', {}).get('status') == 'source_verified'
                      and source_reviews.get(e['id'], {}).get('status') == 'relevant']
    issues = []
    result = {'access': value, 'status': 'unverified', 'sources': sources + figure_sources,
              'contact_basis': None, 'issues': issues}
    if (checked or figure_sources) and existence != 'yes':
        issues.append('a public data source was verified; reconcile uncertain or absent data existence')
    if value == 'public':
        if not any(e['evidence_tool_call_id'] in cited for e in sources + figure_sources):
            issues.append('public access requires a cited structural preview and supported Reader/Critic scientific relevance review')
        else:
            result['status'] = 'verified' if any(e['id'] in cited for e in checked) else 'source_verified'
    elif (checked or figure_sources) and value in ('on_request', 'unknown'):
        issues.append('verified public individual-level data contradict non-public access; recheck the source')
    elif existence == 'yes' and value in ('on_request', 'unknown'):
        entries = [e for e in tool_log if e['id'] in cited]
        explicit = any('request' in json.dumps(e.get('result', '')).lower() for e in entries)
        discovery = any(e.get('tool') == 'find_data_links' and not (
            isinstance(e.get('result'), dict) and e['result'].get('error')) for e in tool_log)
        # A declaration of public data is a lead to investigate, not proof of access.
        public_lead = any(re.search(
            r'\b(?:all|raw|source|participant.level)\s+data\b.{0,700}'
            r'\b(?:included|publicly|online|supplementary|supplemental|https?)\b'
            r'|\bsupplementary\s+table\b|\bsource\s+data.{0,100}\.(?:csv|tsv|xlsx)\b',
            json.dumps(e.get('result', '')).lower()) for e in entries)
        public_lead = public_lead or any(
            e.get('tool') == 'list_repo_files' and isinstance(e.get('result'), dict)
            and any(str(file).lower().endswith(('.csv', '.tsv', '.xlsx', '.rds', '.json', '.pdf'))
                    for file in e['result'].get('files', [])) for e in entries)
        public_lead = public_lead or any(
            isinstance(e.get('result'), dict) and any(
                'code' not in link.get('section', '').lower() and
                any(word in link.get('section', '').lower() for word in ('availability', 'data sharing', 'supplement'))
                for link in e['result'].get('links', []))
            for e in tool_log if e.get('tool') == 'find_data_links')
        if public_lead:
            issues.append('cited evidence describes public data; inspect that location before declaring contact required')
        elif not explicit and not discovery:
            issues.append('contact required needs an explicit request statement or a completed access search')
        else:
            result.update(access='on_request', status='contact_required',
                          contact_basis='explicit_author_statement' if explicit else 'no_public_route_established')
    return result
