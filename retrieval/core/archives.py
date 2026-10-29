"""Bounded extraction of data members only. Repository code is never executed."""
import gzip
import bz2
import hashlib
import io
import stat
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from .datasets import DATA_SUFFIXES, _validate_file
from .data_links import repository_data_path, documentation_data_links, data_path_priority


def unpack_data_files(archive_path, destination, source_url, max_bytes=500_000_000, max_members=5000, original_filename=None):
    archive_path, destination = Path(archive_path), Path(destination)
    artifacts, warnings, consumed, related = [], [], 0, []
    destination.mkdir(parents=True, exist_ok=True)
    def save(name, size, read, symlink=False):
        nonlocal consumed
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or '\\' in name or symlink:
            warnings.append(f"unsafe archive member rejected: {name}")
            return
        if path.name.lower().startswith('readme') and size <= 1_000_000:
            documentation = read(1_000_001)
            if len(documentation) <= 1_000_000:
                related.extend(documentation_data_links(documentation.decode('utf-8', errors='replace')))
            return
        if not repository_data_path(name):
            return
        if path.suffix.lower() not in DATA_SUFFIXES - {'.zip', '.gz', '.bz2'} or path.name.lower().startswith(('readme','license','requirements')):
            return
        if size > max_bytes - consumed:
            warnings.append(f"archive byte budget exceeded: {name}")
            return
        body = read(max_bytes - consumed + 1)
        if len(body) > max_bytes - consumed:
            warnings.append(f"archive byte budget exceeded: {name}")
            return
        try:
            _validate_file(body, '', path.name)
        except (ValueError, UnicodeError) as exc:
            warnings.append(f"invalid data member {name}: {exc}")
            return
        target = destination.joinpath(*path.parts)
        if not target.resolve().is_relative_to(destination.resolve()):
            warnings.append(f"unsafe archive member rejected: {name}")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        consumed += len(body)
        artifacts.append({'file':target.relative_to(destination).as_posix(),'filename':path.name,
            'size_bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),
            'archive_member':name,'archive_source_url':source_url,'data_candidate':True,'contents_verified':False})
    if zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path) as archive:
            members=sorted(archive.infolist(), key=lambda member: data_path_priority(member.filename))
            for member in members[:max_members]:
                if member.is_dir():continue
                with archive.open(member) as stream:
                    save(member.filename,member.file_size,stream.read,
                         stat.S_ISLNK(member.external_attr >> 16))
            if len(members)>max_members:warnings.append('archive member budget exceeded')
    elif tarfile.is_tarfile(archive_path):
        with tarfile.open(archive_path) as archive:
            for i,member in enumerate(archive):
                if i>=max_members:warnings.append('archive member budget exceeded');break
                if not member.isfile():continue
                with archive.extractfile(member) as stream:
                    save(member.name,member.size,stream.read,member.issym() or member.islnk())
    elif archive_path.suffix.lower() in ('.gz','.bz2'):
        name=Path(original_filename or archive_path.name).stem
        with (bz2.open if archive_path.suffix.lower()=='.bz2' else gzip.open)(archive_path,'rb') as stream:
            save(name,0,stream.read)
    else:
        raise ValueError('unsupported archive format')
    return {'artifacts':artifacts,'warnings':warnings,'related_sources':list(dict.fromkeys(related))}
