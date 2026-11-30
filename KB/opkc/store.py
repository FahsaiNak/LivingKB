"""Shared OPKC paths and deterministic derived metadata; no model or reference labels."""
import csv
import hashlib
import io
import json
import math
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KB_PATH = ROOT / 'opkc.csv'
SCHEMA_PATH = ROOT / 'schema.json'
INDEX_PATH = ROOT / 'kb_index.csv'
INDEX_COLUMNS = ['study_id', 'doi', 'title', 'cohort', 'status', 'row_count', 'pathogen', 'data_scope', 'source_sha256']
BOOLEAN_VALUES = {'true', 'false', 'yes', 'no', '0', '1', 't', 'f', 'y', 'n',
                  'unspecified', 'unknown', 'na'}


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _replace(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix='.' + path.name + '.', suffix='.tmp', delete=False) as stream:
        stream.write(content)
        temporary = Path(stream.name)
    temporary.replace(path)


def refresh(root=ROOT):
    """Derive a paper index and inspection report without changing the source CSV."""
    root = Path(root)
    raw = (root / 'opkc.csv').read_bytes()
    schema_raw = (root / 'schema.json').read_bytes()
    fields = json.loads(schema_raw)['fields']
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if reader.fieldnames != list(fields):
        raise ValueError('KB headers must match the canonical schema columns and order.')
    missing = Counter({name: 0 for name in fields})
    conflicts = {name: Counter() for name in fields}
    groups, studies, dois = {}, set(), set()
    count = 0
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f'Malformed KB row {count + 2}.')
        count += 1
        for name, spec in fields.items():
            value = row[name]
            if not value.strip():
                missing[name] += 1
                continue
            invalid = False
            if spec['type'] == 'number':
                try:
                    invalid = not math.isfinite(float(value))
                except ValueError:
                    invalid = True
            elif spec['type'] == 'boolean':
                invalid = value.strip().lower() not in BOOLEAN_VALUES
            if invalid:
                conflicts[name][value] += 1
        study = row.get('StudyID', '').strip()
        doi = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '',
                     row.get('DOI', '').strip(), flags=re.I).lower()
        if study:
            studies.add(study)
        if doi:
            dois.add(doi)
        if not study or not doi:
            continue
        group = groups.setdefault((study, doi), {'count': 0, 'pathogens': set()})
        group['count'] += 1
        if row.get('Pathogen'):
            group['pathogens'].add(row['Pathogen'])
    source_hash = _hash(raw)
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=INDEX_COLUMNS, lineterminator='\n')
    writer.writeheader()
    for (study, doi), group in sorted(groups.items()):
        writer.writerow({'study_id': study, 'doi': doi, 'title': '', 'cohort': '',
                         'status': 'IN_KB', 'row_count': group['count'],
                         'pathogen': '; '.join(sorted(group['pathogens'])),
                         'data_scope': 'Measurements present in target CSV; complete source coverage not asserted.',
                         'source_sha256': source_hash})
    index = buffer.getvalue()
    report = {'generated_at': datetime.now(timezone.utc).isoformat(),
              'source_file': 'opkc.csv', 'source_sha256': source_hash,
              'schema_file': 'schema.json', 'schema_sha256': _hash(schema_raw),
              'index_file': 'kb_index.csv', 'index_sha256': _hash(index.encode('utf-8')),
              'row_count': count, 'study_count': len(studies), 'doi_count': len(dois),
              'index_entry_count': len(groups), 'missing_values': dict(missing),
              'type_conflicts': {k: dict(v) for k, v in conflicts.items() if v}}
    _replace(root / 'kb_index.csv', index)
    _replace(root / 'inspection/summary.json', json.dumps(report, indent=2) + '\n')
    return report


def ensure_fresh(root=ROOT):
    """Refresh missing or stale derived files, using content hashes rather than dates."""
    root = Path(root)
    try:
        report = json.loads((root / 'inspection/summary.json').read_text())
        expected = [('opkc.csv', 'source_sha256'), ('schema.json', 'schema_sha256'),
                    ('kb_index.csv', 'index_sha256')]
        if all(report[key] == _hash((root / name).read_bytes()) for name, key in expected):
            return report
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return refresh(root)


if __name__ == '__main__':
    report = refresh()
    print(f"{report['row_count']:,} rows; {report['index_entry_count']} study/DOI index entries.")
