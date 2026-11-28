"""Validated paper preparation, callable without a retrieval deciding agent."""
import copy
import hashlib
import json
import re
from html.parser import HTMLParser

from pathlib import Path

from agents.common import desk_layout

from .http import check_public_url

from . import retrieve, sources, validate, versions


def _cached(inbox, pid, row, doi, expected_version=None, expected_check=None):
    if row.get('doi') != doi or row.get('paper_id') != pid:
        raise ValueError('cached identifier mismatch')
    files = [(inbox / row[k]).resolve() for k in ('file', 'meta')]
    if any(not p.is_relative_to(inbox.resolve()) for p in files):
        raise ValueError('cached path escapes inbox')
    text = files[0].read_text(encoding='utf-8')
    meta = json.loads(files[1].read_text())
    if expected_version and meta.get('version') != expected_version:
        raise ValueError('cached preprint revision is no longer current')
    if expected_check and (meta.get('retrieval') or {}).get('version_check') != expected_check:
        raise ValueError('cached publication revision is no longer current')
    if any(meta.get(k) != row.get(k) for k in meta):
        raise ValueError('cached metadata differs from index')
    if meta.get('content_hash') != 'sha256:' + hashlib.sha256(text.encode()).hexdigest():
        raise ValueError('cached content hash mismatch')
    submission = meta.get('retrieval', {}).get('human_submission')
    if submission:
        source = (inbox/submission['source_pdf']).resolve()
        if (not source.is_relative_to(inbox.resolve()) or
                submission['source_hash'] != 'sha256:' + hashlib.sha256(source.read_bytes()).hexdigest()):
            raise ValueError('cached human PDF hash or path mismatch')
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


def _prepare_exact(deps, doi=None, url=None, expected_version=None, expected_check=None):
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
            _cached(inbox, pid, index[pid], doi, expected_version, expected_check)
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


def _prepare_online(deps, doi=None, url=None):
    """Resolve verified newer versions, then validate the actual paper retrieved."""
    requested = sources.normalize_doi(doi) or (_publisher_doi(deps.http, url) if url else '')
    if not re.fullmatch(r'10\.\d{4,9}/\S+', requested or ''):
        raise ValueError('a valid DOI is required; URL-only input needs article DOI metadata')
    current, seen, steps, checks = requested, {requested}, [], []
    for _ in range(4):
        try:
            check = versions.resolve_current(deps.http, current)
        except Exception as exc:
            check = None
            checks.append({'requested_doi':current, 'status':'lookup_failed',
                           'error':f'{type(exc).__name__}: {exc}'})
        if check:
            checks.append(check)
        expected = (check.get('revision') if check and check.get('relation') == 'latest_preprint_revision'
                    and check.get('resolved_doi') == current else None)
        target = check.get('resolved_doi') if check and check.get('verified') else current
        if target == current:
            expected_check = check if check and check.get('provider') == 'elife' and check.get('verified') else None
            result = _prepare_exact(deps, current, url if current == requested else None, expected, expected_check)
            if not result.get('delivered') and 'wrong_version' in result.get('failure_types', []):
                hints = [a['source_url'] for a in result.get('attempts', []) if a.get('source_url')]
                try:
                    check = versions.resolve_current(deps.http, current, hints)
                    if check:
                        checks.append(check)
                        target = check.get('resolved_doi') if check.get('verified') else current
                except Exception as exc:
                    checks.append({'requested_doi':current, 'status':'lookup_failed',
                                   'error':f'{type(exc).__name__}: {exc}'})
            if target == current:
                result.setdefault('doi', current)
                result.update(requested_doi=requested, version_checks=checks)
                if steps:
                    proof = {'requested_doi':requested, 'resolved_doi':current, 'steps':steps}
                    result['version_resolution'] = proof
                if result.get('delivered') and (steps or check):
                    index = json.loads((Path(deps.inbox)/'papers.json').read_text())
                    row = index[result['paper_id']]
                    meta = json.loads((Path(deps.inbox)/row['meta']).read_text())
                    if steps:
                        meta['requested_doi'] = requested
                        meta['retrieval']['version_resolution'] = proof
                        meta['retrieval']['related_versions'] = list(dict.fromkeys(
                            meta['retrieval'].get('related_versions', []) +
                            [step['requested_doi'] for step in steps]))
                    if check and check.get('verified'):
                        meta['retrieval']['version_check'] = check
                    clean = copy.copy(deps)
                    clean.gold_labels = {}
                    retrieve._write(clean, result['paper_id'],
                        (Path(deps.inbox)/row['file']).read_text(), meta)
                return result
        if (not check or check.get('requested_doi') != current
                or not re.fullmatch(r'10\.\d{4,9}/\S+', target or '')):
            return {'doi':current, 'requested_doi':requested, 'delivered':False,
                    'reason':'invalid version-resolution relationship', 'version_checks':checks}
        if target in seen:
            return {'doi':current, 'requested_doi':requested, 'delivered':False,
                    'reason':'version-resolution cycle detected', 'version_checks':checks}
        steps.append(check)
        seen.add(target)
        current = target
    return {'doi':current, 'requested_doi':requested, 'delivered':False,
            'reason':'version-resolution limit reached', 'version_checks':checks}


def prepare_for_screening(deps, doi=None, url=None):
    """Prepare automatically, or leave a durable request for a human full-text PDF."""
    from .human_fulltext import request_pdf, ready_submission, request_path, _move_request
    requested = sources.normalize_doi(doi)
    if not requested and url:
        for path in (desk_layout.uploads_dir(deps.inbox)/'done').glob('*.json'):
            task = json.loads(path.read_text())
            if task.get('publisher_url') == url and task.get('status') == 'resolved':
                requested = task['requested_doi']
                break
    if requested:
        ready = ready_submission(deps, requested)
        if ready and (not url or ready.get('publisher_url') == url):
            return ready
    result = _prepare_online(deps, doi, url)
    if not result.get('delivered') and result.get('paper_id'):
        if url:
            result['publisher_url'] = url
        return request_pdf(deps, result)
    if result.get('delivered'):
        path = request_path(deps.inbox, result.get('requested_doi') or result['doi'])
        if path.exists():
            task = json.loads(path.read_text())
            task.update(status='resolved', prepared=result, updated_at=retrieve._now())
            _move_request(deps.inbox, desk_layout.paper_id_for(task['requested_doi']), task)
    return result
