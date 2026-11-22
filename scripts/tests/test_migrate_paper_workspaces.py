import hashlib
import json
from pathlib import Path

import pytest

from scripts.migrate_paper_workspaces import Migration
from KB.opkc import handoff


def sha(raw):return hashlib.sha256(raw).hexdigest()


def put(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value))


def workspace(tmp_path):
    desk=tmp_path/'desk'
    (desk/'inbox/p/data').mkdir(parents=True)
    (desk/'inbox/p/paper.md').write_text('Current paper')
    (desk/'inbox/p/data/raw.csv').write_text('Current data')
    put(desk/'inbox/papers.json',{'p':{'file':'p/paper.md'}})
    originals=[]
    for name in ('one','two'):
        run=desk/'runs'/name;wrapper=run/'data/p';inner=wrapper/'p'
        (inner/'data').mkdir(parents=True)
        paper=f'Paper snapshot {name}'.encode();raw=f'Data snapshot {name}'.encode()
        (inner/'paper.md').write_bytes(paper);(inner/'data/raw.csv').write_bytes(raw)
        item={'file':'p/data/raw.csv','source_url':'https://example.org/raw.csv','sha256':sha(raw),'size_bytes':len(raw)}
        put(inner/'datasets.json',{'paper_id':'p','doi':'10.1000/p','datasets':[item]})
        report={'status':'acquired','artifacts':[item]};put(inner/'acquisition.json',report)
        row={'doi':'10.1000/p','paper_id':'p','status':'screened','preparation':{'paper_id':'p'},
             'record':{'paper_id':'p','record_id':name,'paper':{'content_hash':'sha256:'+sha(paper)},
                       'data_access':{'sources':[{'status':'verified','location':{'file':item['file'],'sha256':sha(raw)}}]}},
             'data_acquisition':report}
        put(run/'p.json',row)
        originals.append(((run/'p.json').read_bytes(),paper,raw))
    return desk,originals


def snapshot(root):
    return {p.relative_to(root).as_posix():sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}


def test_plan_is_read_only(tmp_path):
    desk,_=workspace(tmp_path);before=snapshot(desk)
    assert Migration(desk).collect().report()['records']==2
    assert snapshot(desk)==before


def test_migration_preserves_variants_and_frozen_records_and_is_idempotent(tmp_path):
    desk,originals=workspace(tmp_path)
    migration=Migration(desk).collect();migration.apply()
    assert (desk/'inbox/p/data/raw.csv').read_text()=='Current data'
    for name,(screening,paper,raw) in zip(('one','two'),originals):
        folder=desk/'runs'/name/'p'
        assert (folder/'screening.json').read_bytes()==screening
        assert not (folder.parent/'p.json').exists() and not (folder.parent/'data').exists()
        row=json.loads(screening)
        assert json.loads((folder/'acquisition.json').read_text())==row['data_acquisition']
        assert (desk/'inbox/p/data'/f'{sha(raw)}-raw.csv').read_bytes()==raw
        assert (desk/'inbox/p/versions'/sha(paper)/'paper.md').read_bytes()==paper
        bundle=handoff.build(row,desk/'inbox',folder)
        assert handoff.read_verified(folder,bundle['paper'])==paper
        assert handoff.read_verified(folder,bundle['artifacts'][0])==raw
    before=snapshot(desk)
    again=Migration(desk).collect()
    assert not again.transfers and not again.writes
    again.apply();assert snapshot(desk)==before


def test_conflicting_screening_target_refuses_before_mutation(tmp_path):
    desk,_=workspace(tmp_path)
    put(desk/'runs/one/p/screening.json',{'record_id':'different'})
    before=snapshot(desk)
    with pytest.raises(ValueError,match='Conflicting destination'):Migration(desk).collect()
    assert snapshot(desk)==before


def test_pending_approval_blocks_migration(tmp_path):
    desk,_=workspace(tmp_path)
    put(desk/'runs/one/reports/paper_status_index.json',{'10.1000/p':{'processing_status':'kb_review_pending'}})
    before=snapshot(desk)
    with pytest.raises(ValueError,match='pending action approvals'):Migration(desk).collect()
    assert snapshot(desk)==before


def test_source_changed_after_planning_is_not_deleted(tmp_path):
    desk,_=workspace(tmp_path);migration=Migration(desk).collect()
    source=desk/'runs/one/p.json';source.write_text('changed')
    with pytest.raises(ValueError,match='Source changed'):migration.apply()
    assert source.read_text()=='changed' and not (source.parent/'p/screening.json').exists()


def test_pointer_reports_are_preserved_and_manifest_uses_frozen_report_metadata(tmp_path):
    desk,_=workspace(tmp_path)
    pointer='version https://git-lfs.github.com/spec/v1\noid sha256:'+'a'*64+'\nsize 100\n'
    for name in ('acquisition.json','datasets.json'):
        (desk/'runs/one/data/p/p'/name).write_text(pointer)
    (desk/'inbox/p/datasets.json').write_text(pointer)
    migration=Migration(desk).collect();assert migration.unreadable
    migration.apply()
    sidecar=json.loads((desk/'runs/one/p/acquisition.json').read_text())
    assert sidecar['status']=='acquired'
    assert any(p.read_text()==pointer for p in (desk/'runs/one/p/legacy_reports').glob('*'))
    assert json.loads((desk/'inbox/p/datasets.json').read_text())['datasets']
