"""Candidate lookup against a declared target-KB snapshot, never reference labels."""
import csv
import hashlib
import io
import re
from pathlib import Path
from .paper import normalize


def _doi(value):
    """Bare lower-case DOI: strips a doi.org URL and a 'doi:' / 'DOI ' label, which models
    often prepend to a kb_lookup query ('DOI 10.1101/...' otherwise matched nothing)."""
    value = re.sub(r'^https?://(?:dx\.)?doi\.org/', '', value.strip(), flags=re.I)
    value = re.sub(r'^doi(?:\s*:\s*|\s+)(?=10\.)', '', value, flags=re.I)
    return value.strip().lower()


HIT_FIELDS = ('study_id','doi','source_doi','title','cohort','cohort_aliases','collection_period',
              'source_dois','confirmed_source_dois','record_origin','dataset_id','data_scope','evidence')


def _split(value):
    return [part.strip() for part in re.split(r'[;|]', value or '') if part.strip()]


def _cohort_names(row):
    return [name for name in [row.get('cohort','')] + _split(row.get('cohort_aliases','')) if len(name.strip()) >= 3]


def _names_in(names, text):
    """Cohort names that occur in `text` as whole words. A short all-caps acronym (NBA, ATACCC) must
    match exactly, capitals included, so ordinary words are not read as cohort names."""
    found = []
    folded = f' {normalize(text)} '
    for name in names:
        name = name.strip()
        if re.fullmatch(r'[A-Z0-9-]{2,8}', name):
            hit = re.search(r'(?<![A-Za-z0-9])' + re.escape(name) + r'(?![A-Za-z0-9])', text)
        else:
            hit = re.search(r'(?<![0-9a-z])' + re.escape(normalize(name)) + r'(?![0-9a-z])', folded)
        if hit:
            found.append(name)
    return found


def _read(path):
    raw = Path(path).read_bytes()
    table = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not {'study_id','doi'}.issubset(table.fieldnames or []):
        raise ValueError('Target KB must have study_id and doi columns.')
    rows = list(table)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError('Malformed target-KB CSV rows.')
    return raw, rows


def lookup(path, query):
    """KB index entries for a DOI (its own entry, or a study whose source_dois list it: match_type
    'related') or for text (title/cohort/scope substring, or a named cohort: match_type 'cohort')."""
    if path is None:
        return {'status':'skipped', 'matches':[], 'reason':'no_kb_index_provided'}
    try:
        raw, rows = _read(path)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        return {'status':'unavailable', 'matches':[], 'reason':f'Target-KB snapshot unreadable: {exc}'}
    snapshot = hashlib.sha256(raw).hexdigest()
    q = _doi(query)
    doi = bool(re.fullmatch(r'10\.\d{4,9}/\S+', q))
    hits = []
    for i, row in enumerate(rows):
        identifiers = [_doi(row.get(k,'')) for k in ('doi','source_doi','dataset_id')]
        related = [_doi(d) for d in _split(row.get('source_dois',''))]
        exact = q in identifiers and bool(q)
        via_source = bool(q) and doi and not exact and q in related
        cohort = not doi and bool(_names_in(_cohort_names(row), query))
        candidate = not doi and not cohort and len(q) >= 3 and any(q in normalize(row.get(k,'')) for k in ('title','cohort','data_scope'))
        if exact or via_source or candidate or cohort:
            hit = {k:row.get(k,'') for k in HIT_FIELDS}
            for key in ('doi','source_doi'):hit[key] = _doi(hit[key])
            match_type = ('identifier' if exact else 'related' if via_source else 'cohort' if cohort else 'candidate')
            hit.update(record_id=f'{snapshot[:12]}:{i}', match_type=match_type)
            if via_source:
                hit['link_confirmed'] = q in [_doi(d) for d in _split(row.get('confirmed_source_dois',''))]
            hits.append(hit)
    return {'status':'available', 'snapshot_sha256':snapshot, 'query':query, 'matches':hits[:20],
            'truncated':len(hits)>20, 'record_count':len(rows)}


def cohort_mentions(path, text):
    """KB cohort names (cohort or alias) that `text` mentions, in index order, for follow-up lookups."""
    if path is None:
        return []
    try:
        _, rows = _read(path)
    except (OSError, UnicodeError, csv.Error, ValueError):
        return []
    found = []
    for row in rows:
        for name in _names_in(_cohort_names(row), text or ''):
            if name not in found:
                found.append(name)
    return found


def enabled(ctx):
    """Only an explicitly configured target enables duplicate assessment."""
    configured = getattr(ctx, 'kb_enabled', None)
    if configured is not None:return configured
    backend = getattr(ctx, 'tool_backend', None)
    return getattr(getattr(backend, 'tools', None), 'kb_index', None) is not None


def creation_coverage():
    return {'mode':'creation', 'status':'not_assessed', 'kb_check':'skipped',
            'reason':'no_kb_index_provided', 'verified':False, 'critic_confirmed':False,
            'additional_data':'unknown', 'matches':[], 'issues':[]}
