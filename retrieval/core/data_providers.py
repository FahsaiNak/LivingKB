"""Public provider listings. Returned links are evidence, never executable instructions."""
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
from html import unescape

from .data_links import linked_urls, repository_data_path, documentation_data_links, download_filename, data_path_priority
import httpx


def _json(deps, url):
    status, _, body = deps.http.get_public(url, max_bytes=8_000_000)
    if status != 200:
        raise ValueError(f"repository listing HTTP {status}: {url}")
    return json.loads(body)


def inspect_source(deps, url, suffixes):
    parsed = urlsplit(url)
    parts = parsed.path.strip("/").split("/")
    candidates, related, truncated = [], [], False
    cap = getattr(deps.domain, "max_data_candidates", 512)
    def add(link, filename, revision=None):
        if Path(filename).suffix.lower() in suffixes:
            candidates.append({"url": link, "filename": filename, "revision": revision})
    if parsed.hostname == "github.com" and len(parts) >= 2:
        owner, repo = parts[0], parts[1].removesuffix(".git")
        api = f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
        default, revision = None, None
        try:
            default = _json(deps, api).get("default_branch", "main")
            ref = parts[3] if len(parts) >= 4 and parts[2] in ("tree", "blob") else default
            revision = _json(deps, api + "/commits/" + quote(ref, safe=""))["sha"]
            if not re.fullmatch(r"[0-9a-f]{40}", revision):
                raise ValueError("GitHub did not return an immutable commit SHA")
            tree = _json(deps, api + f"/git/trees/{revision}?recursive=1")
        except (ValueError, httpx.HTTPError):
            # Codeload remains public when the unauthenticated metadata API is rate limited.
            ref = parts[3] if len(parts) >= 4 and parts[2] in ("tree", "blob") else None
            refs = [revision or ref or default or "main"]
            return {"candidates": [{"url": f"https://codeload.github.com/{owner}/{repo}/zip/{quote(r, safe='')}",
                     "filename": f"{repo}-{r}.zip", "revision": r} for r in refs],
                    "related_sources": [], "truncated": False, "listing_fallback": "codeload"}
        prefix = "/".join(parts[4:]) if len(parts) > 4 else ""
        for entry in tree.get("tree", []):
            if entry.get("type") != "blob" or entry.get("mode") == "120000":
                continue
            path = entry["path"]
            raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{revision}/{quote(path, safe='/')}"
            if path.lower() in ("readme.md", "readme.txt", "readme.rst"):
                related.append(raw)
            if prefix and not (path == prefix or path.startswith(prefix.rstrip('/') + '/')):
                continue
            if repository_data_path(path):
                add(raw, path, revision)
        candidates.sort(key=lambda item: data_path_priority(urlsplit(item["url"]).path))
        truncated = bool(tree.get("truncated")) or len(candidates) > cap
        if not candidates and ref != default:
            related.append(f"https://github.com/{owner}/{repo}/tree/{default}")
        return {"candidates": candidates[:cap], "related_sources": related,
                "repository_revision": revision, "truncated": truncated}
    if parsed.hostname == "zenodo.org" and len(parts) >= 2 and parts[0] in ("record", "records"):
        endpoint = f"https://zenodo.org/api/records/{quote(parts[1], safe='')}"
        if parts[-1] == "latest":
            endpoint += "/versions/latest"
        record = _json(deps, endpoint)
        for entry in record.get("files", []):
            links = entry.get("links", {})
            link = links.get("content") or links.get("self")
            if link:
                add(link, entry.get("key", ""), str(record.get("id", parts[1])))
        related = [r.get("identifier", "") for r in record.get("metadata", {}).get("related_identifiers", [])
                   if r.get("scheme") == "url" and r.get("relation") in (None,"isSupplementTo","isIdenticalTo","isVersionOf","isNewVersionOf","isPreviousVersionOf")]
        if record.get("links", {}).get("latest_html"):
            related.append(record["links"]["latest_html"])
        return {"record_id": str(record.get("id", parts[1])), "candidates": candidates[:cap],
                "related_sources": related, "truncated": len(candidates) > cap}
    if parsed.hostname in ("figshare.com", "www.figshare.com"):
        ids = [p for p in parts if p.isdigit()]
        if ids:
            record = _json(deps, f"https://api.figshare.com/v2/articles/{ids[-1]}")
            for entry in record.get("files", []):
                add(entry["download_url"], entry["name"], str(record.get("version", "")))
            return {"candidates": candidates[:cap], "related_sources": [], "truncated": len(candidates) > cap}
    if parsed.hostname == "data.caltech.edu" and len(parts) >= 2 and parts[0] == "records":
        try:
            record = _json(deps, f"https://data.caltech.edu/api/records/{parts[1]}")
            files = record.get("files", {}).get("entries", {})
            for entry in files.values():
                link = entry.get("links", {}).get("content")
                if link:
                    add(link, entry.get("key", ""), str(record.get("id", parts[1])))
            return {"candidates": candidates[:cap], "related_sources": [], "truncated": len(candidates) > cap}
        except ValueError:
            pass  # older numeric record URLs redirect through the public landing page
    status, ctype, body = deps.http.get_public(url, max_bytes=8_000_000)
    if status != 200:
        raise ValueError(f"source page HTTP {status}: {url}")
    if not ("text" in ctype or "html" in ctype or parsed.path.lower().endswith((".md", ".rst"))):
        raise ValueError("source has no supported listing or readable documentation")
    text = body.decode("utf-8", errors="replace")
    if any(marker in text.lower() for marker in ('recaptcha', '_fs-ch-', 'verify you are human', 'checking your browser')):
        raise ValueError('public source page returned a browser challenge; data accessibility unresolved')
    canonical = re.search(r'<link[^>]*rel=[\"\']canonical[\"\'][^>]*href=[\"\']([^\"\']+)', text, re.I)
    base = unescape(canonical[1]) if canonical else url
    links = documentation_data_links(text) if parsed.hostname == "raw.githubusercontent.com" else linked_urls(text, base)
    for link in links:
        path = urlsplit(link).path.lower()
        filename = download_filename(link)
        if Path(filename).suffix in suffixes:
            add(link, filename)
        elif ((urlsplit(link).hostname == "github.com" and len(path.strip('/').split('/')) >= 2
               and (len(path.strip('/').split('/')) == 2 or path.strip('/').split('/')[2] in ('tree','blob')))
              or (urlsplit(link).hostname == "zenodo.org" and path.startswith(('/records/','/record/','/doi/')))
              or (urlsplit(link).hostname == 'figshare.com' and '/articles/' in path)
              or (urlsplit(link).hostname == 'data.caltech.edu' and re.fullmatch(r'/(?:api/)?records/[^/]+/?', path))
              or (urlsplit(link).hostname == parsed.hostname and re.search(r"/(?:data|supplements?|downloads?)(?:/|$)", path))):
            related.append(link)
    return {"candidates": candidates[:cap], "related_sources": list(dict.fromkeys(related))[:cap],
            "truncated": len(candidates) > cap or len(related) > cap}
