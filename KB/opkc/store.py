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
# The living KB: OPKC measurement columns followed by the LivingKB workflow columns
# (schema.json workflow_fields). A folder with only an OPKC-format opkc.csv still works.
KB_FILE = 'opkc-kb.csv'
OPKC_FILE = 'opkc.csv'
KB_PATH = ROOT / KB_FILE
SCHEMA_PATH = ROOT / 'schema.json'
INDEX_PATH = ROOT / 'kb_index.csv'
INDEX_COLUMNS = ['study_id', 'doi', 'title', 'cohort', 'cohort_aliases', 'collection_period', 'source_dois',
                 'confirmed_source_dois', 'record_origin', 'status', 'row_count', 'pathogen', 'data_scope',
                 'evidence', 'source_sha256']
# Curated study-level metadata (one row per StudyID/DOI): cohort names, collection period and the
# other publications whose observations a study contains. Drafted rows stay confirmed=no until a
# curator checks them; only confirmed links count as proof of inclusion. Rows' SourceDOI (written by
# the action agent from screening's provenance trace) is a candidate link, like an unconfirmed row.
STUDIES_FILE = 'studies.csv'
STUDY_COLUMNS = ['study_id', 'doi', 'title', 'authors', 'year', 'cohort', 'cohort_aliases', 'setting',
                 'collection_start', 'collection_end', 'related_dois', 'relation', 'evidence', 'confirmed']
BOOLEAN_VALUES = {'true', 'false', 'yes', 'no', '0', '1', 't', 'f', 'y', 'n',
                  'unspecified', 'unknown', 'na'}


def kb_file(root=ROOT):
    """The KB CSV in `root`: the living KB when present, else an OPKC-format opkc.csv."""
    root = Path(root)
    return root / KB_FILE if (root / KB_FILE).exists() or not (root / OPKC_FILE).exists() else root / OPKC_FILE


def workflow_fields(schema):
    """Names of the LivingKB workflow columns declared in the schema, in order."""
    return [name for name in (schema.get('workflow_fields') or {}) if not name.startswith('_')]


def header_problem(header, schema):
    """None when `header` is the OPKC fields in order, optionally followed by exactly the workflow
    fields in order; otherwise why it is not."""
    fields = list(schema['fields'])
    if list(header) in (fields, fields + workflow_fields(schema)):
        return None
    return ('KB headers must be the canonical schema columns in order, optionally followed by the '
            'workflow columns in order.')


def _bare_doi(value):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', (value or '').strip(), flags=re.I).lower()


def _split(value):
    return [part.strip() for part in re.split(r'[;|]', value or '') if part.strip()]


def confirmed_links(value, related):
    """The related DOIs a studies.csv `confirmed` cell confirms: 'yes' confirms all, 'no' or blank none,
    and a semicolon-separated list of DOIs confirms just those (each must be one of the related DOIs)."""
    value = (value or '').strip()
    if value.lower() == 'yes':
        return list(related)
    if value.lower() in ('', 'no'):
        return []
    listed = {_bare_doi(d) for d in _split(value)}
    return [d for d in related if d in listed]


def load_studies(root=ROOT):
    """{(study_id, doi): row} from studies.csv, or {} when there is none."""
    path = Path(root) / STUDIES_FILE
    if not path.exists():
        return {}
    rows = csv.DictReader(io.StringIO(path.read_bytes().decode('utf-8-sig')))
    return {(row.get('study_id', '').strip(), _bare_doi(row.get('doi'))): row for row in rows}


def add_studies(root, entries):
    """Append study metadata rows (dicts with STUDY_COLUMNS keys) for studies studies.csv does not list
    yet. Existing rows, curated or not, are never changed. Returns the number of rows added."""
    path = Path(root) / STUDIES_FILE
    known = load_studies(root)
    new = []
    for entry in entries:
        key = ((entry.get('study_id') or '').strip(), _bare_doi(entry.get('doi')))
        if key[0] and key not in known and key not in {(e['study_id'], _bare_doi(e['doi'])) for e in new}:
            new.append({column: entry.get(column, '') or '' for column in STUDY_COLUMNS})
    if not new:
        return 0
    text = path.read_bytes().decode('utf-8-sig') if path.exists() else ''
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=STUDY_COLUMNS, lineterminator='\n')
    if not text.strip():
        writer.writeheader()
    elif not text.endswith('\n'):
        buffer.write('\n')
    writer.writerows(new)
    _replace(path, text + buffer.getvalue())
    return len(new)


def _add_study_stubs(root, keys):
    """An unconfirmed stub for each KB study/DOI that studies.csv does not list yet, so every study
    (including one recruited without screening provenance) has a row to curate."""
    add_studies(root, [{'study_id': study, 'doi': doi, 'confirmed': 'no',
                        'evidence': 'auto-added: study first seen in the KB rows; curate cohort and related DOIs'}
                       for study, doi in sorted(keys)])


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _replace(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix='.' + path.name + '.', suffix='.tmp', delete=False) as stream:
        stream.write(content)
        temporary = Path(stream.name)
    temporary.replace(path)


