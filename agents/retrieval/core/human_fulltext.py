"""Local human-supplied PDFs, with durable requests and validated handoffs."""
import copy
import hashlib
import json
import re
import shutil
import unicodedata
from pathlib import Path

from agents.common import desk_layout

from . import convert, retrieve, sources, validate


def request_path(inbox, doi):
    pid = desk_layout.paper_id_for(doi)
    return desk_layout.find_request(inbox, pid) or desk_layout.request_file(inbox, pid, 'awaiting_full_text')


def _save(path, task):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(task, indent=2) + '\n')
    temporary.replace(path)


def _move_request(inbox, paper_id, task):
    """Save the request where its status belongs (uploads/open or uploads/done) and drop the other copy."""
    path = desk_layout.request_file(inbox, paper_id, task['status'])
    _save(path, task)
    for status in ('awaiting_full_text', 'resolved'):
        other = desk_layout.request_file(inbox, paper_id, status)
        if other != path and other.exists():
            other.unlink()
    return path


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
    path = _move_request(deps.inbox, desk_layout.paper_id_for(requested), task)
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


_OCR_CONFUSABLE = str.maketrans({'l':'1', 'i':'1', '|':'1', 'o':'0'})


def _title_in(title, text):
    """Title on the page, tolerating scan errors that swap l/I/1 and O/0 (e.g. 'HlNl' for 'H1N1')."""
    title, text = _identity_text(title), _identity_text(text)
    return bool(title) and (title in text or title.translate(_OCR_CONFUSABLE) in text.translate(_OCR_CONFUSABLE))


MANUSCRIPT_BANNER = (r'NIH-PA Author Manuscript|HHS Public Access|Europe PMC Funders Group|'
                     r'PMC Canada Author Manuscript|Author manuscript; available in PMC|Accepted Manuscript')


def _fold(text):
    """Casefolded words without accents or punctuation, space-separated."""
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c)).casefold()
    return ' '.join(re.findall(r'[^\W_]+', text))


def _has_surname(text, surname):
    words = _fold(surname)
    return bool(words) and re.search(r'(?<!\w)' + re.escape(words) + r'(?!\w)', _fold(text)) is not None


def _first_author(deps, task):
    """First author's surname from the request, else OpenAlex (saved back into the request)."""
    if task.get('authors'):
        return task['authors'][0]
    try:
        record, _ = sources.openalex_work(deps.http, task['doi'])
    except Exception:
        return None
    if record and record.get('authors'):
        task['authors'] = record['authors']
        return record['authors'][0]
    return None


def _doi_pattern(doi):
    # A sentence-ending '.' is allowed ('doi:10.1086/650458.'); a longer DOI ('...458.2') is not.
    return r'(?<![\w.])' + r'\s*'.join(re.escape(c) for c in doi) + r'(?![\w/-]|\.[\w/-])'


