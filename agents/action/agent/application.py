"""Hash-bound row diffs and a recoverable, single-writer application journal."""
import csv
import io
try:
    import fcntl  # POSIX advisory file locking
except ImportError:  # pragma: no cover - Windows has no fcntl
    fcntl = None
    try:
        import msvcrt  # Windows mandatory file locking
    except ImportError:
        msvcrt = None
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from agent import settings
from agent.columns import NUMERIC_COLUMNS, normalize_proposal, values_equal
from agent.extraction import identity, row_id, validate_rows
from agents.common.handoff import sha256


def lineage(record):
    """What screening's provenance trace says about where this paper's observations come from:
    {'paper_doi', 'title', 'cohort', 'related': [{'doi', 'contribution', 'quote'}], 'source_doi'}.
    'source_doi' is set only when exactly one other publication is the source, so rows never name
    an arbitrary one of several. These are candidate links for curation, not proof."""
    record = record or {}
    paper = record.get('paper') or {}
    doi = settings.store._bare_doi(paper.get('doi'))
    related, cohort = [], ''
    for source in (record.get('data_provenance') or {}).get('sources') or []:
        source_doi = settings.store._bare_doi(source.get('source_doi'))
        if not source_doi or source_doi == doi:
            cohort = cohort or (source.get('cohort') or '').strip()
            continue
        if source_doi not in [r['doi'] for r in related]:
            quotes = [e.get('quote', '') for e in source.get('evidence') or [] if e.get('quote')]
            related.append({'doi': source_doi, 'contribution': source.get('contribution') or '',
                            'quote': quotes[0][:250] if quotes else ''})
    return {'paper_doi': doi, 'title': (paper.get('title') or '').strip(), 'cohort': cohort,
            'related': related, 'source_doi': related[0]['doi'] if len(related) == 1 else ''}


def study_entries(rows, line):
    """Unconfirmed studies.csv rows for the studies a recruit creates, from the paper's lineage."""
    entries = {}
    for row in rows:
        key = (row.get('StudyID', ''), settings.store._bare_doi(row.get('DOI')))
        if key[0] and key not in entries:
            related = line.get('related') or []
            entries[key] = {
                'study_id': key[0], 'doi': key[1], 'title': line.get('title', ''), 'cohort': line.get('cohort', ''),
                'related_dois': '; '.join(r['doi'] for r in related),
                'relation': 'contains_data_from' if related else '',
                'evidence': ' | '.join(['screening provenance trace'] + [r['quote'] for r in related if r['quote']]),
                'confirmed': 'no'}
    return list(entries.values())


def digest(plan):
    return sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode())


def _dump(obj):
    if hasattr(obj, 'model_dump'):
        return obj.model_dump()
    return json.loads(json.dumps(obj, default=vars))


def _data(raw):
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig')))
    header = next(reader, [])
    if not header or len(set(header)) != len(header) or any(not field for field in header):
        raise ValueError('Target headers must be nonempty and unique')
    if any(row and len(row) != len(header) for row in reader):
        raise ValueError('Malformed target row; column count differs from headers')
    return pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)


def _render(raw, operations):
    frame = _data(raw)
    insertions = []
    for op in operations:
        if op['operation'] == 'insert':
            insertions.append(op['after'])
        else:
            if frame.iloc[op['row_index']].to_dict() != op['before']:
                raise ValueError('Resolved row changed since approval')
            for key, value in op['after'].items():
                frame.at[op['row_index'], key] = value
    if insertions:
        frame = pd.concat([frame, pd.DataFrame(insertions, columns=frame.columns)], ignore_index=True)
    return frame.to_csv(index=False, lineterminator='\r\n' if b'\r\n' in raw else '\n').encode()


