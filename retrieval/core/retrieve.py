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
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urljoin
import httpx

from . import convert, sources, validate, versions as version_sources
from .http import OfflineMiss

ROUTES = ("jats_pmc", "jats_pmc_cloud", "jats_pmc_oai", "jats_elife", "jats_preprint", "pdf", "publisher_pdf")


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
        out["jats_pmc_cloud"] = rec["pmcid"]
        out["jats_pmc_oai"] = rec["pmcid"]
    if rec and rec.get('_elife_xml'):
        out['jats_elife'] = rec['_elife_xml']
    versions = sources.preprint_versions(http, doi)
    if doi.startswith('10.48550/arxiv.'):
        record = version_sources.arxiv_article(http, doi.removeprefix('10.48550/arxiv.'), refresh=False)
        if record:
            versions = [{**record, 'doi':doi, 'version':'v'+record['revision'].rsplit('v',1)[-1]}]
    if versions and versions[-1].get("jats_url"):
        out["jats_preprint"] = versions[-1]["jats_url"]
    pdfs = list((rec or {}).get("pdf_urls") or [])
    oa, _ = sources.openalex_work(http, doi)
    if oa and oa.get("pdf_url") and oa["pdf_url"] not in pdfs:
        pdfs.append(oa["pdf_url"])
    pdfs.extend(u for u in (oa or {}).get('pdf_urls', []) if u not in pdfs)
    if rec and rec.get("pmcid"):  # Europe PMC renders a PDF for many PMC articles
        pdfs.append(f"https://europepmc.org/articles/{rec['pmcid']}?pdf=render")
    if pdfs:
        out["pdf"] = list(dict.fromkeys(pdfs))  # every candidate URL, tried in order
    if (sources.is_rxiv(doi) or doi.startswith('10.48550/arxiv.')) and versions and versions[-1].get('pdf_url'):
        out['pdf'] = list(dict.fromkeys([versions[-1]['pdf_url']] + out.get('pdf', [])))
    if oa and oa.get('publisher_url'):
        out['publisher_pdf'] = oa['publisher_url']
    # A source advertising a current revision is authoritative for its files.
    # Matching abstracts do not prove that an unversioned archive copy is current.
    if (sources.is_rxiv(doi) or doi.startswith('10.48550/arxiv.')) and versions:
        out = {key:value for key,value in out.items() if key == 'jats_preprint'}
        if versions[-1].get('pdf_url'):
            out['pdf'] = [versions[-1]['pdf_url']]
    if rec and rec.get('_elife_current'):
        out = {key:value for key,value in out.items() if key == 'jats_elife'}
        if rec.get('_elife_pdf'):
            out['pdf'] = [rec['_elife_pdf']]
    return out, versions, oa


def _convert(http, route, url, title, workdir, public_pdf=False):
    if route == 'jats_pmc_oai':
        body = sources.pmc_oai_xml(http, url)
        if body is None:
            return None, f'no PMC OAI full-text body for {url}'
        conv = convert.jats_to_markdown(body)
        conv.source_url = sources.pmc_oai_url(url)
        return conv, None
    if route == "jats_pmc":  # Europe PMC, then NCBI
        body = sources.epmc_fulltext_xml(http, url)
        if body is None:
            return None, f"no PMC XML with a body for {url} (Europe PMC or NCBI)"
        return convert.jats_to_markdown(body), None
    if route in ("pdf", "pdf_publisher"):  # publishers often refuse scripted downloads
        errors = []
        for u in url:
            try:
                options = {'max_bytes':80_000_000}
                if public_pdf:
                    options['refresh'] = True
                status, ctype, body = (http.get_public(u, **options)
                    if public_pdf or route == 'pdf_publisher' or u.startswith('https://pmc-oa-opendata.s3.amazonaws.com/')
                    else http.get(u))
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
    options = {'max_bytes':16_000_000}
    if route == 'jats_elife':
        options['refresh'] = True
    status, ctype, body = (http.get_public(url, **options)
                           if route in ("jats_pmc_cloud", "jats_elife") else http.get(url))
    if status != 200:
        return None, f"HTTP {status} from {url}"
    if not body.lstrip().startswith(b"<"):
        return None, f"{url} did not return XML ({ctype})"
    if not any(e.tag.rsplit('}', 1)[-1] == 'body' for e in ET.fromstring(body).iter()):
        return None, f"{url} contains no full-text body"
    conv = convert.jats_to_markdown(body)
    conv.source_url = url
    return conv, None