def submit_pdf(deps, requested_doi, pdf_path, provided_by, version, extracted_from=None):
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
    if extracted_from:
        submission['extracted_from'] = extracted_from
    issues = []
    conv, fid, staging = None, None, None
    try:
        source = Path(pdf_path)
        if source.stat().st_size > 80_000_000:
            raise ValueError('PDF exceeds the 80 MB import limit')
        body = source.read_bytes()
        if not body.startswith(b'%PDF'):
            raise ValueError('supplied file is not a PDF')
        digest = hashlib.sha256(body).hexdigest()
        # Hash-named copy in staging; it moves into the paper's human/ folder only once accepted.
        snapshot = staging = _staging_dir(deps.inbox)/f'{digest}.pdf'
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_bytes(body)
        submission.update(source_hash='sha256:'+digest)
        import pymupdf
        with pymupdf.open(snapshot) as pdf:
            texts = [unicodedata.normalize('NFKC', page.get_text()) for page in pdf]
        first = '\n'.join(texts[:2])
        doi_pages = [i+1 for i, page in enumerate(texts) if re.search(_doi_pattern(doi), page, re.I)]
        if task['title'] == doi or not _title_in(task['title'], first):
            raise ValueError('requested paper title is not identifiable on the first two PDF pages')
        if doi_pages:
            submission.update(identity='doi_and_title', doi_pdf_pages=doi_pages)
        else:
            # Secondary identity for PDFs that never print a DOI (older papers, scans of reprints):
            # the title and the first author's surname must both be on the first two pages.
            author = _first_author(deps, task)
            if not author:
                raise ValueError('requested DOI is not identifiable in the PDF, and no first author is '
                                 'known to check instead (author lookup needs network: omit --offline)')
            # Normally on the first two pages; group-authored papers name people at the end.
            author_pages = [i+1 for i, page in enumerate(texts) if _has_surname(page, author)]
            if not author_pages:
                raise ValueError(f'requested DOI is not identifiable in the PDF, and first author '
                                 f'{author!r} is not in it')
            submission.update(identity='title_and_first_author', first_author=author,
                              first_author_pdf_pages=author_pages)
        if not is_preprint and re.search(r'(?:bioRxiv|medRxiv)\s+preprint|arXiv:\s*\d|not certified by peer review', first, re.I):
            raise ValueError('PDF identifies itself as a preprint rather than the requested journal version')
        if version == 'published' and re.search(MANUSCRIPT_BANNER, first, re.I):
            raise ValueError('PDF identifies itself as an author manuscript; declare version author_manuscript')
        conv = convert.pdf_to_markdown(snapshot, task['title'])
        issues, fid = validate.check_markdown(conv.markdown, conv.n_figures, task.get('reference_abstract'))
    except Exception as exc:
        issues.append(validate.Issue('HUMAN_PDF', 'error', f'{type(exc).__name__}: {exc}'))
    submission['validation_issues'] = [i.as_dict() for i in issues]
    task['last_submission'] = submission
    task['updated_at'] = retrieve._now()
    request_id = desk_layout.paper_id_for(requested)
    if validate.has_errors(issues):
        if staging and staging.exists():
            rejected = desk_layout.uploads_dir(deps.inbox)/'rejected'/f'{request_id}-{digest[:16]}.pdf'
            rejected.parent.mkdir(parents=True, exist_ok=True)
            staging.replace(rejected)
            submission['source_pdf'] = rejected.relative_to(Path(deps.inbox).parent).as_posix()
        path = _move_request(deps.inbox, request_id, task)
        return {'doi':doi, 'requested_doi':requested, 'delivered':False,
                'status':'awaiting_full_text', 'human_request_file':str(path),
                'reason':'supplied PDF failed validation', 'validation_issues':submission['validation_issues']}
    pid = retrieve.paper_id_for(doi)
    relative = desk_layout.human_pdf_rel(pid, digest, (extracted_from or {}).get('pdf_pages'))
    stored = Path(deps.inbox)/relative
    stored.parent.mkdir(parents=True, exist_ok=True)
    staging.replace(stored)
    submission['source_pdf'] = relative
    if submission.get('identity') == 'title_and_first_author':
        issues.append(validate.Issue('IDENTITY_NO_DOI', 'warning', 'DOI not printed in the PDF; identity '
                                     f"from title and first author {submission['first_author']!r}"))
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
    report['human_request_file'] = str(_move_request(deps.inbox, request_id, task))
    return report


def _staging_dir(inbox):
    return desk_layout.uploads_dir(inbox)/'.staging'


def _pending(inbox):
    pending = {}
    for path in sorted((desk_layout.uploads_dir(inbox)/'open').glob('*.json')):
        task = json.loads(path.read_text())
        if task.get('status') == 'awaiting_full_text':
            pending[task['requested_doi']] = task
    return pending


def filename_hint(pdf_path, pending):
    """The pending request a PDF's name points at (its paper id), if any."""
    return {desk_layout.paper_id_for(d): d for d in pending}.get(Path(pdf_path).stem)


def _page_number_tokens(text):
    words = text.split()
    return {int(w) for w in words[:8] + words[-3:] if w.isdigit() and len(w) <= 4}