def prepare(proposal, *, candidates=None, dependencies=(), context=None):
    """Resolve a complete diff against one KB byte snapshot, before human approval."""
    from agent.database import _mask
    path = settings.kb_path().resolve()
    raw = path.read_bytes()
    frame = _data(raw)
    schema = json.loads(settings.schema_path().read_text())
    problem = settings.store.header_problem(list(frame.columns), schema)
    if candidates and problem:
        raise ValueError(problem)
    workflow = [c for c in settings.store.workflow_fields(schema) if c in frame.columns]
    context = context or {}
    application_id = context.get('application_id') or ''
    def provenance_columns():
        """Workflow column values for a row this plan inserts (blank when the target has none)."""
        values = {'RecordOrigin': 'agent_recruit', 'AddedAt': datetime.now(timezone.utc).date().isoformat(),
                  'SourceDOI': (context.get('lineage') or {}).get('source_doi') or '',
                  'ApplicationID': application_id, 'ScreeningRecordID': context.get('screening_record_id') or '',
                  'SourceMappingID': context.get('source_mapping_id') or '',
                  'SourceSHA256': context.get('source_sha256') or ''}
        return {c: values.get(c, '') for c in workflow}
    operations = []
    provenance = []
    studies = []
    if proposal.action == 'recruit':
        if getattr(proposal, 'row_revisions', []) or proposal.target_rows or proposal.changes:
            raise ValueError('Extracted RECRUIT cannot mix generated rows with legacy edits')
        if not candidates:
            raise ValueError('RECRUIT needs complete source extraction; recommendation remains manual')
        validate_rows(candidates['rows'], frame.to_dict(orient='records'))
        if len(candidates['rows']) != len(candidates['provenance']):
            raise ValueError('Extraction provenance does not cover every row')
        for row, evidence in zip(candidates['rows'], candidates['provenance']):
            if any(value and key not in evidence for key, value in row.items()):
                raise ValueError('Extraction provenance does not cover every populated cell')
            operations.append({'operation': 'insert', 'row_id': row_id(row), 'after': {**row, **provenance_columns()}})
        provenance = candidates['provenance']
        studies = study_entries(candidates['rows'], context.get('lineage') or {})
    elif proposal.action == 'revise' and candidates:
        if proposal.target_rows or proposal.changes or getattr(proposal, 'row_revisions', []):
            raise ValueError('Source-backed revision cannot mix extracted rows with model edits')
        existing = frame.to_dict(orient='records')
        validate_rows(candidates['rows'], existing, allow_existing=True)
        by_identity = {}
        for index, row in enumerate(existing):
            by_identity.setdefault(identity(row), []).append(index)
        for observed, evidence in zip(candidates['rows'], candidates['provenance']):
            indices = by_identity.get(identity(observed), [])
            if len(indices) != 1:
                raise ValueError('Source-backed revision must resolve exactly one existing measurement')
            index = indices[0]
            before = existing[index]
            after = dict(before)
            for field, value in observed.items():
                if value and not values_equal(value, before[field], field in NUMERIC_COLUMNS):
                    if field not in evidence:
                        raise ValueError('Observed revision value has no cell provenance')
                    after[field] = value
            if after != before:
                if application_id and 'RevisedByApplicationID' in workflow:
                    after['RevisedByApplicationID'] = application_id
                operations.append({'operation': 'revise', 'row_index': index, 'row_id': row_id(before),
                                   'before': before, 'after': after})
                provenance.append(evidence)
        if not operations:
            raise ValueError('Source already matches the KB; recommend no_action')
    elif proposal.action == 'revise':
        revisions = getattr(proposal, 'row_revisions', [])
        if revisions and (proposal.target_rows or proposal.changes):
            raise ValueError('Use row_revisions or legacy targets/changes, not both')
        groups = [(r.target, r.changes) for r in revisions] if revisions else [(t, proposal.changes) for t in proposal.target_rows]
        if not groups:
            raise ValueError('REVISE requires target rows')
        touched, by_row = set(), {}
        for target, changes in groups:
            if not changes:
                raise ValueError('REVISE requires changes')
            single = proposal.model_copy(update={'target_rows': [target], 'changes': changes, 'row_revisions': []}) if hasattr(proposal, 'model_copy') else type(proposal)(**{**vars(proposal), 'target_rows': [target], 'changes': changes})
            normalized, problems = normalize_proposal(single, frame.columns)
            if problems:
                raise ValueError('; '.join(problems))
            indices = frame.index[_mask(frame, normalized.target_rows[0].match)]
            if len(indices) != 1:
                raise ValueError(f'Target selects {len(indices)} rows; cell revision must resolve exactly one measurement row')
            index = int(indices[0])
            before = frame.iloc[index].to_dict()
            after = by_row.get(index, {}).get('after', dict(before))
            for change in normalized.changes:
                if change.field in {'StudyID', 'IndivID', 'GlobalIndivID', 'InfectionID', 'GlobalInfectionID', 'SampleID', 'GlobalSampleID'}:
                    raise ValueError('Identifier revisions require a reviewed namespace migration')
                if change.field in workflow:
                    raise ValueError(f'{change.field} is a workflow provenance column; it is not revised by proposals')
                cell = (index, change.field)
                if cell in touched:
                    raise ValueError('Overlapping changes target the same cell')
                touched.add(cell)
                if not values_equal(before[change.field], change.old_value, change.field in NUMERIC_COLUMNS):
                    raise ValueError('Concurrent change detected: old_value no longer matches KB')
                if values_equal(before[change.field], change.new_value, change.field in NUMERIC_COLUMNS):
                    raise ValueError('Revision is a no-op')
                after[change.field] = '' if change.new_value is None else str(change.new_value)
            if application_id and 'RevisedByApplicationID' in workflow:
                after['RevisedByApplicationID'] = application_id
            by_row[index] = {'operation': 'revise', 'row_index': index, 'row_id': row_id(before), 'before': before, 'after': after}
        operations = list(by_row.values())
    else:
        raise ValueError(f'{proposal.action.upper()} has no automatic row application policy')
    after = _render(raw, operations)
    return {'version': '1', 'target': str(path), 'before_sha256': sha256(raw),
            'after_sha256': sha256(after), 'schema_sha256': sha256(settings.schema_path().read_bytes()),
            'proposal': _dump(proposal), 'operations': operations, 'provenance': provenance,
            'extraction_report': candidates['report'] if candidates else None,
            'dependencies': list(dependencies), 'context': context, 'studies': studies}


