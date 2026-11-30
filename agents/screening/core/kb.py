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


def lookup(path, query):
    if path is None:
        return {'status':'skipped', 'matches':[], 'reason':'no_kb_index_provided'}
    try:
        raw = Path(path).read_bytes()
        table = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        if not {'study_id','doi'}.issubset(table.fieldnames or []):
            raise ValueError('Target KB must have study_id and doi columns.')
        rows = list(table)
        if any(None in row or any(v is None for v in row.values()) for row in rows):
            raise ValueError('Malformed target-KB CSV rows.')
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        return {'status':'unavailable', 'matches':[], 'reason':f'Target-KB snapshot unreadable: {exc}'}
    snapshot = hashlib.sha256(raw).hexdigest()
    q = _doi(query)
    doi = bool(re.fullmatch(r'10\.\d{4,9}/\S+', q))
    hits = []
    for i, row in enumerate(rows):
        identifiers = [_doi(row.get(k,'')) for k in ('doi','source_doi','dataset_id')]
        exact = q in identifiers and bool(q)
        candidate = not doi and len(q) >= 3 and any(q in normalize(row.get(k,'')) for k in ('title','cohort','data_scope'))
        if exact or candidate:
            hit = {k:row.get(k,'') for k in ('study_id','doi','source_doi','title','cohort','dataset_id','data_scope')}
            for key in ('doi','source_doi'):hit[key] = _doi(hit[key])
            hit.update(record_id=f'{snapshot[:12]}:{i}', match_type='identifier' if exact else 'candidate')
            hits.append(hit)
    return {'status':'available', 'snapshot_sha256':snapshot, 'query':query, 'matches':hits[:20],
            'truncated':len(hits)>20, 'record_count':len(rows)}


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