def _chapter_range(deps, task, texts):
    """PDF pages (1-based, inclusive) of a book chapter, from its printed page range."""
    try:
        _, work = sources.openalex_work(deps.http, task['doi'])
    except Exception as exc:
        raise ValueError(f'chapter page range lookup failed ({type(exc).__name__}); omit --offline '
                         'or give --chapter-pages') from exc
    biblio = (work or {}).get('biblio') or {}
    first, last = biblio.get('first_page'), biblio.get('last_page')
    if not (str(first or '').isdigit() and str(last or '').isdigit()) or int(last) < int(first):
        raise ValueError('no printed page range is known for this chapter; give --chapter-pages')
    first, last = int(first), int(last)
    numbers = [_page_number_tokens(t) for t in texts]
    # The printed page numbers fix the offset between printed and PDF page numbers.
    candidates = {i + 1 - n for i, ns in enumerate(numbers) for n in ns}
    def support(offset):
        return sum(1 for printed in range(first, last + 1)
                   if 0 < printed + offset <= len(texts) and printed in numbers[printed + offset - 1])
    offset = max(candidates, key=support, default=None)
    span = last - first + 1
    if offset is None or support(offset) < max(3, span * 0.3):
        raise ValueError(f'printed pages {first}-{last} could not be located in the PDF; give --chapter-pages')
    start, end = first + offset, last + offset
    if start < 1 or end > len(texts):
        raise ValueError(f'printed pages {first}-{last} fall outside the PDF')
    return start, end, {'printed_pages':[first, last], 'page_number_support':f'{support(offset)}/{span}'}


def extract_chapter(deps, requested, pdf_path, pages=None):
    """Cut the requested chapter out of a whole-book PDF; the result still goes through submit_pdf.

    Returns (chapter_pdf_path, provenance). The chapter title must open the first extracted page.
    """
    import pymupdf
    task = json.loads(request_path(deps.inbox, requested).read_text())
    body = Path(pdf_path).read_bytes()
    with pymupdf.open(pdf_path) as book:
        texts = [unicodedata.normalize('NFKC', page.get_text()) for page in book]
        if pages:
            start, end = pages
            info = {'method':'manual_page_range'}
            if not 1 <= start <= end <= len(texts):
                raise ValueError(f'page range {start}-{end} is outside the {len(texts)}-page PDF')
        else:
            start, end, info = _chapter_range(deps, task, texts)
            info['method'] = 'printed_page_numbers'
        if not _title_in(task['title'], texts[start - 1]):
            raise ValueError(f'chapter title is not on PDF page {start}, the first page of the range')
        digest = hashlib.sha256(body).hexdigest()
        out = _staging_dir(deps.inbox)/f'{digest[:16]}_p{start}-{end}.pdf'
        out.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open() as chapter:
            chapter.insert_pdf(book, from_page=start - 1, to_page=end - 1)
            chapter.save(out)
    return out, {**info, 'source_filename':Path(pdf_path).name, 'source_hash':'sha256:'+digest,
                 'source_pages':len(texts), 'pdf_pages':[start, end]}


def match_pdf(pdf_path, pending):
    """Find which pending request a PDF answers.

    A paper-id filename (<paper_id>.pdf) is only a hint:
    it is accepted when the PDF carries that request's identity (title on the first two pages,
    plus the DOI in the text or, failing that, the first author). Otherwise (misnamed file)
    the PDF is matched to the one pending request whose identity it carries.
    Returns (requested_doi, how) or (None, reason).
    """
    pdf_path = Path(pdf_path)
    stem = pdf_path.stem
    try:
        import pymupdf
        with pymupdf.open(pdf_path) as pdf:
            pages = [page.get_text() for page in pdf]
        text = unicodedata.normalize('NFKC', '\n'.join(pages))
        front_raw = '\n'.join(pages[:2])
    except Exception as exc:
        return None, f'unreadable PDF ({type(exc).__name__}: {exc})'

    def found(requested):
        # Identity as submit_pdf checks it: DOI anywhere, title on the first two pages.
        # (A DOI alone also matches papers cited in the reference list.)
        task = pending[requested]
        if task.get('title') == task['doi'] or not _title_in(task.get('title') or '', front_raw):
            return False
        if any(re.search(_doi_pattern(d), text, re.I) for d in {task['doi'], requested}):
            return True
        # No printed DOI: title plus first author (checked again, with lookup, by submit_pdf).
        authors = task.get('authors') or []
        return not authors or _has_surname(text, authors[0])

    note = ''
    hint = {desk_layout.paper_id_for(d): d for d in pending}.get(stem)
    if hint and found(hint):
        return hint, 'filename'
    if hint:
        note = f'filename says {hint} but the PDF is not that paper'
    hits = sorted(d for d in pending if found(d))
    if len(hits) == 1:
        return hits[0], 'identity found in PDF' + (f' ({note})' if note else '')
    if hits:
        return None, 'PDF identifies several pending requests: ' + ', '.join(hits) + (f'; {note}' if note else '')
    titled = sorted(d for d in pending if pending[d].get('title') != pending[d]['doi']
                    and _title_in(pending[d].get('title') or '', front_raw))
    if titled:
        return None, ('title matches pending ' + ', '.join(titled) + ' but neither its DOI nor its '
                      'first author is in the PDF')
    return None, note or 'no pending request matches this PDF'