def _replace(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name, suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        # fsync the directory entry so the rename is durable. Opening a directory fd
        # and fsyncing it is POSIX-only; Windows does not support it (os.replace is
        # already an atomic rename there), so skip it when unavailable.
        if hasattr(os, 'O_DIRECTORY') or os.name == 'posix':
            try:
                directory = os.open(path.parent, os.O_RDONLY)
            except (OSError, AttributeError):
                directory = None
            if directory is not None:
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def _lock(path):
    with path.with_name('.' + path.name + '.lock').open('a') as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        elif msvcrt is not None:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_UN)
            elif msvcrt is not None:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def _refresh(path):
    if path == settings.store.KB_PATH:
        settings.store.refresh()


def apply(plan, approval_hash, application_id):
    """Apply exactly the approved diff, or recover its pending journal on replay.

    The caller obtains approval_hash at review time, before resuming this function.
    All action writers use the same advisory lock; deliberate external CSV editors
    must coordinate with that writer. Receipts and snapshots are never overwritten.
    """
    if digest(plan) != approval_hash:
        raise ValueError('Approval does not match the exact diff')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', application_id):
        raise ValueError('Invalid application identity')
    path = settings.kb_path().resolve()
    if str(path) != plan['target']:
        raise ValueError('Approved target differs from configured KB')
    history = path.with_name('.' + path.name + '.applications')
    folder = history / application_id
    with _lock(path):
        for pending in history.glob('*/manifest.json'):
            if pending.parent != folder and not (pending.parent / 'receipt.json').exists():
                raise ValueError(f'Pending application {pending.parent.name}; replay it before another write')
        manifest, receipt_path = folder / 'manifest.json', folder / 'receipt.json'
        if manifest.exists():
            saved = json.loads(manifest.read_text())
            if saved['approval_sha256'] != approval_hash:
                raise ValueError('Application identity already belongs to a different diff')
            if receipt_path.exists():
                return json.loads(receipt_path.read_text())
        current = path.read_bytes()
        current_hash = sha256(current)
        if current_hash != plan['before_sha256'] and not (manifest.exists() and current_hash == plan['after_sha256']):
            raise ValueError('KB changed since approval; prepare and review a fresh diff')
        if current_hash == plan['before_sha256']:
            if sha256(settings.schema_path().read_bytes()) != plan['schema_sha256']:
                raise ValueError('Shared schema changed since approval')
            for dependency in plan['dependencies']:
                if sha256(Path(dependency['path']).read_bytes()) != dependency['sha256']:
                    raise ValueError('Source evidence changed since approval')
            after = _render(current, plan['operations'])
            if sha256(after) != plan['after_sha256']:
                raise ValueError('Rendered diff does not match approved bytes')
            if not manifest.exists():
                _replace(folder / 'before.csv', current)
                _replace(folder / 'after.csv', after)
                _replace(manifest, json.dumps({'application_id': application_id, 'approval_sha256': approval_hash,
                         'approved_at': datetime.now(timezone.utc).isoformat(), 'plan': plan}, indent=2).encode())
            _replace(path, after)
        else:
            if sha256((folder / 'after.csv').read_bytes()) != current_hash:
                raise ValueError('Recovery snapshot hash mismatch')
        if plan.get('studies'):
            # Study metadata next to the KB (append-only; a curator confirms the candidate links).
            settings.store.add_studies(path.parent, plan['studies'])
        _refresh(path)
        receipt = {'application_id': application_id, 'approval_sha256': approval_hash,
                   'before_sha256': plan['before_sha256'], 'after_sha256': plan['after_sha256'],
                   'outcome': 'applied', 'completed_at': datetime.now(timezone.utc).isoformat(),
                   'operations': len(plan['operations']), 'receipt_path': str(receipt_path)}
        _replace(receipt_path, json.dumps(receipt, indent=2).encode())
        return receipt


def journal(application_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', application_id):
        raise ValueError('Invalid application identity')
    path = settings.kb_path().resolve()
    folder = path.with_name('.' + path.name + '.applications') / application_id
    return json.loads((folder / 'manifest.json').read_text())


def recover(application_id):
    saved = journal(application_id)
    return apply(saved['plan'], saved['approval_sha256'], application_id)
