"""Local human-supplied PDFs, with durable requests and validated handoffs."""
import copy
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from . import convert, retrieve, sources, validate


def request_path(inbox, doi):
    return Path(inbox) / 'full_text_requests' / (retrieve.paper_id_for(doi) + '.json')


def _save(path, task):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(task, indent=2) + '\n')
    temporary.replace(path)


def request_pdf(deps, report):
    requested = report.get('requested_doi') or report['doi']
    path = request_path(deps.inbox, requested)
    old = json.loads(path.read_text()) if path.exists() else {}
    if old and old.get('requested_doi') != requested:
        raise ValueError('full-text request filename conflicts with a different DOI')
    try:
        record = sources.epmc_by_doi(deps.http, report['doi']) or {}
    except Exception:
        record = {}
    task = {'requested_doi':requested, 'doi':report['doi'],
            'title':report.get('title') or record.get('title') or report['doi'],
            'status':'awaiting_full_text', 'created_at':old.get('created_at') or retrieve._now(),
            'updated_at':retrieve._now(), 'reason':report.get('reason', 'full text unavailable'),
            'failure_types':report.get('failure_types', []), 'attempts':report.get('attempts', []),
            'version_checks':report.get('version_checks', []),
            'reference_abstract':record.get('abstract', ''), 'authors':record.get('authors', []),
            'published_date':record.get('date') or '',
            'question':'Please provide this paper\'s full-text PDF, your name, and its version '
                       '(published, author_manuscript, or the requested preprint revision).'}
    if report.get('version_resolution'):
        task['version_resolution'] = report['version_resolution']
    if report.get('publisher_url'):
        task['publisher_url'] = report['publisher_url']
    if old.get('last_submission'):
        task['last_submission'] = old['last_submission']
    _save(path, task)
    return {**report, 'status':'awaiting_full_text', 'human_request_file':str(path),
            'human_question':task['question']}


def ready_submission(deps, requested):
    """Resume a previously validated human submission without network access."""
    path = request_path(deps.inbox, requested)
    if not path.exists():
        return None
    task = json.loads(path.read_text())
    if task.get('requested_doi') != requested or task.get('status') != 'resolved' or not task.get('prepared'):
        return None
    report = task['prepared']
    try:
        from .preparation import _cached
        index = json.loads((Path(deps.inbox)/'papers.json').read_text())
        row = index[report['paper_id']]
        if not row.get('retrieval', {}).get('human_submission'):
            return None
        _cached(Path(deps.inbox), report['paper_id'], row, task['doi'])
    except (OSError, ValueError, KeyError):
        return None
    return {**report, 'cached':True}


def _identity_text(text):
    return re.sub(r'[^\w]', '', unicodedata.normalize('NFKC', text).casefold())


