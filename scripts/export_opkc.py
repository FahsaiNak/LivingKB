#!/usr/bin/env python3
"""Export the living KB (KB/opkc/opkc-kb.csv) in OPKC format: the schema's OPKC columns only.

The LivingKB workflow columns (RecordOrigin, ApplicationID, SourceDOI, ...) are dropped, so the
result can be compared with or contributed back to an OPKC release. Values are written as they are
in the living KB (blank missing values, canonical numbers, lower-case booleans and DOIs).

Usage (from the repository root):
  .venv/bin/python scripts/export_opkc.py                       # -> KB/opkc/opkc.csv (git-ignored)
  .venv/bin/python scripts/export_opkc.py --only agent_recruit  # rows the action agent added
  .venv/bin/python scripts/export_opkc.py --output /path/to/file.csv
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from KB.opkc import store  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--source', type=Path, default=store.KB_PATH, help='living KB CSV')
    ap.add_argument('--output', type=Path, default=store.ROOT / store.OPKC_FILE, help='OPKC-format CSV to write')
    ap.add_argument('--only', choices=['opkc_import', 'agent_recruit'], help='export only rows of this RecordOrigin')
    args = ap.parse_args()
    if args.output.resolve() == args.source.resolve():
        sys.exit('Refusing to overwrite the living KB with its export.')
    schema = json.loads(store.SCHEMA_PATH.read_text(encoding='utf-8'))
    fields = list(schema['fields'])
    reader = csv.DictReader(io.StringIO(args.source.read_bytes().decode('utf-8-sig')))
    problem = store.header_problem(reader.fieldnames or [], schema)
    if problem:
        sys.exit(problem)
    if args.only and 'RecordOrigin' not in (reader.fieldnames or []):
        sys.exit('--only needs the RecordOrigin workflow column, which this KB does not have.')
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator='\n', extrasaction='ignore')
    writer.writeheader()
    count = 0
    for row in reader:
        if args.only and row.get('RecordOrigin') != args.only:
            continue
        writer.writerow(row)
        count += 1
    store._replace(args.output.resolve(), buffer.getvalue())
    print(f'Wrote {count:,} rows in OPKC format to {args.output}.')


if __name__ == '__main__':
    main()
