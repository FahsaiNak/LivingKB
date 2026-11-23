import hashlib
import json
import shutil
from pathlib import Path

import pytest

from agent import intake
from agents.common import handoff


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def bundle(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    paper = b'Study paper: all participants were sampled daily.'
    table = b'id,day,value\np1,0,12\np1,1,14\n'
    (source / 'paper.md').write_bytes(paper)
    (source / 'data.csv').write_bytes(table)
    (source / 'papers.json').write_text(json.dumps({'p1': {'file': 'paper.md'}}))
    record = json.loads((Path(__file__).parent / 'fixtures/screening_outputs/10_1038_s41564_022_01105_z.json').read_text())['record']
    record['paper_id'] = 'p1'
    record['paper']['content_hash'] = 'sha256:' + digest(paper)
    location = {'file': 'data.csv', 'local_path': str(source / 'data.csv'), 'sha256': digest(table)}
    record['data_access']['sources'] = [{**record['data_access']['sources'][0], 'status': 'verified', 'scientific_relevance': 'relevant',
        'location': location, 'columns': {'individual_id': 'id', 'time': 'day', 'measurement': 'value'}}]
    row = {'record': record, 'status': 'screened', 'data_acquisition': {'status': 'acquired',
        'screening_handoff_ready': True, 'artifacts': [{'file': 'data.csv', 'sha256': digest(table), 'downloaded': True}]}}
    out = tmp_path / 'run'
    out.mkdir()
    row['handoff'] = handoff.build(row, source, out)
    (out / 'p1.json').write_text(json.dumps(row))
    return source, out, row


def test_bundle_survives_copy_without_original_inbox(bundle, tmp_path):
    source, original, row = bundle
    copied = tmp_path / 'copied'
    shutil.copytree(original, copied)
    shutil.rmtree(source)
    shutil.rmtree(original)
    item = intake.load_intake(copied, 'p1.json')
    assert item.paper_text == 'Study paper: all participants were sampled daily.'
    assert item.source_verified
    assert item.handoff['paper']['sha256'] == row['handoff']['paper']['sha256']
    artifact = item.handoff['artifacts'][0]
    assert handoff.read_verified(copied, artifact).startswith(b'id,day,value')


def test_changed_paper_is_rejected_without_quote_fallback(bundle):
    _, out, row = bundle
    (out / row['handoff']['paper']['path']).write_text('changed')
    with pytest.raises(ValueError, match='hash mismatch'):
        intake.load_intake(out, 'p1.json')


def test_changed_artifact_is_rejected(bundle):
    _, out, row = bundle
    artifact = row['handoff']['artifacts'][0]
    (out / artifact['path']).write_text('changed')
    with pytest.raises(ValueError, match='hash mismatch'):
        handoff.read_verified(out, artifact)


def test_bundle_rejects_paths_outside_its_root(bundle):
    _, out, row = bundle
    artifact = dict(row['handoff']['artifacts'][0], path='../source/data.csv')
    with pytest.raises(ValueError, match='outside'):
        handoff.read_verified(out, artifact)


def test_builder_records_unavailable_artifact_instead_of_trusting_preview(bundle):
    source, out, row = bundle
    (source / 'data.csv').unlink()
    result = handoff.build(row, source, out)
    assert not result['artifacts'] and result['unresolved']


def test_builder_resolves_preserved_paper_and_data_versions_by_hash(bundle,tmp_path):
    source,out,row=bundle
    paper=(source/'paper.md').read_bytes();table=(source/'data.csv').read_bytes()
    versions=source/'p1/versions'/digest(paper);versions.mkdir(parents=True)
    (versions/'paper.md').write_bytes(paper)
    data=source/'p1/data';data.mkdir()
    (data/f'{digest(table)}-data.csv').write_bytes(table)
    (source/'paper.md').write_text('Newer paper text')
    (source/'data.csv').write_text('A different source snapshot')
    result=handoff.build(row,source,tmp_path/'rebuilt')
    assert result['paper']['sha256']==digest(paper)
    assert result['artifacts'][0]['sha256']==digest(table)


def test_malformed_handoff_is_rejected_as_an_input_error(bundle):
    _, out, row = bundle
    row['handoff'] = []
    (out / 'p1.json').write_text(json.dumps(row))
    with pytest.raises(ValueError, match='handoff|Handoff'):
        intake.load_intake(out, 'p1.json')


def test_export_existing_screening_reuses_bytes_without_rerunning_agents(bundle, tmp_path):
    source, original, row = bundle
    row.pop('handoff')
    (original / 'p1.json').write_text(json.dumps(row))
    exported = tmp_path / 'exported'
    path = intake.export_handoff(original, 'p1.json', source, exported, artifact_root=source)
    shutil.rmtree(source)
    item = intake.load_intake(path)
    assert item.source_verified and item.handoff['artifacts']
    assert item.record['record_id'] == row['record']['record_id']
