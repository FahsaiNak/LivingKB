"""Supplementary data files supplied by a person (uploads/data requests)."""
import io
import json
import zipfile

from core.human_data import human_artifacts, open_requests, request_data_files, submit_data_file


def test_request_submit_and_list_as_artifacts(tmp_path):
    inbox = tmp_path / 'desk' / 'inbox'
    (inbox / 'p1').mkdir(parents=True)
    out = request_data_files(inbox, 'p1', '10.1/x', ['Data file S1'], 'tabulated data are in data file S1')
    assert out['status'] == 'awaiting_data_file' and '/uploads/data/open/p1.json' in out['request_file']
    assert not list((tmp_path / 'desk' / 'uploads' / 'open').glob('*.json'))   # PDF requests stay separate
    assert open_requests(inbox)[0]['files'] == [{'name': 'Data file S1', 'status': 'awaiting'}]

    upload = tmp_path / 'data_file_s1.zip'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('S1/Fig1a.xlsx', b'not really xlsx')
        archive.writestr('S1/readme.pdf', b'%PDF')
    upload.write_bytes(buffer.getvalue())
    result = submit_data_file(inbox, 'p1', upload, 'Curator', 'Data file S1')
    assert result['request_status'] == 'resolved' and len(result['files']) == 2
    assert not open_requests(inbox)
    done = json.loads((tmp_path / 'desk' / 'uploads' / 'data' / 'done' / 'p1.json').read_text())
    assert done['files'][0]['provided_by'] == 'Curator'
    artifacts = human_artifacts(inbox, 'p1')
    member = [a for a in artifacts if a['filename'] == 'Fig1a.xlsx'][0]
    assert member['data_candidate'] and member['discovered_from'] == 'human_upload'
    assert member['source_url'].startswith('human-upload://p1/')
    assert not [a for a in artifacts if a['filename'] == 'data_file_s1.zip'][0]['data_candidate']
