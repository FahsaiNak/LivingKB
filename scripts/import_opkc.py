#!/usr/bin/env python3
"""Build the living KB (KB/opkc/opkc-kb.csv) from an OPKC release CSV.

The OPKC release (default KB/opkc-og/combined_cleaned_data_published.csv) is never modified.
The living KB keeps every OPKC column and value, and writes values the way the action agent
writes them, so the agent's duplicate detection and revisions recognise imported rows:

  - placeholder missing values ('<NA>', 'nan', 'NA', 'N/A', 'None', 'null') become blank;
    the agent's row identity includes InfectionID and SampleID, where OPKC writes '<NA>'
  - DOI cells become bare lower-case DOIs; a preprint version suffix ('...636082v1') is removed
  - boolean cells True/False become true/false
  - numeric cells use canonical number text ('1.0' -> '1'); non-numeric cells are kept
  - a GlobalSampleID shared by different specimens/times of one individual (which the agent's
    admission check rejects) gets a specimen-specific suffix on SampleID and GlobalSampleID,
    noted in the row's ImportNote

The LivingKB workflow columns (schema.json workflow_fields) are appended: RecordOrigin=opkc_import,
OriginRelease=<file>@<sha256[:12]>, AddedAt=<import date>. A JSON report lists every change made.
The result is checked with the action agent's own admission rules before anything is written.

Usage (from the repository root):
  .venv/bin/python scripts/import_opkc.py                 # refuses to replace an existing living KB
  .venv/bin/python scripts/import_opkc.py --force         # rebuild it from the OPKC release
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from KB.opkc import store  # noqa: E402

DEFAULT_SOURCE = REPO / 'KB' / 'opkc-og' / 'combined_cleaned_data_published.csv'
PLACEHOLDERS = {'<na>', 'nan', 'na', 'n/a', 'none', 'null'}
BOOLEANS = {'true': 'true', 'false': 'false'}
PREPRINT_VERSION = re.compile(r'^(10\.1101/\S+?)v\d+$')


def bare_doi(value):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', value.strip(), flags=re.I).lower()


def number_text(value):
    """Canonical number text as the action agent writes it, or None for a non-number."""
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return format(number.normalize(), 'f') if number.is_finite() else None


def _specimen(value):
    return re.sub(r'[^0-9a-z]+', '-', value.strip().lower()).strip('-') or 'specimen'


def convert(rows, schema):
    """Normalize OPKC rows in place; return the per-kind change counts and notes for the report."""
    fields = schema['fields']
    counts = Counter()
    examples = defaultdict(set)
    for row in rows:
        for name, spec in fields.items():
            value = row[name]
            new = value
            if value.strip().lower() in PLACEHOLDERS:
                new = ''
                counts[f'placeholder_to_blank:{name}'] += 1
            elif name == 'DOI':
                new = bare_doi(value)
                version = PREPRINT_VERSION.match(new)
                if version:
                    examples['preprint_version_removed'].add(f'{new} -> {version.group(1)}')
                    new = version.group(1)
                    counts['preprint_version_removed'] += 1
                if new != value:
                    counts['doi_normalized'] += 1
            elif spec['type'] == 'boolean' and value.strip().lower() in BOOLEANS:
                new = BOOLEANS[value.strip().lower()]
                if new != value:
                    counts[f'boolean_lowercased:{name}'] += 1
            elif spec['type'] == 'number' and value.strip():
                canonical = number_text(value.strip())
                if canonical is None:
                    counts[f'non_numeric_kept:{name}'] += 1
                    examples[f'non_numeric_kept:{name}'].add(value)
                elif canonical != value:
                    new = canonical
                    counts[f'number_canonicalized:{name}'] += 1
            row[name] = new
    # A sample ID must name one individual/time/specimen; split IDs shared across specimens.
    seen = defaultdict(set)
    for row in rows:
        if row['GlobalSampleID']:
            seen[row['GlobalSampleID']].add((row['GlobalIndivID'], row['TimeDays'], row['SampleSource']))
    shared = {sample for sample, keys in seen.items() if len(keys) > 1}
    existing = set(seen)
    for row in rows:
        if row['GlobalSampleID'] not in shared:
            continue
        suffix = '_' + _specimen(row['SampleSource'])
        old = row['GlobalSampleID']
        row['GlobalSampleID'] = old + suffix
        if row['SampleID']:
            row['SampleID'] += suffix
        if row['GlobalSampleID'] in existing:
            raise ValueError(f'Specimen-specific sample ID {row["GlobalSampleID"]} collides with an existing ID')
        row['ImportNote'] = (f'GlobalSampleID {old} was shared by several specimens/times of one individual '
                             f'in OPKC; suffixed with the specimen ({suffix[1:]}).')
        counts['sample_id_made_specimen_specific'] += 1
        examples['sample_id_made_specimen_specific'].add(row['StudyID'])
    return counts, {k: sorted(v)[:10] for k, v in examples.items()}


def admission_problem(rows, schema):
    """The action agent's admission check over the imported rows as existing KB data, or None."""
    sys.path.insert(0, str(REPO / 'agents' / 'action'))
    from agent.extraction import validate_rows
    fields = list(schema['fields'])
    try:
        validate_rows([], [{k: row[k] for k in fields} for row in rows], schema)
    except ValueError as exc:
        return str(exc)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--source', type=Path, default=DEFAULT_SOURCE, help='OPKC release CSV')
    ap.add_argument('--output', type=Path, default=store.KB_PATH, help='living KB CSV to write')
    ap.add_argument('--report', type=Path, help='JSON import report (default: next to the output)')
    ap.add_argument('--force', action='store_true', help='replace an existing living KB')
    args = ap.parse_args()
    output = args.output.resolve()
    if output.exists() and not args.force:
        sys.exit(f'{output} already exists; it may hold agent-added rows. Pass --force to rebuild it '
                 f'from {args.source}.')
    schema = json.loads(store.SCHEMA_PATH.read_text(encoding='utf-8'))
    workflow = store.workflow_fields(schema)
    if not workflow:
        sys.exit('schema.json has no workflow_fields section.')
    raw = args.source.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if reader.fieldnames != list(schema['fields']):
        sys.exit('The OPKC release columns do not match schema.json fields; update the schema first.')
    rows = [dict(row) for row in reader]
    release = f'{args.source.name}@{hashlib.sha256(raw).hexdigest()[:12]}'
    today = datetime.now(timezone.utc).date().isoformat()
    for row in rows:
        row.update({name: '' for name in workflow})
        row.update(RecordOrigin='opkc_import', OriginRelease=release, AddedAt=today)
    counts, examples = convert(rows, schema)
    problem = admission_problem(rows, schema)
    if problem:
        sys.exit(f'Imported rows fail the action agent admission check: {problem}. Nothing written.')
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=list(schema['fields']) + workflow, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    data = buffer.getvalue().encode('utf-8')
    store._replace(output, data.decode('utf-8'))
    report = {'imported_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'source': str(args.source.resolve().relative_to(REPO)) if args.source.resolve().is_relative_to(REPO)
              else str(args.source), 'source_sha256': hashlib.sha256(raw).hexdigest(), 'release': release,
              'output': str(output.relative_to(REPO)) if output.is_relative_to(REPO) else str(output),
              'output_sha256': hashlib.sha256(data).hexdigest(), 'rows': len(rows),
              'studies': len({row['StudyID'] for row in rows}),
              'changes': dict(sorted(counts.items())), 'examples': examples,
              'admission_check': 'passed'}
    report_path = args.report or output.with_name('import_report.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    if output == store.KB_PATH.resolve():
        store.refresh()
    print(f"Wrote {len(rows):,} rows ({report['studies']} studies) to {report['output']}; report {report_path.name}.")
    for kind in ('preprint_version_removed', 'sample_id_made_specimen_specific'):
        if counts.get(kind):
            print(f'  {kind}: {counts[kind]} rows ({", ".join(examples.get(kind, []))})')


if __name__ == '__main__':
    main()
