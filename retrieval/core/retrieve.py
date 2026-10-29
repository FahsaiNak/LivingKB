"""Fetch one paper, convert it, check it, and write the screener's two files.

Routes, best first:
  jats_pmc       structured XML from Europe PMC (open-access journal papers)
  jats_preprint  structured XML from bioRxiv/medRxiv (latest posted version)
  pdf            an open-access PDF (publisher or preprint server), via pymupdf4llm

Output, per the screening interface contract:
  inbox/<paper_id>/paper.md
  inbox/<paper_id>/<paper_id>.meta.json
  inbox/papers.json          index in the shape screening/core/paper.py loads
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin

from . import convert, sources, validate

ROUTES = ("jats_pmc", "jats_preprint", "pdf")


def paper_id_for(doi):
    """'10.1101/2020.03.09.20032896' -> '10_1101_2020_03_09_20032896' (safe as a file name)."""
    return re.sub(r"[^a-z0-9]+", "_", sources.normalize_doi(doi)).strip("_")


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def available_routes(http, doi, rec):
    """Which routes could work for this paper, with the URL each would use."""
    out = {}
    if rec and rec.get("pmcid"):
        out["jats_pmc"] = rec["pmcid"]
    versions = sources.preprint_versions(http, doi)
    if versions and versions[-1].get("jats_url"):
        out["jats_preprint"] = versions[-1]["jats_url"]
    pdfs = list((rec or {}).get("pdf_urls") or [])
    oa, _ = sources.openalex_work(http, doi)
    if oa and oa.get("pdf_url") and oa["pdf_url"] not in pdfs:
        pdfs.append(oa["pdf_url"])
    if rec and rec.get("pmcid"):  # Europe PMC renders a PDF for many PMC articles
        pdfs.append(f"https://europepmc.org/articles/{rec['pmcid']}?pdf=render")
    if pdfs:
        out["pdf"] = list(dict.fromkeys(pdfs))  # every candidate URL, tried in order
    return out, versions, oa


def _convert(http, route, url, title, workdir):
    if route == "jats_pmc":  # Europe PMC, then NCBI
        body = sources.epmc_fulltext_xml(http, url)
        if body is None:
            return None, f"no PMC XML with a body for {url} (Europe PMC or NCBI)"
        return convert.jats_to_markdown(body), None
    if route == "pdf":  # several candidate URLs; publishers often refuse scripted downloads
        errors = []
        for u in url:
            try:
                status, ctype, body = http.get(u)
            except Exception as e:  # timeouts, TLS errors: try the next URL
                errors.append(f"{u}: {type(e).__name__}")
                continue
            if status != 200 or not body.startswith(b"%PDF"):
                errors.append(f"HTTP {status} from {u}" if status != 200 else f"{u} is not a PDF")
                continue
            workdir.mkdir(parents=True, exist_ok=True)
            pdf = workdir / "source.pdf"
            pdf.write_bytes(body)
            conv = convert.pdf_to_markdown(pdf, title)
            conv.source_url = u
            return conv, None
        return None, "; ".join(errors)
    status, ctype, body = http.get(url)
    if status != 200:
        return None, f"HTTP {status} from {url}"
    if not body.lstrip().startswith(b"<"):
        return None, f"{url} did not return XML ({ctype})"
    return convert.jats_to_markdown(body), None


def retrieve(deps, doi, route="auto", related_versions=None):
    """Fetch, convert, validate and (if it passes) deliver one paper. Returns a report dict."""
    doi = sources.normalize_doi(doi)
    pid = paper_id_for(doi)
    rec = sources.epmc_by_doi(deps.http, doi)
    routes, versions, oa = available_routes(deps.http, doi, rec)
    title = (rec or {}).get("title") or (oa or {}).get("title") or doi
    report = {"doi": doi, "paper_id": pid, "title": title, "delivered": False,
              "routes_available": list(routes), "attempts": []}
    if not routes:
        report["reason"] = "no open full text found (no PMC XML, preprint XML or open PDF)"
        return report

    order = [r for r in ROUTES if r in routes] if route == "auto" else [route]
    for r in order:
        if r not in routes:
            report["attempts"].append({"route": r, "error": "route not available for this paper"})
            continue
        conv, err = _convert(deps.http, r, routes[r], title, deps.inbox / pid)
        if err:
            report["attempts"].append({"route": r, "error": err})
            continue
        issues, fid = validate.check_markdown(conv.markdown, conv.n_figures,
                                              reference_text=(rec or {}).get("abstract"))
        used = getattr(conv, "source_url", None) or routes[r]
        m = re.search(r"(10\.(?:1101|64898)/[\d.]+)", used) or re.search(r"/(\d{4}\.\d{2}\.\d{2}\.\d+)", used)
        if r == "pdf" and not sources.is_rxiv(doi) and "rxiv.org" in used:
            pre = (m.group(1) if sources.is_rxiv(m.group(1)) else "the preprint " + m.group(1)) if m else "unknown"
            issues.append(validate.Issue(
                "VERSION", "error", f"the open PDF is the preprint ({pre}), not this journal "
                f"version; retrieve the preprint DOI instead if that version is acceptable"))
        attempt = {"route": r, "fidelity": fid, "chars": len(conv.markdown),
                   "issues": [i.as_dict() for i in issues]}
        report["attempts"].append(attempt)
        if validate.has_errors(issues):
            continue  # try the next route; the agent sees why this one failed

        is_preprint = bool((rec or {}).get("is_preprint") or sources.is_rxiv(doi))
        md_hash = "sha256:" + hashlib.sha256(conv.markdown.encode()).hexdigest()
        source_url = sources.pmc_xml_urls(routes[r])[0] if r == "jats_pmc" else used
        supplement_base = (f"https://pmc.ncbi.nlm.nih.gov/articles/{rec['pmcid']}/"
                           if r == "jats_pmc" else source_url)
        supplements = list(dict.fromkeys(urljoin(supplement_base,
            "bin/" + u if r == "jats_pmc" and "/" not in u else u) for u in conv.supplements
                                         if not u.startswith(("javascript:", "data:"))))
        meta = {
            "paper_id": pid,
            "doi": doi,
            "title": conv.title if conv.title != "Untitled" else title,
            "is_preprint": is_preprint,
            "version": versions[-1]["version"] if (is_preprint and versions) else "published",
            "paper_md": "paper.md",
            "source_url": source_url,
            "retrieved_at": _now(),
            "content_hash": md_hash,
            "supplement_urls": supplements,
            "authors": (rec or {}).get("authors") or (oa or {}).get("authors") or [],
            "published_date": (rec or {}).get("date") or (oa or {}).get("date") or "",
            # Extra fields (the schema allows them): how this file was made.
            "retrieval": {"route": r, "fidelity": fid,
                          "warnings": [i.as_dict() for i in issues],
                          "related_versions": related_versions or [],
                          "reference_dois": conv.reference_dois[:200]},
        }
        meta_issues = validate.check_meta(meta)
        if meta_issues:
            attempt["issues"] += [i.as_dict() for i in meta_issues]
            continue
        _write(deps, pid, conv.markdown, meta)
        report.update(delivered=True, route=r, fidelity=fid,
                      warnings=[i.message for i in issues],
                      sections=[l[3:] for l in conv.markdown.splitlines() if l.startswith("## ")])
        return report

    report["reason"] = "every available route failed validation; see attempts"
    return report


def _write(deps, pid, markdown, meta):
    folder = deps.inbox / pid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "paper.md").write_bytes(markdown.encode("utf-8"))
    (folder / f"{pid}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")

    # Index in the shape screening/core/paper.py's load_paper(paper_id, fixtures=inbox) reads.
    index_path = deps.inbox / "papers.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    index[pid] = {**meta, "file": f"{pid}/paper.md", "meta": f"{pid}/{pid}.meta.json"}
    # Gold labels are evaluation-only and are never used for agent decisions.
    if meta["doi"] in deps.gold_labels:
        index[pid]["gold_label"] = deps.gold_labels[meta["doi"]]
    tmp = index_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(index, indent=2) + "\n")
    tmp.replace(index_path)  # atomic: a reader never sees a half-written index
