"""Find paper-linked data and preserve original bytes; never execute repository code."""
import csv
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from .http import check_public_url
from .data_links import canonical_url, download_filename
from .data_providers import inspect_source
from .retrieve import _now

DATA_SUFFIXES = {".csv", ".tsv", ".json", ".xlsx", ".xls", ".rds", ".rda", ".rdata", ".zip", ".gz", ".bz2", ".txt", ".pdf", ".docx"}


def _paper(deps, paper_id):
    if paper_id in getattr(deps, "acquisition_papers", {}):
        return deps.acquisition_papers[paper_id]
    index = json.loads((deps.inbox / "papers.json").read_text())
    if paper_id not in index:
        raise ValueError("paper must be delivered before discovering datasets")
    return index[paper_id]


def _json(deps, url):
    status, _, body = deps.http.get_public(url, max_bytes=8_000_000)
    if status != 200:
        raise ValueError(f"repository listing HTTP {status}")
    return json.loads(body)


def _candidate(deps, paper_id, url, filename, source, revision=None):
    check_public_url(url, resolve=False)
    if Path(filename).name.lower().startswith(("readme", "license", "requirements")):
        return None
    if Path(filename).suffix.lower() not in DATA_SUFFIXES:
        return None
    item = {"url": url, "filename": Path(filename).name, "discovered_from": source,
            "repository_revision": revision}
    deps.data_candidates.setdefault(paper_id, {})[url] = item
    return item


def discover_data_sources(deps, paper_id, url=None):
    """List paper links, or inspect one linked GitHub/Zenodo source for candidate data files."""
    meta = _paper(deps, paper_id)
    text = (deps.inbox / meta["file"]).read_text(encoding="utf-8")
    sources = deps.data_sources.setdefault(paper_id, set())
    for link in meta.get("data_source_urls", re.findall(r"https?://[^\s<>\"']+", text)) + meta.get("supplement_urls", []):
        link = canonical_url(link)
        try:
            check_public_url(link, resolve=False)
        except ValueError:
            continue
        sources.add(link)
        _candidate(deps, paper_id, link, download_filename(link), link)
    if url is None:
        return {"sources": sorted(sources),
                "candidates": list(deps.data_candidates.get(paper_id, {}).values())[:60]}
    if url not in sources:
        raise ValueError("source URL was not discovered in this paper")
    listing = inspect_source(deps, url, DATA_SUFFIXES)
    candidates, errors = [], []
    for entry in listing["candidates"]:
        try:
            item = _candidate(deps, paper_id, entry["url"], entry["filename"], url, entry.get("revision"))
        except ValueError as exc:
            errors.append({"stage":"candidate", "url":entry["url"], "discovered_from":url, "error":str(exc)})
            continue
        if item:
            candidates.append(item)
    accepted = []
    for link in listing.get("related_sources", []):
        link = canonical_url(link)
        try:
            check_public_url(link, resolve=False)
        except ValueError:
            continue
        sources.add(link)
        _candidate(deps, paper_id, link, download_filename(link), url)
        accepted.append(link)
    return {**listing, "source": url, "candidates": candidates, "related_sources": sorted(set(accepted)), "source_errors": errors}


def _validate_file(body, ctype, filename):
    prefix = body.lstrip()[:512].lower()
    if "html" in ctype.lower() or prefix.startswith((b"<!doctype html", b"<html")):
        raise ValueError("HTML landing page is not a dataset")
    if not body:
        raise ValueError("empty data file")
    suffix = Path(filename).suffix.lower()
    if suffix in (".xlsx", ".zip") and not body.startswith(b"PK"):
        raise ValueError("file signature does not match ZIP/XLSX")
    if suffix in (".xlsx", ".zip") and not zipfile.is_zipfile(io.BytesIO(body)):
        raise ValueError("invalid ZIP/XLSX archive")
    if suffix == ".xls" and not body.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ValueError("file signature does not match XLS")
    if suffix == ".gz" and not body.startswith(b"\x1f\x8b"):
        raise ValueError("file signature does not match gzip")
    if suffix == ".pdf" and not body.startswith(b"%PDF"):
        raise ValueError("file signature does not match PDF")
    if suffix == ".json":
        json.loads(body)
    if suffix in (".csv", ".tsv"):
        sample = body[:65536]
        encoding = "utf-16" if sample.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        try:
            text = sample.decode(encoding)
        except UnicodeError:
            text = sample.decode("cp1252")
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
        rows = csv.reader(io.StringIO(text), dialect)
        header = next(rows, [])
        if not header or next(rows, None) is None:
            raise ValueError("data file lacks a tabular header and records")


