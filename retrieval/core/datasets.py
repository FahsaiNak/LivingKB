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
from .retrieve import _now

DATA_SUFFIXES = {".csv", ".tsv", ".json", ".xlsx", ".xls", ".rds", ".rda", ".zip", ".gz", ".txt"}


def _paper(deps, paper_id):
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
    for link in re.findall(r"https?://[^\s<>\"']+", text) + meta.get("supplement_urls", []):
        link = link.rstrip(").,;]")
        zenodo = re.fullmatch(r"https?://(?:dx\.)?doi\.org/10\.5281/zenodo\.(\d+)", link, re.I)
        if zenodo:
            link = f"https://zenodo.org/records/{zenodo.group(1)}"
        try:
            check_public_url(link, resolve=False)
        except ValueError:
            continue
        sources.add(link)
        _candidate(deps, paper_id, link, unquote(urlsplit(link).path).split("/")[-1], link)
    if url is None:
        return {"sources": sorted(sources),
                "candidates": list(deps.data_candidates.get(paper_id, {}).values())[:60]}
    if url not in sources:
        raise ValueError("source URL was not discovered in this paper")
    parsed = urlsplit(url)
    parts = parsed.path.strip("/").split("/")
    candidates = []
    if parsed.hostname == "github.com" and len(parts) >= 2:
        owner, repo = parts[:2]
        api = f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
        default = _json(deps, api).get("default_branch", "main")
        ref = parts[3] if len(parts) >= 4 and parts[2] in ("tree", "blob") else default
        revision = _json(deps, api + "/commits/" + quote(ref, safe=""))["sha"]
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("GitHub did not return an immutable commit SHA")
        tree = _json(deps, api + f"/git/trees/{revision}?recursive=1")
        for entry in tree.get("tree", []):
            if entry.get("type") != "blob" or entry.get("mode") == "120000":
                continue
            path = entry["path"]
            raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{revision}/{quote(path, safe='/')}"
            item = _candidate(deps, paper_id, raw, path, url, revision)
            if item:
                candidates.append(item)
            if len(candidates) >= 60:
                break
        return {"source": url, "repository_revision": revision, "candidates": candidates,
                "truncated": bool(tree.get("truncated")) or len(candidates) == 60}
    if parsed.hostname == "zenodo.org" and len(parts) >= 2 and parts[0] in ("record", "records"):
        endpoint = f"https://zenodo.org/api/records/{quote(parts[1], safe='')}"
        if parts[-1] == "latest":
            endpoint += "/versions/latest"
        record = _json(deps, endpoint)
        for entry in record.get("files", [])[:60]:
            links = entry.get("links", {})
            link = links.get("content") or links.get("self")
            if link:
                item = _candidate(deps, paper_id, link, entry.get("key", ""), url, str(record.get("id", parts[1])))
                if item:
                    candidates.append(item)
        related = [r.get("identifier", "") for r in record.get("metadata", {}).get("related_identifiers", [])
                   if r.get("scheme") == "url"]
        if record.get("links", {}).get("latest_html"):
            related.append(record["links"]["latest_html"])
        accepted = []
        for link in related:
            try:
                check_public_url(link, resolve=False)
            except ValueError:
                continue
            sources.add(link)
            accepted.append(link)
        return {"source": url, "record_id": str(record.get("id", parts[1])), "candidates": candidates,
                "related_sources": sorted(set(accepted))}
    return {"source": url, "candidates": list(deps.data_candidates.get(paper_id, {}).values())[:60],
            "note": "Only explicit data-file links, GitHub and Zenodo listings are supported."}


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
    if suffix == ".json":
        json.loads(body)
    if suffix in (".csv", ".tsv"):
        rows = csv.reader(io.StringIO(body.decode("utf-8-sig")), delimiter="\t" if suffix == ".tsv" else ",")
        header = next(rows, [])
        if len(header) < 2 or next(rows, None) is None:
            raise ValueError("data file lacks a tabular header and records")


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
            return {"downloaded": True, "already_downloaded": True, **item}
    all_items = [d for f in deps.inbox.glob("*/datasets.json") for d in json.loads(f.read_text())["datasets"]]
    if len(all_items) >= deps.domain.max_datasets:
        raise ValueError("dataset file budget reached")
    remaining = getattr(deps.domain, "max_total_dataset_bytes", 100_000_000) - sum(d["size_bytes"] for d in all_items)
    limit = min(deps.domain.max_dataset_bytes, remaining)
    if limit <= 0:
        raise ValueError("dataset byte budget reached")
    status, ctype, body = deps.http.get_public(url, max_bytes=limit)
    if status != 200:
        raise ValueError(f"dataset HTTP {status}")
    _validate_file(body, ctype, candidate["filename"])
    data_candidate, warnings = True, []
    if Path(candidate["filename"]).suffix.lower() == ".zip":
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            data_candidate = any(Path(i.filename).suffix.lower() in
                (DATA_SUFFIXES - {".zip", ".txt"}) for i in archive.infolist() if not i.is_dir())
        if not data_candidate:
            warnings.append("Archive has no recognized raw-data files. Acquisition of empirical data is unverified; inspect related/latest sources.")
    name = hashlib.sha256(url.encode()).hexdigest()[:16] + "-" + re.sub(r"[^a-zA-Z0-9._-]", "_", candidate["filename"])[-160:]
    target = folder / "data" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    item = {"source_url": url, "file": target.relative_to(deps.inbox).as_posix(),
            "filename": candidate["filename"], "media_type": ctype, "size_bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(), "retrieved_at": _now(),
            "discovered_from": candidate["discovered_from"],
            "repository_revision": candidate["repository_revision"],
            "data_candidate": data_candidate, "contents_verified": False, "warnings": warnings}
    manifest["datasets"].append(item)
    tmp = manifest_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)
    return {"downloaded": True, **item}
