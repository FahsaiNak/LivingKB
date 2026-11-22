#!/usr/bin/env python3
"""Consolidate raw paper files into inbox/ and assessments into run/<paper_id>/.

Dry run by default. Stop retrieval/screening/action writers before --apply.
Original screening bytes are retained. Differing raw snapshots get hash-based
names; no target is overwritten without first retaining its original bytes.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO))
from KB.opkc import desk_layout


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Migration:
    def __init__(self,desk):
        self.desk=Path(desk).resolve()
        self.inbox=self.desk/'inbox'
        self.transfers=[]
        self.destinations={}
        self.targets={}
        self.writes={}
        self.records=0
        self.manifests={}
        self.unreadable=[]

    def retain(self,source,target,*,variants=False,remove=True):
        source,target=Path(source),Path(target)
        if source.is_symlink() or not source.resolve().is_relative_to(self.desk) or not target.resolve().is_relative_to(self.desk):
            raise ValueError(f'Path outside the desk or source symlink: {source}')
        sha=digest(source)
        existing=self.targets.get(target)
        if existing is None and target.is_file():existing=digest(target)
        if existing is not None and existing!=sha:
            if not variants:raise ValueError(f'Conflicting destination: {target}')
            target=target.with_name(f'{sha}-{target.name}')
            existing=self.targets.get(target)
            if existing is None and target.is_file():existing=digest(target)
            if existing is not None and existing!=sha:raise ValueError(f'Conflicting snapshot: {target}')
        self.targets[target]=sha
        self.transfers.append((source,target,sha,remove))
        self.destinations[source]=target
        return target

    def write(self,path,value):
        path=Path(path)
        raw=(json.dumps(value,indent=2)+'\n').encode()
        if path.is_file():
            try:
                if json.loads(path.read_text())==value:return
            except ValueError:pass
            if path.name!='datasets.json':raise ValueError(f'Conflicting metadata: {path}')
        self.writes[path]=(raw,digest(path) if path.exists() else None)

    def collect(self):
        for run in sorted((self.desk/'runs').glob('*')):
            if not run.is_dir() or run.name=='legacy':continue  # frozen synthetic demo
            scopes={}
            acquisition={}
            handled=set()
            indices=[p for p in (run/'reports/paper_status_index.json',run/'paper_status_index.json') if p.exists()]
            for index in indices:
                entries=json.loads(index.read_text())
                if any(e.get('processing_status') in {'kb_review_pending','kb_application_pending'} for e in entries.values()):
                    raise ValueError(f'{run}: finish or reject pending action approvals before moving files')
            for path in desk_layout.entry_files(run):
                row=json.loads(path.read_text())
                if not isinstance(row,dict) or not ({'record','record_id'} & row.keys() or 'status' in row and 'doi' in row):continue
                pid=desk_layout.record_id(path)
                target=run/pid/desk_layout.SCREENING
                if path!=target:
                    self.retain(path,target)
                    self.records+=1
                resolved=(row.get('preparation') or {}).get('paper_id') or (row.get('record') or {}).get('paper_id') or pid
                scopes.setdefault(resolved,[]).append(run/pid)
                report=row.get('data_acquisition')
                original=run/'data'/resolved/resolved/'acquisition.json'
                if isinstance(report,dict):
                    acquisition[resolved]={'doi':row.get('doi'),**report}
                    try:native=json.loads(original.read_text()) if original.is_file() else None
                    except ValueError:native=None;self.unreadable.append(str(original))
                    if native==report:
                        self.retain(original,run/pid/'acquisition.json');handled.add(original)
                    else:self.write(run/pid/'acquisition.json',report)
                bundle=row.get('handoff') or {}
                for item in [bundle.get('paper'),*bundle.get('artifacts',[])]:
                    if not item:continue
                    source=path.parent/item['path']
                    if source.is_file() and source!=target.parent/item['path']:
                        self.retain(source,target.parent/item['path']);handled.add(source)
            for wrapper in sorted((run/'data').glob('*')):
                if not wrapper.is_dir():continue
                pid=wrapper.name;inner=wrapper/pid
                for source in sorted(p for p in wrapper.rglob('*') if p.is_file()):
                    if source in handled:continue
                    sha=digest(source)
                    if source==inner/'acquisition.json':
                        for scope in scopes.get(pid,[run/pid]):
                            target=scope/'acquisition.json'
                            if target in self.writes:target=scope/'legacy_reports'/f'{sha}-acquisition.json'
                            self.retain(source,target,variants=True)
                    elif source==inner/'datasets.json':
                        self.retain(source,self.inbox/pid/'versions'/sha/source.name)
                        try:manifest=json.loads(source.read_text())
                        except ValueError:
                            self.unreadable.append(str(source))
                            report=acquisition.get(pid,{})
                            manifest={'paper_id':pid,'doi':report.get('doi'),'datasets':[
                                item for item in report.get('artifacts',[]) if item.get('source_url') and not item.get('archive_member')]}
                        self.manifests.setdefault(pid,[]).append((wrapper,manifest))
                    elif source.is_relative_to(inner/'data'):
                        self.retain(source,self.inbox/pid/'data'/source.relative_to(inner/'data'),variants=True)
                    else:
                        target=self.inbox/pid/source.name
                        if source.parent!=inner or target.exists() and digest(target)!=sha:
                            target=self.inbox/pid/'versions'/sha/source.name
                        self.retain(source,target)
            for source in (run/'evidence').glob('*'):
                if source.is_file() and source not in handled:
                    self.retain(source,run/'reports/unassigned_evidence'/source.name,variants=True)
        for pid,incoming in self.manifests.items():
            path=self.inbox/pid/'datasets.json'
            empty={'paper_id':pid,'doi':incoming[0][1].get('doi'),'datasets':[]}
            try:current=json.loads(path.read_text()) if path.exists() else empty
            except ValueError:current=empty;self.unreadable.append(str(path))
            entries=list(current['datasets'])
            for root,manifest in incoming:
                for item in manifest['datasets']:
                    source=root/item['file']
                    dest=self.destinations.get(source)
                    entries.append({**item,**({'file':dest.relative_to(self.inbox).as_posix()} if dest else {})})
            unique={}
            for item in entries:
                key=(item.get('source_url'),item.get('sha256'))
                path_to_data=self.inbox/item['file']
                # Prefer an available, hash-verified snapshot over a placeholder.
                sha=self.targets.get(path_to_data) or (digest(path_to_data) if path_to_data.is_file() else None)
                if key not in unique or sha==item.get('sha256'):unique[key]=item
            updated={**current,'datasets':list(unique.values())}
            if path.exists():self.retain(path,self.inbox/pid/'versions'/digest(path)/path.name,remove=False)
            self.write(path,updated)
        return self

    def report(self):
        return {'records':self.records,'transfers':[
            {'source':str(src.relative_to(self.desk)),'target':str(dst.relative_to(self.desk)),
             'sha256':sha,'remove_source':remove} for src,dst,sha,remove in self.transfers],
             'metadata_updates':[str(p.relative_to(self.desk)) for p in self.writes],
             'unreadable_manifests':self.unreadable}

    def apply(self):
        # Validate the complete plan before deleting or rewriting any source.
        for source,target,sha,_ in self.transfers:
            if digest(source)!=sha:raise ValueError(f'Source changed: {source}')
            if target.exists() and digest(target)!=sha:raise ValueError(f'Target changed: {target}')
        for path,(_,before) in self.writes.items():
            if (digest(path) if path.exists() else None)!=before:raise ValueError(f'Metadata changed: {path}')
        for source,target,sha,_ in self.transfers:
            target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists():shutil.copyfile(source,target)
            if digest(target)!=sha:raise ValueError(f'Copy hash mismatch: {target}')
        for path,(raw,_) in self.writes.items():
            path.parent.mkdir(parents=True,exist_ok=True)
            temporary=path.with_name(path.name+'.workspace-tmp')
            temporary.write_bytes(raw);temporary.replace(path)
        for source,_,sha,remove in self.transfers:
            if remove and source.exists():
                if digest(source)!=sha:raise ValueError(f'Source changed during migration: {source}')
                source.unlink()
        for run in (self.desk/'runs').glob('*'):
            for old in (run/'data',run/'evidence'):
                if old.is_dir():
                    for folder in sorted([p for p in old.rglob('*') if p.is_dir()],key=lambda p:len(p.parts),reverse=True)+[old]:
                        if not any(folder.iterdir()):folder.rmdir()
            moves=[item for item in self.report()['transfers'] if item['source'].startswith(f'runs/{run.name}/')]
            if moves:
                path=run/'reports/workspace_migration.json';path.parent.mkdir(parents=True,exist_ok=True)
                previous=json.loads(path.read_text()) if path.exists() else []
                path.write_text(json.dumps(previous+moves,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--desk',type=Path,default=REPO/'desk')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    migration=Migration(args.desk).collect()
    if args.apply:migration.apply()
    print(json.dumps(migration.report(),indent=2))


if __name__=='__main__':main()
