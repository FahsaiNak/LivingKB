"""Portable paper/source bytes shared by screening and action; no model calls."""
import hashlib
import json
import re
from pathlib import Path


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def read_verified(root, entry):
    if (not isinstance(entry, dict) or not isinstance(entry.get('path'), str)
            or not isinstance(entry.get('sha256'), str)
            or not re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}', entry['sha256'])):
        raise ValueError('Malformed handoff file reference')
    root = Path(root).resolve()
    path = (root / entry['path']).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Handoff path is outside bundle root')
    raw = path.read_bytes()
    if sha256(raw) != entry['sha256'].removeprefix('sha256:'):
        raise ValueError(f'Handoff hash mismatch: {entry["path"]}')
    return raw


def _retain(raw, output, suffix):
    digest = sha256(raw)
    relative = Path('evidence') / (digest + suffix)
    path = output / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != raw:
        raise ValueError('Existing evidence bundle content has changed')
    if not path.exists():
        path.write_bytes(raw)
    return {'path': relative.as_posix(), 'sha256': digest}


def build(row, inbox, output, *, artifact_root=None):
    """Copy the validated paper and selected verified artifacts into a run bundle.

    Inaccessible sources become explicit tasks, never reconstructed from previews.
    Legacy absolute locations are used only at export; the result uses relative paths.
    """
    inbox, output = Path(inbox).resolve(), Path(output).resolve()
    record = row['record']
    result = {'version': '1', 'record_id': record.get('record_id'), 'paper': None,
              'artifacts': [], 'unresolved': []}
    try:
        meta = json.loads((inbox / 'papers.json').read_text())[record['paper_id']]
        path = (inbox / (meta.get('file') or meta['paper_md'])).resolve()
        if not path.is_relative_to(inbox):
            raise ValueError('Prepared paper is outside inbox')
        expected=record['paper']['content_hash'].removeprefix('sha256:')
        archived=inbox/record['paper_id']/'versions'/expected/'paper.md'
        path=next((p for p in (path,archived) if p.resolve().is_relative_to(inbox) and p.is_file() and sha256(p.read_bytes())==expected),None)
        if path is None:
            raise ValueError('Prepared paper hash mismatch')
        raw = path.read_bytes()
        result['paper'] = _retain(raw, output, '.md')
    except (OSError, KeyError, ValueError) as exc:
        result['unresolved'].append({'type': 'full_text', 'reason': str(exc)})
    acquisition = row.get('data_acquisition') or {}
    for source in (record.get('data_access') or {}).get('sources', []):
        if source.get('status') != 'verified':
            continue
        loc = source.get('location') or {}
        try:
            artifact = next((a for a in acquisition.get('artifacts', [])
                             if a.get('file') == loc.get('file') and a.get('downloaded')), None)
            expected = loc.get('sha256') or (artifact or {}).get('sha256')
            if not expected:
                raise ValueError('Selected source has no retained hash')
            if (artifact and loc.get('sha256') and artifact.get('sha256')
                    and artifact['sha256'].removeprefix('sha256:') != loc['sha256'].removeprefix('sha256:')):
                raise ValueError('Screening/acquisition artifact hashes disagree')
            canonical=(inbox/loc.get('file','')).resolve()
            paths = [canonical] if canonical.is_relative_to(inbox) else []
            paths.extend([output / 'data' / record['paper_id'] / loc.get('file', ''),
                          output.parent / 'data' / record['paper_id'] / loc.get('file', '')])
            if artifact_root is not None:
                paths.insert(0, Path(artifact_root) / loc.get('file', ''))
            if loc.get('local_path'):
                paths.append(Path(loc['local_path']))
            digest=expected.removeprefix('sha256:')
            data=(inbox/record['paper_id']/'data').resolve()
            if re.fullmatch('[0-9a-f]{64}',digest) and data.is_relative_to(inbox):
                paths.extend(data.rglob(f'{digest}-*'))
            path = next((p for p in paths if p.is_file() and sha256(p.read_bytes())==digest), None)
            if path is None:
                raise ValueError('Selected artifact is unavailable or hash mismatch; re-acquire or supply hashed bytes')
            raw = path.read_bytes()
            if sha256(raw) != expected.removeprefix('sha256:'):
                raise ValueError('Selected artifact hash mismatch')
            retained = _retain(raw, output, Path(loc.get('file', '')).suffix.lower())
            clean = {**source, 'location': {k: v for k, v in loc.items() if k != 'local_path'}}
            result['artifacts'].append({**retained, 'source': clean})
        except (OSError, ValueError) as exc:
            result['unresolved'].append({'type': 'artifact', 'location': loc.get('file') or loc,
                                         'reason': str(exc)})
    sources=(record.get('data_access') or {}).get('sources',[])
    figure_only=any(s.get('extraction_method')=='digitize_figure' for s in sources) and not result['artifacts']
    statuses=[(a['source'].get('extraction_readiness') or {}).get('status','needs_mapping') for a in result['artifacts']]
    result['extraction_readiness']={'status':'needs_digitization' if figure_only else 'ready' if statuses and all(s=='ready' for s in statuses) else 'needs_mapping',
                                   'issues':['Review source/cohort contracts or resolve retained-source tasks before automatic extraction'] if figure_only or not statuses or any(s!='ready' for s in statuses) else []}
    return result
