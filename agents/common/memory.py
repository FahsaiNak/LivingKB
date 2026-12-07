"""Human-feedback memory shared by the screening and action agents.

Every human choice made during a run -- a curator's screening label decision and an
approve/reject decision on a proposed KB change -- is written here, keyed by the paper's
normalized DOI. On a later run the same paper's remembered choices are surfaced to the
human (so they are not re-asked from scratch) and injected into the agents' prompts, so
both stages carry the human's prior judgement forward.

The store is a single JSON object:

  {
    "version": 1,
    "papers": {
      "<normalized-doi>": {
        "doi": "<normalized-doi>",
        "screening": [ {decision}, ... ],   # newest last
        "action": [ {decision}, ... ]
      },
      ...
    }
  }

Each screening decision records the human's label choice; each action decision records
approve/reject and the warnings that were put in front of the human. The agents never
trust these values as source evidence: they are reused only as human-provided context
and as the default when no new human is available to answer.

Writes are atomic (temp file + replace) and append-only per paper, so a parallel run
loses at most its own last write, never another paper's history. Nothing here imports
agent code, so both stages can depend on it without a cycle.
"""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from agents.common import desk_layout, runtime

VERSION = 1
DEFAULT_RELATIVE = 'desk/memory.json'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _key(doi):
    """Normalized DOI used as the memory key, or None when there is no DOI to key on."""
    if not doi or not str(doi).strip():
        return None
    return desk_layout._normalize_doi(str(doi)) or None


def store_path(config=None):
    """Resolve the configured memory-store path, or None when memory is disabled.

    Pass an explicit config to avoid re-reading the workflow configuration (an explicit
    config without a 'memory' section is treated as memory disabled).

    Two environment overrides let a specific run force memory on without editing the shared
    config.json (used by the digested workflow so it always records human-stand-in decisions):
      KB_MEMORY=1|0 (or on/off/true/false) forces memory enabled or disabled;
      KB_MEMORY_PATH sets the store path (implies enabled unless KB_MEMORY=0).
    An explicit env value wins over the config; KB_MEMORY_PATH is resolved like config paths
    (relative paths anchor to the repo root, not the current working directory)."""
    env_enabled = os.environ.get('KB_MEMORY')
    env_path = os.environ.get('KB_MEMORY_PATH')

    if env_enabled is not None and env_enabled.strip().lower() in ('0', 'off', 'false', 'no'):
        return None

    forced_on = (env_enabled is not None and env_enabled.strip().lower() in ('1', 'on', 'true', 'yes')) \
        or bool(env_path)
    if forced_on:
        return runtime.resolve_path(env_path or DEFAULT_RELATIVE)

    if config is None:
        config = runtime.load()
    settings = config.get('memory') or {}
    if not settings.get('enabled'):
        return None
    return runtime.resolve_path(settings.get('path') or DEFAULT_RELATIVE)


def _empty():
    return {'version': VERSION, 'papers': {}}


def load(path):
    """Read the store at `path`, returning an empty store if it is absent or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict) or not isinstance(data.get('papers'), dict):
        return _empty()
    data.setdefault('version', VERSION)
    return data


def _save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, indent=2)
            handle.write('\n')
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _append(path, doi, stage, entry):
    key = _key(doi)
    if path is None or key is None:
        return None
    data = load(path)
    paper = data['papers'].setdefault(key, {'doi': key, 'screening': [], 'action': []})
    paper.setdefault(stage, [])
    entry = {'at': _now(), **entry}
    paper[stage].append(entry)
    _save(path, data)
    return entry


# ---------------------------------------------------------------- recording

def remember_screening(path, doi, *, decision, label, note='', paper_hash=None, record_id=None):
    """Store a curator's screening label decision for this paper.

    decision: 'accept' or 'override' (as produced by parse_curator_answer).
    label:    the label the human settled on.
    """
    return _append(path, doi, 'screening', {
        'decision': decision, 'label': label, 'note': note or '',
        'paper_hash': paper_hash, 'record_id': record_id})


def remember_action(path, doi, *, decision, action=None, warnings=None,
                    source_mapping_id=None, record_id=None, proposal_path=None):
    """Store a human approve/reject decision on a proposed KB change for this paper.

    decision: 'approve' or 'reject'.
    action:   the proposal's action ('recruit'/'revise'/'no_action'/...), for context.
    warnings: the decisions-to-confirm the human saw when deciding.
    """
    return _append(path, doi, 'action', {
        'decision': decision, 'action': action, 'warnings': list(warnings or []),
        'source_mapping_id': source_mapping_id, 'record_id': record_id,
        'proposal_path': proposal_path})


# ------------------------------------------------------------------ recall

def recall(path, doi):
    """The remembered entry for this paper, or None."""
    key = _key(doi)
    if path is None or key is None:
        return None
    return load(path)['papers'].get(key)


def last_screening(path, doi):
    paper = recall(path, doi) or {}
    history = paper.get('screening') or []
    return history[-1] if history else None


def last_action(path, doi, source_mapping_id=None):
    """The most recent action decision for this paper. When a source mapping is given,
    prefer the newest decision for that same measurement stream, else fall back to the
    newest decision overall."""
    paper = recall(path, doi) or {}
    history = paper.get('action') or []
    if source_mapping_id:
        scoped = [e for e in history if e.get('source_mapping_id') == source_mapping_id]
        if scoped:
            return scoped[-1]
    return history[-1] if history else None


# ------------------------------------------------------------ prompt notes

def screening_note(path, doi):
    """A short human-readable note about the remembered screening decision for prompts and
    curator questions, or '' when nothing is remembered."""
    entry = last_screening(path, doi)
    if not entry:
        return ''
    verb = {'accept': 'accepted', 'override': 'set'}.get(entry.get('decision'), entry.get('decision'))
    note = (f"REMEMBERED HUMAN SCREENING DECISION (from an earlier run): a curator "
            f"{verb} the label {entry.get('label')}.")
    if entry.get('note'):
        note += f" Note: {entry['note']}"
    return note


def action_note(path, doi, source_mapping_id=None):
    """A short human-readable note about the remembered action decision, or ''."""
    entry = last_action(path, doi, source_mapping_id)
    if not entry:
        return ''
    verb = {'approve': 'approved', 'reject': 'rejected'}.get(entry.get('decision'), entry.get('decision'))
    note = (f"REMEMBERED HUMAN DECISION on a previously proposed KB change (from an earlier "
            f"run): the human {verb} a '{entry.get('action')}' proposal.")
    warnings = entry.get('warnings') or []
    if warnings:
        note += ' Decisions the human confirmed then: ' + '; '.join(str(w) for w in warnings[:6])
        if len(warnings) > 6:
            note += f' (+{len(warnings) - 6} more)'
    return note
