"""Derived indexes and inspection are tied to the authoritative CSV, not labels."""
import csv
import hashlib
import json
from pathlib import Path

import pytest

from KB.opkc import store


@pytest.fixture
def kb_root(tmp_path):
    schema = {'fields': {
        'StudyID': {'type': 'string'}, 'DOI': {'type': 'string'},
        'Pathogen': {'type': 'string'}, 'TimeDays': {'type': 'number'},
        'BelowLOD': {'type': 'boolean'},
    }}
    (tmp_path / 'schema.json').write_text(json.dumps(schema))
    (tmp_path / 'opkc.csv').write_text(
        'StudyID,DOI,Pathogen,TimeDays,BelowLOD\n'
        'A,https://doi.org/10.1000/TEST,Influenza,0,Detected\n'
        'A,10.1000/test,Influenza,1,Unspecified\n')
    return tmp_path


def test_refresh_derives_index_and_inspection_from_the_actual_csv(kb_root):
    report = store.refresh(kb_root)
    rows = list(csv.DictReader((kb_root / 'kb_index.csv').open()))
    assert len(rows) == 1
    assert rows[0]['study_id'] == 'A' and rows[0]['doi'] == '10.1000/test'
    assert rows[0]['row_count'] == '2' and rows[0]['status'] == 'IN_KB'
    assert report['row_count'] == 2 and report['study_count'] == 1
    assert report['source_sha256'] == hashlib.sha256((kb_root / 'opkc.csv').read_bytes()).hexdigest()
    assert report['index_sha256'] == hashlib.sha256((kb_root / 'kb_index.csv').read_bytes()).hexdigest()
    assert report['type_conflicts']['BelowLOD'] == {'Detected': 1}
    assert (kb_root / 'inspection/summary.json').exists()


def test_index_data_scope_summarises_what_the_kb_holds(tmp_path):
    fields = ['StudyID', 'DOI', 'Pathogen', 'IndivID', 'IndivSpecies', 'PathogenSubtype', 'SampleSource', 'TimeDays']
    (tmp_path / 'schema.json').write_text(json.dumps({'fields': {
        name: {'type': 'number' if name == 'TimeDays' else 'string'} for name in fields}}))
    (tmp_path / 'opkc.csv').write_text(
        ','.join(fields) + '\n'
        'B,10.1/b,Influenza,c1,Dairy cattle,H5N1,milk,0\n'
        'B,10.1/b,Influenza,c1,Dairy cattle,H5N1,milk,2.5\n'
        'B,10.1/b,Influenza,c2,Dairy cattle,<NA>,milk,24\n')
    store.refresh(tmp_path)
    scope = next(csv.DictReader((tmp_path / 'kb_index.csv').open()))['data_scope']
    assert scope.startswith('3 measurement rows; 2 distinct individuals; host: Dairy cattle; subtype: H5N1; specimen: milk')
    assert 'TimeDays 0 to 24' in scope and '<NA>' not in scope
    assert 'completeness against the source is not asserted' in scope


def test_studies_csv_feeds_the_index_and_new_studies_get_stubs(kb_root):
    (kb_root / 'studies.csv').write_text(
        'study_id,doi,title,authors,year,cohort,cohort_aliases,setting,collection_start,collection_end,'
        'related_dois,relation,evidence,confirmed\n'
        'A,10.1000/test,Study A,X,2020,NBA occupational health program,NBA; National Basketball Association,'
        'USA,2020-03,2022-07,10.1000/earlier; 10.1000/other,same_cohort,quote,no\n')
    store.refresh(kb_root)
    row = next(csv.DictReader((kb_root / 'kb_index.csv').open()))
    assert row['title'] == 'Study A' and row['cohort_aliases'] == 'NBA; National Basketball Association'
    assert row['collection_period'] == '2020-03 to 2022-07'
    assert row['source_dois'] == '10.1000/earlier; 10.1000/other' and row['confirmed_source_dois'] == ''
    assert row['evidence'] == 'quote' and row['record_origin'] == ''      # OPKC-format CSV: no workflow columns
    text = (kb_root / 'studies.csv').read_text().replace(',quote,no', ',quote,yes')
    (kb_root / 'studies.csv').write_text(text)
    assert store.ensure_fresh(kb_root)['studies_sha256'] == hashlib.sha256(text.encode()).hexdigest()
    assert next(csv.DictReader((kb_root / 'kb_index.csv').open()))['confirmed_source_dois'] == '10.1000/earlier; 10.1000/other'
    (kb_root / 'studies.csv').write_text(text.replace(',quote,yes', ',quote,10.1000/OTHER'))
    store.refresh(kb_root)
    assert next(csv.DictReader((kb_root / 'kb_index.csv').open()))['confirmed_source_dois'] == '10.1000/other'
    (kb_root / 'studies.csv').write_text(text)
    with (kb_root / 'opkc.csv').open('a') as stream:
        stream.write('B,10.1000/new,Influenza,0,\n')
    store.refresh(kb_root)
    stubs = list(csv.DictReader((kb_root / 'studies.csv').open()))
    assert [r['study_id'] for r in stubs] == ['A', 'B'] and stubs[1]['confirmed'] == 'no' and stubs[0]['confirmed'] == 'yes'


def test_freshness_refreshes_changed_csv_schema_or_index(kb_root):
    first = store.ensure_fresh(kb_root)
    assert store.ensure_fresh(kb_root)['generated_at'] == first['generated_at']
    with (kb_root / 'opkc.csv').open('a') as f:
        f.write('B,10.1000/other,RSV,2,true\n')
    assert store.ensure_fresh(kb_root)['row_count'] == 3
    (kb_root / 'kb_index.csv').write_text('corrupted')
    store.ensure_fresh(kb_root)
    assert len(list(csv.DictReader((kb_root / 'kb_index.csv').open()))) == 2
    schema = json.loads((kb_root / 'schema.json').read_text())
    schema['version'] = 'new'
    (kb_root / 'schema.json').write_text(json.dumps(schema))
    report = store.ensure_fresh(kb_root)
    assert report['schema_sha256'] == hashlib.sha256((kb_root / 'schema.json').read_bytes()).hexdigest()


def test_header_only_kb_produces_a_valid_empty_index(kb_root):
    path = kb_root / 'opkc.csv'
    path.write_text(path.read_text().splitlines()[0] + '\n')
    report = store.refresh(kb_root)
    assert report['row_count'] == 0
    assert list(csv.DictReader((kb_root / 'kb_index.csv').open())) == []


def test_malformed_kb_does_not_replace_a_good_index(kb_root):
    store.refresh(kb_root)
    before = (kb_root / 'kb_index.csv').read_bytes()
    with (kb_root / 'opkc.csv').open('a') as f:
        f.write('missing,columns\n')
    with pytest.raises(ValueError, match='Malformed'):
        store.refresh(kb_root)
    assert (kb_root / 'kb_index.csv').read_bytes() == before


def test_measurement_only_change_versions_the_derived_index(kb_root):
    first = store.refresh(kb_root)
    path = kb_root / 'opkc.csv'
    path.write_text(path.read_text().replace('Influenza,0,Detected', 'Influenza,3,Detected'))
    second = store.ensure_fresh(kb_root)
    assert first['index_sha256'] != second['index_sha256']
    rows = list(csv.DictReader((kb_root / 'kb_index.csv').open()))
    assert rows[0]['source_sha256'] == second['source_sha256']