BOOK_MIN_PAGES = 40


def _keyed(mapping):
    return {(sources.normalize_doi(k) if k.lower().startswith('10.') else k): v
            for k, v in (mapping or {}).items()}


def submit_dir(deps, directory, provided_by, version, overrides=None, chapter_pages=None):
    """Submit every PDF in a folder to its matching pending request; each goes through submit_pdf.

    A whole-book PDF named for a chapter request has that chapter cut out first
    (chapter_pages {key: (start, end)} gives the PDF page range by hand).
    """
    overrides, chapter_pages = _keyed(overrides), _keyed(chapter_pages)
    pending = _pending(deps.inbox)
    results = []
    for pdf_path in sorted(Path(directory).glob('*.pdf')) + sorted(Path(directory).glob('*.PDF')):
        row = {'pdf': pdf_path.name}
        requested, how = match_pdf(pdf_path, pending)
        source, extracted = pdf_path, None
        if not requested and (hint := filename_hint(pdf_path, pending)):
            pages = (chapter_pages.get(pdf_path.name) or chapter_pages.get(pdf_path.stem)
                     or chapter_pages.get(hint))
            try:
                import pymupdf
                with pymupdf.open(pdf_path) as doc:
                    is_book = len(doc) >= BOOK_MIN_PAGES
                if pages or is_book:
                    source, extracted = extract_chapter(deps, hint, pdf_path, pages)
                    requested = hint
                    how += f"; chapter extracted from PDF pages {extracted['pdf_pages'][0]}-{extracted['pdf_pages'][1]}"
            except Exception as exc:
                how += f'; chapter extraction failed: {exc}'
        if not requested:
            results.append({**row, 'outcome': 'skipped', 'reason': how})
            continue
        chosen = overrides.get(pdf_path.name) or overrides.get(pdf_path.stem) or overrides.get(requested) or version
        row.update(requested_doi=requested, matched_by=how, version=chosen)
        if extracted:
            row['chapter'] = extracted
        try:
            report = submit_pdf(deps, requested, source, provided_by, chosen, extracted_from=extracted)
        except Exception as exc:
            results.append({**row, 'outcome': 'error', 'reason': f'{type(exc).__name__}: {exc}'})
            continue
        finally:
            if extracted:
                source.unlink(missing_ok=True)   # the staged cut-out; accepted or rejected, submit_pdf kept its own copy
        if report.get('delivered'):
            done = desk_layout.uploads_dir(deps.inbox)/'done'/f'{desk_layout.paper_id_for(requested)}.pdf'
            done.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(pdf_path, done)
            pending.pop(requested, None)
            results.append({**row, 'outcome': 'accepted', 'paper_id': report['paper_id']})
        else:
            results.append({**row, 'outcome': 'rejected', 'reason': report.get('reason'),
                            'validation_issues': report.get('validation_issues', [])})
    counts = {}
    for r in results:
        counts[r['outcome']] = counts.get(r['outcome'], 0) + 1
    return {'summary': counts, 'still_pending': len(pending), 'results': results}
