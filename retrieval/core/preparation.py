"""Validated paper preparation, callable without a retrieval deciding agent."""
import copy
import hashlib
import json
import re
from html.parser import HTMLParser

from pathlib import Path

from .http import check_public_url

from . import retrieve, sources, validate


def _cached(inbox, pid, row, doi):
    if row.get('doi') != doi or row.get('paper_id') != pid:
        raise ValueError('cached identifier mismatch')
    files = [(inbox / row[k]).resolve() for k in ('file', 'meta')]
    if any(not p.is_relative_to(inbox.resolve()) for p in files):
        raise ValueError('cached path escapes inbox')
    text = files[0].read_text(encoding='utf-8')
    meta = json.loads(files[1].read_text())
    if any(meta.get(k) != row.get(k) for k in meta):
        raise ValueError('cached metadata differs from index')
    if meta.get('content_hash') != 'sha256:' + hashlib.sha256(text.encode()).hexdigest():
        raise ValueError('cached content hash mismatch')
    issues, _ = validate.check_markdown(text, 0)
    if validate.check_meta(meta) or validate.has_errors(issues):
        raise ValueError('cached handoff fails validation')


def _publisher_doi(http, url):
    check_public_url(url, resolve=False)
    status, ctype, body = http.get_public(url, max_bytes=8_000_000)
    if status != 200 or 'html' not in ctype.lower():
        raise ValueError(f'publisher page is not accessible HTML (HTTP {status})')
    dois = set()
    class Metadata(HTMLParser):
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            name = attrs.get('name', attrs.get('property', '')).lower()
            if tag == 'meta' and name in {'citation_doi', 'dc.identifier', 'dc.identifier.doi', 'prism.doi'}:
                value = sources.normalize_doi(attrs.get('content', ''))
                if re.fullmatch(r'10\.\d{4,9}/\S+', value):
                    dois.add(value)
    Metadata().feed(body.decode('utf-8', errors='replace'))
    if len(dois) > 1:
        raise ValueError('publisher page exposes conflicting article DOIs')
    return next(iter(dois), None)


def _save_publisher(deps, pid, url):
    index = json.loads((deps.inbox / 'papers.json').read_text())
    row = index[pid]
    meta = json.loads((deps.inbox / row['meta']).read_text())
    meta['publisher_url'] = url
    text = (deps.inbox / row['file']).read_text(encoding='utf-8')
    retrieve._write(deps, pid, text, meta)


def prepare_for_screening(deps, doi=None, url=None):
    doi = sources.normalize_doi(doi)
    if url:
        page_doi = _publisher_doi(deps.http, url)
        if doi and page_doi and doi != page_doi:
            raise ValueError('publisher DOI does not match supplied DOI')
        doi = doi or page_doi
    if not doi or not re.fullmatch(r'10\.\d{4,9}/\S+', doi):
        raise ValueError('a valid DOI is required; URL-only input needs article DOI metadata')
    # Evaluation labels must never be written to a new screening handoff.
    clean = copy.copy(deps)
    clean.gold_labels = {}
    pid = retrieve.paper_id_for(doi)
    inbox = Path(deps.inbox)
    path = inbox / 'papers.json'
    index = json.loads(path.read_text()) if path.exists() else {}
    if pid in index:
        try:
            _cached(inbox, pid, index[pid], doi)
        except (ValueError, OSError, KeyError):
            del index[pid]
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(index, indent=2) + '\n')
            temporary.replace(path)
        else:
            if url:
                _save_publisher(clean, pid, url)
            return {'doi':doi, 'paper_id':pid, 'delivered':True, 'cached':True}
    result = {**retrieve.retrieve(clean, doi, publisher_url=url), 'cached':False}
    if result.get('delivered') and url:
        _save_publisher(clean, pid, url)
    return result
