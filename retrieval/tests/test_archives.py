import hashlib
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from core.archives import unpack_data_files


def make_zip(entries):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name,body in entries.items():z.writestr(name,body)
    return out.getvalue()


def test_archive_members_preserve_raw_bytes_and_provenance(tmp_path):
    archive=tmp_path/'original.zip'
    raw=b'id,day,load\np1,0,100\n'
    archive.write_bytes(make_zip({'release/data/raw.csv':raw,'release/run.py':b'print(1)'}))
    result=unpack_data_files(archive,tmp_path/'members',source_url='https://zenodo.org/data.zip')
    assert len(result['artifacts'])==1
    item=result['artifacts'][0]
    assert (tmp_path/'members'/item['file']).read_bytes()==raw
    assert item['sha256']==hashlib.sha256(raw).hexdigest()
    assert item['archive_member']=='release/data/raw.csv'
    assert item['archive_source_url']=='https://zenodo.org/data.zip'


def test_path_traversal_and_archive_bombs_are_not_extracted(tmp_path):
    archive=tmp_path/'bad.zip'
    archive.write_bytes(make_zip({'../outside.csv':b'a,b\n1,2\n','huge.csv':b'a,b\n'+b'1,2\n'*100}))
    result=unpack_data_files(archive,tmp_path/'members',source_url='https://zenodo.org/data.zip',max_bytes=20)
    assert result['warnings']
    assert not (tmp_path/'outside.csv').exists()
    assert not result['artifacts']


def test_code_only_archive_has_no_data_success(tmp_path):
    archive=tmp_path/'code.zip';archive.write_bytes(make_zip({'README.md':b'Data later','analysis.py':b'pass'}))
    result=unpack_data_files(archive,tmp_path/'members',source_url='https://zenodo.org/data.zip')
    assert result['artifacts']==[]
