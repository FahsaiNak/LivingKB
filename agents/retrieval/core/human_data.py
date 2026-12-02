"""Supplementary data files supplied by a person when the publisher blocks automated download.

Science journals (science.org) answer 403 to automated clients, so a paper's "Data file S1" never
arrives through acquisition even when the paper says all tabulated data are in it (Wagstaffe 2024,
Waickman 2022). Screening opens a request here; a person downloads the file in a browser and submits
it; acquisition then lists it like any downloaded artifact, with who supplied it and when.

Requests live in uploads/data/{open,done}/<paper_id>.json, apart from full-text PDF requests in
uploads/{open,done}/, so the PDF matcher never treats them as full-text requests.
"""
import hashlib
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from agents.common import desk_layout

DATA_SUFFIXES = {'.csv', '.tsv', '.xlsx', '.xls', '.rds', '.json', '.txt', '.zip'}
MAX_BYTES = 200_000_000
MANIFEST = 'human_data.json'


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def request_file(inbox, paper_id, status):
    return desk_layout.uploads_dir(inbox) / 'data' / ('done' if status == 'resolved' else 'open') / f'{paper_id}.json'


def _save(path, task):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(task, indent=2) + '\n')
    temporary.replace(path)


def _load_request(inbox, paper_id):
    for status in ('awaiting_data_file', 'resolved'):
        path = request_file(inbox, paper_id, status)
        if path.exists():
            return json.loads(path.read_text())
    return None


def _store(inbox, paper_id, task):
    path = request_file(inbox, paper_id, task['status'])
    _save(path, task)
    other = request_file(inbox, paper_id, 'resolved' if task['status'] != 'resolved' else 'awaiting_data_file')
    if other.exists():
        other.unlink()
    return path


def request_data_files(inbox, paper_id, doi, names, statement='', url_hint=''):
    """Open (or extend) a request for named supplementary data files. Already supplied names are kept."""
    inbox = Path(inbox)
    old = _load_request(inbox, paper_id) or {}
    files = {f['name']: f for f in old.get('files', [])}
    for name in names:
        files.setdefault(name, {'name': name, 'status': 'awaiting'})
    task = {'paper_id': paper_id, 'doi': doi, 'created_at': old.get('created_at') or _now(), 'updated_at': _now(),
            'files': list(files.values()), 'statement': statement or old.get('statement', ''),
            'url_hint': url_hint or old.get('url_hint', '')}
    task['status'] = 'resolved' if all(f['status'] == 'supplied' for f in task['files']) else 'awaiting_data_file'
    task['question'] = ('The publisher blocks automated download. Please download '
                        + ', '.join(f['name'] for f in task['files'] if f['status'] != 'supplied')
                        + f' for {doi} in a browser and submit it with: python agents/retrieval/tool.py submit-data '
                          f'--paper-id {paper_id} --file <path> --name "<file name>" --provided-by <you>')
    return {'status': task['status'], 'request_file': str(_store(inbox, paper_id, task)), 'question': task['question']}


def _safe(name):
    return re.sub(r'[^a-zA-Z0-9._-]', '_', name)[-160:]


def submit_data_file(inbox, paper_id, file_path, provided_by, name=''):
    """Copy a supplied file into the paper's data folder and record its provenance."""
    inbox, source = Path(inbox), Path(file_path)
    if not re.fullmatch(r'[a-zA-Z0-9_]+', paper_id) or not (inbox / paper_id).is_dir():
        raise ValueError('unknown paper id')
    if not provided_by:
        raise ValueError('provided_by is required')
    if source.suffix.lower() not in DATA_SUFFIXES:
        raise ValueError('supported data files: ' + ', '.join(sorted(DATA_SUFFIXES)))
    body = source.read_bytes()
    if len(body) > MAX_BYTES:
        raise ValueError('file exceeds the size limit')
    digest = hashlib.sha256(body).hexdigest()
    folder = inbox / paper_id / 'data'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f'{digest}-{_safe(source.name)}'
    target.write_bytes(body)
    base = {'source_url': f'human-upload://{paper_id}/{_safe(source.name)}', 'discovered_from': 'human_upload',
            'provided_by': provided_by, 'provided_at': _now(), 'requested_name': name,
            'repository_revision': None, 'contents_verified': False, 'warnings': []}
    items = [{**base, 'file': target.relative_to(inbox).as_posix(), 'filename': source.name,
              'media_type': 'application/octet-stream', 'size_bytes': len(body), 'sha256': digest,
              'data_candidate': source.suffix.lower() != '.zip'}]
    if source.suffix.lower() == '.zip':
        members = folder / f'{digest}-{_safe(source.name)}_members'
        with zipfile.ZipFile(target) as archive:
            for info in archive.infolist():
                member = Path(info.filename)
                if info.is_dir() or member.suffix.lower() not in DATA_SUFFIXES - {'.zip'} or info.file_size > MAX_BYTES:
                    continue
                data = archive.read(info)
                out = members / f'{hashlib.sha256(data).hexdigest()}-{_safe(member.name)}'
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
                items.append({**base, 'file': out.relative_to(inbox).as_posix(), 'filename': member.name,
                              'media_type': 'application/octet-stream', 'size_bytes': len(data),
                              'sha256': hashlib.sha256(data).hexdigest(), 'data_candidate': True,
                              'archive_member_of': source.name})
    manifest_path = inbox / paper_id / MANIFEST
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {'paper_id': paper_id, 'datasets': []}
    known = {i['file'] for i in manifest['datasets']}
    manifest['datasets'] += [i for i in items if i['file'] not in known]
    _save(manifest_path, manifest)
    task = _load_request(inbox, paper_id)
    if task:
        for f in task['files']:
            if f['status'] != 'supplied' and (not name or f['name'] == name):
                f.update(status='supplied', file=items[0]['file'], provided_by=provided_by, provided_at=base['provided_at'])
                break
        task['status'] = 'resolved' if all(f['status'] == 'supplied' for f in task['files']) else 'awaiting_data_file'
        task['updated_at'] = _now()
        _store(inbox, paper_id, task)
    return {'paper_id': paper_id, 'files': [i['file'] for i in items], 'request_status': task['status'] if task else None}


def human_artifacts(inbox, paper_id):
    """Supplied files whose bytes still match their recorded hash, as acquisition artifacts."""
    path = Path(inbox) / paper_id / MANIFEST
    if not path.exists():
        return []
    out = []
    for item in json.loads(path.read_text()).get('datasets', []):
        file = Path(inbox) / item['file']
        if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == item['sha256']:
            out.append({'downloaded': True, **item})
    return out


def open_requests(inbox):
    folder = desk_layout.uploads_dir(inbox) / 'data' / 'open'
    return [json.loads(p.read_text()) for p in sorted(folder.glob('*.json'))]
