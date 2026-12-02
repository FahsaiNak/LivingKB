"""Shared desk/ folder-layout rules; every stage imports these instead of spelling out paths."""
import hashlib
import re
from pathlib import Path

REPORTS = 'reports'
PAPERS = 'opkc_papers.json'
SCREENING = 'screening.json'
PREPRINT_PREFIXES = ('10.1101/', '10.64898/')


def _normalize_doi(doi):
    """Same normalization as agents/retrieval/core/sources.py normalize_doi (kept local: no agents import)."""
    doi = (doi or '').strip().lower()
    doi = re.sub(r'^(https?://)?(dx\.)?doi\.org/', '', doi).removeprefix('doi:')
    if doi.startswith(PREPRINT_PREFIXES):
        doi = re.sub(r'v\d+$', '', doi)
    return doi


def paper_id_for(doi):
    """'https://doi.org/10.1101/2020.03.09.20032896' -> '10_1101_2020_03_09_20032896'."""
    return re.sub(r'[^a-z0-9]+', '_', _normalize_doi(doi)).strip('_')


def url_slug(url):
    return 'url_' + hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]


def entry_id(entry, queue_name=None):
    if queue_name:
        return Path(queue_name).stem
    if entry.get('doi'):
        return paper_id_for(entry['doi'])
    return url_slug(entry['url'])


def reports_dir(run):
    return Path(run) / REPORTS


def entry_files(run):
    run=Path(run)
    files=[p for p in run.glob('*.json') if not p.name.startswith('.')]
    files.extend(p for p in run.glob(f'*/{SCREENING}') if not p.parent.name.startswith('.'))
    return sorted(files,key=lambda p:(record_id(p),p.as_posix()))


def record_id(path):
    path=Path(path)
    return path.parent.name if path.name==SCREENING else path.stem


def record_file(run,paper_id):
    run=Path(run)
    current=run/paper_id/SCREENING
    legacy=run/f'{paper_id}.json'
    return legacy if legacy.is_file() and not current.exists() else current


def run_dir(path):
    path=Path(path)
    folder=path.parent if path.is_file() else path
    if (path.name==SCREENING or (folder/SCREENING).is_file()) and (folder.parent/REPORTS).is_dir():
        return folder.parent
    return folder


def uploads_dir(inbox):
    return Path(inbox).parent / 'uploads'


def request_file(inbox, paper_id, status):
    state = 'open' if status == 'awaiting_full_text' else 'done'
    return uploads_dir(inbox) / state / f'{paper_id}.json'


def find_request(inbox, paper_id):
    for state in ('open', 'done'):
        path = uploads_dir(inbox) / state / f'{paper_id}.json'
        if path.exists():
            return path
    return None


def human_pdf_rel(paper_id, sha256_hex, pages=None):
    suffix = f'_p{pages[0]}-{pages[1]}' if pages else ''
    return f'{paper_id}/human/{sha256_hex[:16]}{suffix}.pdf'