def _download_candidate(deps, url, candidate, doi, limit):
    status, ctype, body = deps.http.get_public(url, max_bytes=limit)
    if status == 404 and url.startswith('https://codeload.github.com/') and url.endswith('/zip/main'):
        alternative = url.removesuffix('/main') + '/master'
        status, ctype, body = deps.http.get_public(alternative, max_bytes=limit)
        if status == 200:
            url = alternative
    try:
        if status != 200:
            raise ValueError(f"dataset HTTP {status}")
        _validate_file(body, ctype, candidate["filename"])
        return ctype, body, url
    except ValueError as original:
        # PMC's HTML download surface can fail while the official anonymous cloud file exists.
        pmc = re.search(r"/articles/(PMC[0-9]+)/bin/", urlsplit(url).path)
        if urlsplit(url).hostname != "pmc.ncbi.nlm.nih.gov" or not pmc:
            raise
        from xml.etree import ElementTree as ET
        from .sources import normalize_doi
        root = "https://pmc-oa-opendata.s3.amazonaws.com/"
        status, _, listing = deps.http.get_public(root + f"?list-type=2&prefix={pmc[1]}.&delimiter=/", max_bytes=1_000_000)
        if status != 200:
            raise original
        prefixes = [n.text for n in ET.fromstring(listing).findall('.//{*}CommonPrefixes/{*}Prefix')]
        for prefix in prefixes:
            if not re.fullmatch(re.escape(pmc[1]) + r"\.[0-9]+/", prefix or ''):
                continue
            metadata = _json(deps, root + prefix + prefix.rstrip('/') + '.json')
            if normalize_doi(metadata.get('doi')) != normalize_doi(doi):
                continue
            for link in metadata.get('media_urls', []):
                link = link.replace('s3://pmc-oa-opendata/', root, 1)
                if download_filename(link) != candidate['filename']:
                    continue
                status, ctype, body = deps.http.get_public(link, max_bytes=limit)
                if status == 200:
                    _validate_file(body, ctype, candidate['filename'])
                    return ctype, body, link
        raise original


def retrieve_dataset(deps, paper_id, url):
    """Download a discovered candidate, with per-run count/byte caps and immutable provenance."""
    meta = _paper(deps, paper_id)
    candidate = deps.data_candidates.get(paper_id, {}).get(url)
    if not candidate:
        raise ValueError("URL must be a discovered data file candidate")
    folder = deps.inbox / paper_id
    manifest_path = folder / "datasets.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"paper_id": paper_id, "doi": meta["doi"], "datasets": []}
    for item in manifest["datasets"]:
        if item["source_url"] == url:
            path=(deps.inbox/item['file']).resolve()
            if (path.is_relative_to(folder.resolve()) and path.is_file() and
                    hashlib.sha256(path.read_bytes()).hexdigest()==item['sha256']):
                return {"downloaded": True, "already_downloaded": True, **item}
    manifest['datasets']=[item for item in manifest['datasets'] if item['source_url']!=url]
    all_items = manifest['datasets']
    if len(all_items) >= deps.domain.max_datasets:
        raise ValueError("dataset file budget reached")
    remaining = getattr(deps.domain, "max_total_dataset_bytes", 100_000_000) - sum(d["size_bytes"] for d in all_items)
    limit = min(deps.domain.max_dataset_bytes, remaining)
    if limit <= 0:
        raise ValueError("dataset byte budget reached")
    ctype, body, download_url = _download_candidate(deps, url, candidate, meta['doi'], limit)
    data_candidate, warnings = True, []
    if Path(candidate["filename"]).suffix.lower() == ".zip":
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            data_candidate = any(Path(i.filename).suffix.lower() in
                (DATA_SUFFIXES - {".zip", ".txt"}) for i in archive.infolist() if not i.is_dir())
        if not data_candidate:
            warnings.append("Archive has no recognized raw-data files. Acquisition of empirical data is unverified; inspect related/latest sources.")
    name = hashlib.sha256(body).hexdigest() + "-" + re.sub(r"[^a-zA-Z0-9._-]", "_", candidate["filename"])[-160:]
    target = folder / "data" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    item = {"source_url": url, "download_url": download_url, "file": target.relative_to(deps.inbox).as_posix(),
            "filename": candidate["filename"], "media_type": ctype, "size_bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(), "retrieved_at": _now(),
            "discovered_from": candidate["discovered_from"],
            "repository_revision": (unquote(urlsplit(download_url).path).rsplit("/zip/", 1)[-1]
                if download_url.startswith("https://codeload.github.com/") else candidate["repository_revision"]),
            "data_candidate": data_candidate, "contents_verified": False, "warnings": warnings}
    manifest["datasets"].append(item)
    tmp = manifest_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)
    return {"downloaded": True, **item}