def retrieve(deps, doi, route="auto", related_versions=None, publisher_url=None):
    """Fetch, convert, validate and (if it passes) deliver one paper. Returns a report dict."""
    doi = sources.normalize_doi(doi)
    pid = paper_id_for(doi)
    rec = sources.epmc_by_doi(deps.http, doi)
    if doi.startswith('10.7554/elife.'):
        article = version_sources.elife_article(deps.http, doi)
        if article:
            rec = {**(rec or {}), '_elife_xml':article.get('xml'), '_elife_current':True,
                   '_elife_pdf':article.get('pdf'),
                   'is_preprint':article.get('status') not in {'vor','poa'},
                   'title':article.get('title') or (rec or {}).get('title'),
                   'abstract':version_sources.elife_abstract(article),
                   'pdf_urls':([article['pdf']] if article.get('pdf') else []) + (rec or {}).get('pdf_urls', [])}
    discovery, discovery_error = None, None
    if (not (rec or {}).get('pmcid') and not (rec or {}).get('_elife_current')
            and not sources.is_rxiv(doi) and not doi.startswith('10.48550/arxiv.')):
        try:
            search_title = (rec or {}).get('title')
            if not search_title:
                oa_record, _ = sources.openalex_work(deps.http, doi)
                search_title = (oa_record or {}).get('title')
            if search_title:
                discovery = sources.pmc_by_title(deps.http, search_title, doi)
                if discovery:
                    rec = {**(rec or {}), 'pmcid': discovery['pmcid']}
        except Exception as exc:
            discovery_error = f'{type(exc).__name__}: {exc}'
    routes, versions, oa = available_routes(deps.http, doi, rec)
    if (sources.is_rxiv(doi) or doi.startswith('10.48550/arxiv.')) and versions and versions[-1].get('abstract'):
        rec = {**(rec or {}), 'abstract':versions[-1]['abstract'],
               'title':versions[-1].get('title') or (rec or {}).get('title')}
    if publisher_url and not ((rec or {}).get('_elife_current') or
            ((sources.is_rxiv(doi) or doi.startswith('10.48550/arxiv.')) and versions)):
        routes['publisher_pdf'] = publisher_url
    title = (rec or {}).get("title") or (oa or {}).get("title") or doi
    report = {"doi": doi, "paper_id": pid, "title": title, "delivered": False,
              "routes_available": list(routes), "attempts": []}
    if discovery:
        report['pmc_discovery'] = discovery
    if discovery_error:
        report['pmc_discovery_error'] = discovery_error
    if not routes:
        report["reason"] = "no open full text found (no PMC XML, preprint XML or open PDF)"
        report["failure_types"] = ["no_source_found"]
        return report

    order = [r for r in ROUTES if r in routes] if route == "auto" else [route]
    queue = [(r, None) for r in order]
    while queue:
        r, pdf_url = queue.pop(0)
        if r not in routes and r != 'pdf_publisher':
            report["attempts"].append({"route": r, "error": "route not available for this paper"})
            continue
        if r == 'pdf' and pdf_url is None:
            queue[:0] = [('pdf', u) for u in routes[r]]
            continue
        try:
            if r == 'publisher_pdf':
                pdfs = sources.publisher_pdf_urls(deps.http, routes[r], doi)
                if not pdfs:
                    report['attempts'].append({'route': r, 'failure_type': 'no_source_found',
                                               'error': 'no exact-DOI linked publisher PDF found'})
                queue[:0] = [('pdf_publisher', u) for u in pdfs]
                continue
            if r == "jats_pmc_cloud":
                files = sources.pmc_cloud_files(deps.http, routes[r], doi)
                routes.setdefault('pdf', [])
                routes['pdf'] += [f['pdf_url'] for f in files if f['pdf_url']
                                  and f['pdf_url'] not in routes['pdf']]
                xml_urls = [f['xml_url'] for f in files if f['xml_url']]
                if not xml_urls:
                    report['attempts'].append({'route': r, 'failure_type': 'no_source_found',
                                               'error': 'no published-version PMC cloud XML found'})
                    continue
                routes[r] = xml_urls[0]
            conv, err = _convert(deps.http, r, [pdf_url] if r.startswith('pdf') else routes[r],
                                 title, deps.inbox / pid, public_pdf=bool((rec or {}).get('_elife_current')))
        except Exception as exc:
            kind = 'download_failed' if isinstance(exc, (httpx.HTTPError, OfflineMiss)) else 'conversion_failed'
            if re.search(r'HTTP (?:401|403)\b', str(exc)):
                kind = 'download_blocked'
            elif re.search(r'HTTP \d{3}\b', str(exc)):
                kind = 'download_failed'
            elif 'dataset URL must use HTTPS' in str(exc) or 'dataset URL resolves to a non-public' in str(exc):
                kind = 'unsupported_source'
            elif 'publisher DOI does not match' in str(exc):
                kind = 'wrong_version'
            elif 'PMC OAI ' in str(exc):
                kind = 'no_source_found'
            report["attempts"].append({"route": r, "failure_type": kind,
                                       "error": f"{type(exc).__name__}: {exc}"})
            continue
        if err:
            kind = ("download_blocked" if re.search(r"HTTP (?:401|403)\b", err) else
                    "download_failed" if r.startswith('pdf') or "HTTP " in err else "no_source_found")
            report["attempts"].append({"route": r, "failure_type": kind, "error": err})
            continue
        issues, fid = validate.check_markdown(conv.markdown, conv.n_figures,
                                              reference_text=(rec or {}).get("abstract"))
        if conv.source_version == 'author_manuscript':
            issues.append(validate.Issue('AUTHOR_MANUSCRIPT', 'warning',
                'PMC supplied an author manuscript for this DOI, not publisher typeset full text'))
        if r in ('jats_elife', 'jats_pmc_oai') and sources.normalize_doi(conv.source_doi) != doi:
            issues.append(validate.Issue('VERSION','error','full-text XML DOI does not match resolved DOI'))
        used = getattr(conv, "source_url", None) or routes[r]
        m = re.search(r"(10\.(?:1101|64898)/[\d.]+)", used) or re.search(r"/(\d{4}\.\d{2}\.\d{2}\.\d+)", used)
        if (r.startswith('pdf') and not sources.is_rxiv(doi)
                and not doi.startswith('10.48550/arxiv.') and "rxiv.org" in used):
            pre = (m.group(1) if sources.is_rxiv(m.group(1)) else "the preprint " + m.group(1)) if m else "unknown"
            issues.append(validate.Issue(
                "VERSION", "error", f"the open PDF is the preprint ({pre}), not this journal "
                f"version; retrieve the preprint DOI instead if that version is acceptable"))
        attempt = {"route": r, "fidelity": fid, "chars": len(conv.markdown),
                   "source_url": used, "issues": [i.as_dict() for i in issues]}
        report["attempts"].append(attempt)
        if validate.has_errors(issues):
            attempt["failure_type"] = ("wrong_version" if any(i.code == "VERSION" for i in issues)
                                       else "content_validation_failed")
            continue  # try the next route; the agent sees why this one failed

        is_preprint = bool((rec or {}).get("is_preprint") or sources.is_rxiv(doi) or doi.startswith('10.48550/arxiv.'))
        md_hash = "sha256:" + hashlib.sha256(conv.markdown.encode()).hexdigest()
        source_url = sources.pmc_xml_urls(routes[r])[0] if r == "jats_pmc" else used
        supplement_base = (f"https://pmc.ncbi.nlm.nih.gov/articles/{rec['pmcid']}/"
                           if r in ("jats_pmc", "jats_pmc_oai") else source_url)
        supplements = list(dict.fromkeys(urljoin(supplement_base,
            "bin/" + u if r in ("jats_pmc", "jats_pmc_oai") and "/" not in u else u) for u in conv.supplements
                                         if not u.startswith(("javascript:", "data:"))))
        meta = {
            "paper_id": pid,
            "doi": doi,
            "title": conv.title if conv.title != "Untitled" else title,
            "is_preprint": is_preprint,
            "version": (versions[-1]["version"] if (is_preprint and versions)
                        else 'unknown' if is_preprint else conv.source_version or "published"),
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
        if discovery:
            meta['retrieval']['pmc_discovery'] = discovery
        meta_issues = validate.check_meta(meta)
        if meta_issues:
            attempt["issues"] += [i.as_dict() for i in meta_issues]
            attempt["failure_type"] = "metadata_validation_failed"
            continue
        _write(deps, pid, conv.markdown, meta)
        report.update(delivered=True, route=r, fidelity=fid,
                      warnings=[i.message for i in issues],
                      sections=[l[3:] for l in conv.markdown.splitlines() if l.startswith("## ")])
        return report

    report["failure_types"] = sorted({a["failure_type"] for a in report["attempts"]
                                      if "failure_type" in a})
    report["reason"] = "available full-text routes exhausted; see attempts"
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
