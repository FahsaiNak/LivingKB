"""Validated paper preparation, callable without a retrieval deciding agent."""
import copy
import hashlib
import json
from pathlib import Path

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


def prepare_for_screening(deps, doi):
    doi = sources.normalize_doi(doi)
    if not doi:
        raise ValueError('a valid DOI is required')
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
            return {'doi':doi, 'paper_id':pid, 'delivered':True, 'cached':True}
    # Evaluation labels must never be written to a new screening handoff.
    clean = copy.copy(deps)
    clean.gold_labels = {}
    return {**retrieve.retrieve(clean, doi), 'cached':False}