MISSING_MARKERS = {'<na>', 'na', 'n/a', 'nan', 'none', 'null'}
# Row columns summarised into each index entry's data_scope, with the label used in the summary.
SCOPE_FIELDS = {'IndivID': 'individuals', 'SampleID': 'samples', 'IndivSpecies': 'host',
                'PathogenSubtype': 'subtype', 'SampleSource': 'specimen', 'SampleMethod': 'sampling',
                'Biomarker': 'biomarker', 'AssayType': 'assay', 'Units': 'units', 'TimeDays': 'TimeDays'}


def _listed(counter, limit=5):
    names = [name for name, _ in counter.most_common(limit)]
    extra = len(counter) - len(names)
    return ', '.join(names) + (f' (+{extra} more)' if extra > 0 else '')


def data_scope(group):
    """What the KB holds for one study/DOI, derived from its rows, so screening can compare a
    paper's observations with the KB instead of matching on the DOI alone."""
    values = group['values']
    parts = [f"{group['count']} measurement rows"]
    for name in ('IndivID', 'SampleID'):
        if values.get(name):
            parts.append(f"{len(values[name])} distinct {SCOPE_FIELDS[name]}")
    for name in ('IndivSpecies', 'PathogenSubtype', 'SampleSource', 'SampleMethod', 'Biomarker', 'AssayType', 'Units'):
        if values.get(name):
            parts.append(f"{SCOPE_FIELDS[name]}: {_listed(values[name])}")
    days = []
    for value in values.get('TimeDays', {}):
        try:
            number = float(value)
        except ValueError:
            continue
        if math.isfinite(number):
            days.append(number)
    if days:
        parts.append(f"TimeDays {min(days):g} to {max(days):g}")
    return '; '.join(parts) + '. Rows present in the target CSV; completeness against the source is not asserted.'


def refresh(root=ROOT):
    """Derive a paper index and inspection report without changing the source CSV."""
    root = Path(root)
    source = kb_file(root)
    raw = source.read_bytes()
    schema_raw = (root / 'schema.json').read_bytes()
    schema = json.loads(schema_raw)
    fields = schema['fields']
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    problem = header_problem(reader.fieldnames or [], schema)
    if problem:
        raise ValueError(problem)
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
        group = groups.setdefault((study, doi), {'count': 0, 'pathogens': set(), 'values': {}, 'source_dois': set(),
                                                 'origins': set()})
        group['count'] += 1
        group['origins'].add((row.get('RecordOrigin') or '').strip())
        if row.get('Pathogen'):
            group['pathogens'].add(row['Pathogen'])
        if (row.get('SourceDOI') or '').strip():
            group['source_dois'].add(_bare_doi(row['SourceDOI']))
        for name in SCOPE_FIELDS:
            value = (row.get(name) or '').strip()
            if value and value.casefold() not in MISSING_MARKERS:
                group['values'].setdefault(name, Counter())[value] += 1
    source_hash = _hash(raw)
    _add_study_stubs(root, groups)
    curated = load_studies(root)
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=INDEX_COLUMNS, lineterminator='\n')
    writer.writeheader()
    for (study, doi), group in sorted(groups.items()):
        meta = curated.get((study, doi), {})
        related = [_bare_doi(d) for d in _split(meta.get('related_dois'))]
        confirmed = confirmed_links(meta.get('confirmed'), related)
        period = ' to '.join(p for p in ((meta.get('collection_start') or '').strip(),
                                         (meta.get('collection_end') or '').strip()) if p)
        writer.writerow({'study_id': study, 'doi': doi, 'title': (meta.get('title') or '').strip(),
                         'cohort': (meta.get('cohort') or '').strip(),
                         'cohort_aliases': '; '.join(_split(meta.get('cohort_aliases'))),
                         'collection_period': period,
                         'source_dois': '; '.join(sorted(set(related) | group['source_dois'])),
                         'confirmed_source_dois': '; '.join(sorted(confirmed)),
                         # How the study's rows entered the KB: opkc_import (curated by OPKC from this DOI's
                         # publication), agent_recruit, or mixed; blank for an OPKC-format CSV.
                         'record_origin': next(iter(group['origins'])) if len(group['origins']) == 1 else 'mixed',
                         'evidence': (meta.get('evidence') or '').strip(),
                         'status': 'IN_KB', 'row_count': group['count'],
                         'pathogen': '; '.join(sorted(group['pathogens'])),
                         'data_scope': data_scope(group),
                         'source_sha256': source_hash})
    index = buffer.getvalue()
    report = {'generated_at': datetime.now(timezone.utc).isoformat(),
              'source_file': source.name, 'source_sha256': source_hash,
              'schema_file': 'schema.json', 'schema_sha256': _hash(schema_raw),
              'studies_file': STUDIES_FILE, 'studies_sha256': _hash((root / STUDIES_FILE).read_bytes())
              if (root / STUDIES_FILE).exists() else None,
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
        expected = [(kb_file(root).name, 'source_sha256'), ('schema.json', 'schema_sha256'),
                    ('kb_index.csv', 'index_sha256')]
        studies = root / STUDIES_FILE
        if all(report[key] == _hash((root / name).read_bytes()) for name, key in expected) and \
                report.get('studies_sha256') == (_hash(studies.read_bytes()) if studies.exists() else None):
            return report
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return refresh(root)


if __name__ == '__main__':
    report = refresh()
    print(f"{report['row_count']:,} rows; {report['index_entry_count']} study/DOI index entries.")