def submit_pdf(deps, requested_doi, pdf_path, provided_by, version):
    """Human-only import: validate the supplied document before publishing any handoff."""
    requested = sources.normalize_doi(requested_doi)
    path = request_path(deps.inbox, requested)
    if not path.exists():
        raise ValueError('a pending full-text request is required before submitting a PDF')
    task = json.loads(path.read_text())
    if task.get('requested_doi') != requested or task.get('status') != 'awaiting_full_text':
        raise ValueError('no pending full-text request for this DOI')
    if not provided_by or not provided_by.strip():
        raise ValueError('provided_by is required')
    doi = task['doi']
    is_preprint = sources.is_rxiv(doi) or doi.startswith('10.48550/arxiv.')
    if ((is_preprint and not re.fullmatch(r'v[1-9]\d*', version)) or
            (not is_preprint and version not in {'published', 'author_manuscript'})):
        raise ValueError('version must identify the requested published paper, author manuscript or preprint revision')
    expected = next((c.get('revision') for c in reversed(task.get('version_checks', []))
                     if c.get('relation') == 'latest_preprint_revision'), None)
    if is_preprint and expected and version != expected:
        raise ValueError('supplied preprint revision does not match the requested current revision')
    submission = {'provided_by':provided_by.strip(), 'provided_at':retrieve._now(),
                  'declared_version':version, 'filename':Path(pdf_path).name}
    issues = []
    conv, fid = None, None
    try:
        source = Path(pdf_path)
        if source.stat().st_size > 80_000_000:
            raise ValueError('PDF exceeds the 80 MB import limit')
        body = source.read_bytes()
        if not body.startswith(b'%PDF'):
            raise ValueError('supplied file is not a PDF')
        digest = hashlib.sha256(body).hexdigest()
        relative = Path('human_submissions')/digest/'source.pdf'
        snapshot = Path(deps.inbox)/relative
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_bytes(body)
        submission.update(source_hash='sha256:'+digest, source_pdf=str(relative))
        import pymupdf
        with pymupdf.open(snapshot) as pdf:
            first = '\n'.join(pdf[i].get_text() for i in range(min(2, len(pdf))))
            doi_pattern = r'(?<![\w.])' + r'\s*'.join(re.escape(c) for c in doi) + r'(?![\w./-])'
            doi_pages = [i+1 for i in range(len(pdf)) if re.search(
                doi_pattern, unicodedata.normalize('NFKC', pdf[i].get_text()), re.I)]
        if not doi_pages:
            raise ValueError('requested DOI is not identifiable in the PDF')
        submission['doi_pdf_pages'] = doi_pages
        if (task['title'] == doi or _identity_text(task['title']) not in _identity_text(first)):
            raise ValueError('requested paper title is not identifiable on the first two PDF pages')
        if not is_preprint and re.search(r'(?:bioRxiv|medRxiv)\s+preprint|arXiv:\s*\d|not certified by peer review', first, re.I):
            raise ValueError('PDF identifies itself as a preprint rather than the requested journal version')
        conv = convert.pdf_to_markdown(snapshot, task['title'])
        issues, fid = validate.check_markdown(conv.markdown, conv.n_figures, task.get('reference_abstract'))
    except Exception as exc:
        issues.append(validate.Issue('HUMAN_PDF', 'error', f'{type(exc).__name__}: {exc}'))
    submission['validation_issues'] = [i.as_dict() for i in issues]
    task['last_submission'] = submission
    task['updated_at'] = retrieve._now()
    if validate.has_errors(issues):
        _save(path, task)
        return {'doi':doi, 'requested_doi':requested, 'delivered':False,
                'status':'awaiting_full_text', 'human_request_file':str(path),
                'reason':'supplied PDF failed validation', 'validation_issues':submission['validation_issues']}
    pid = retrieve.paper_id_for(doi)
    if version == 'author_manuscript':
        issues.append(validate.Issue('AUTHOR_MANUSCRIPT', 'warning', 'human supplied an author manuscript'))
    meta = {'paper_id':pid, 'doi':doi, 'title':task['title'], 'is_preprint':is_preprint,
            'version':version, 'paper_md':'paper.md', 'source_url':'urn:sha256:'+digest,
            'retrieved_at':submission['provided_at'],
            'content_hash':'sha256:'+hashlib.sha256(conv.markdown.encode()).hexdigest(),
            'supplement_urls':conv.supplements, 'authors':task['authors'],
            'published_date':task['published_date'],
            'retrieval':{'route':'human_pdf', 'fidelity':fid, 'warnings':[i.as_dict() for i in issues],
                         'human_submission':submission, 'reference_dois':conv.reference_dois}}
    report = {'doi':doi, 'requested_doi':requested, 'paper_id':pid, 'delivered':True,
              'route':'human_pdf', 'status':'prepared', 'cached':False,
              'fidelity':fid, 'human_request_file':str(path)}
    if task.get('publisher_url'):
        meta['publisher_url'] = task['publisher_url']
        report['publisher_url'] = task['publisher_url']
    if task.get('version_resolution'):
        meta['retrieval']['version_resolution'] = task['version_resolution']
        meta['requested_doi'] = requested
        report['version_resolution'] = task['version_resolution']
    if validate.check_meta(meta):
        raise ValueError('human PDF metadata failed validation')
    clean = copy.copy(deps)
    clean.gold_labels = {}
    retrieve._write(clean, pid, conv.markdown, meta)
    task.update(status='resolved', prepared=report)
    _save(path, task)
    return report
