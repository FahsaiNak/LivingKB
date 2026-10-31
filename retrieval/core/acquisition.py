"""Prepare a known paper for data acquisition independently of screening eligibility."""
import json
import re
from pathlib import Path

from . import convert, retrieve, sources
from .data_links import linked_urls, canonical_url, data_source_url
from .http import check_public_url
import httpx
from urllib.parse import quote


def find_related_deposits(deps, doi):
    """Find deposits whose public metadata explicitly relates them to this exact paper DOI."""
    query = quote(f'relatedIdentifiers.relatedIdentifier:"{doi}"')
    status, _, body = deps.http.get_public(f"https://api.datacite.org/dois?query={query}&page[size]=100", max_bytes=8_000_000)
    if status != 200:
        raise ValueError(f"DataCite source lookup HTTP {status}")
    links = []
    for item in json.loads(body).get("data", []):
        attrs = item.get("attributes", {})
        related = attrs.get("relatedIdentifiers") or []
        if any(sources.normalize_doi(r.get("relatedIdentifier")) == doi and r.get("relationType") in
               ("IsSupplementTo", "IsDescribedBy", "IsReferencedBy", "IsDerivedFrom") for r in related):
            url = attrs.get("url")
            if url:
                links.append(canonical_url(url))
    return list(dict.fromkeys(links))


def prepare_paper(deps, doi=None, paper_id=None):
    index_path = deps.inbox / "papers.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    doi = sources.normalize_doi(doi) if doi else None
    # An explicit ID refers to the exact artifact already screened. DOI inputs
    # go through current-version resolution and validated cache checks below.
    if paper_id in index:
        return paper_id, True
    if not doi:
        raise ValueError("provide a DOI or an existing paper_id")
    # Core retrieval has no novelty gate: known KB papers remain valid acquisition inputs.
    try:
        from .preparation import prepare_for_screening
        report = prepare_for_screening(deps, doi)
    except (ValueError, OSError) as exc:
        report = {"delivered": False, "reason": str(exc)}
    if report["delivered"]:
        return report["paper_id"], True
    if report.get('version_resolution'):
        doi = report['doi']
    rec = sources.epmc_by_doi(deps.http, doi) or {}
    xml = sources.epmc_fulltext_xml(deps.http, rec["pmcid"]) if rec.get("pmcid") else None
    source_url = sources.pmc_xml_urls(rec["pmcid"])[0] if xml else None
    if xml is None and sources.is_rxiv(doi):
        versions = sources.preprint_versions(deps.http, doi)
        if versions and versions[-1].get("jats_url"):
            source_url = versions[-1]["jats_url"]
            status, _, body = deps.http.get(source_url)
            if status == 200 and body.lstrip().startswith(b"<"):
                xml = body
    if xml is None and doi.startswith("10.7554/elife."):
        article = doi.split("elife.", 1)[1].split(".")[0]
        source_url = f"https://elifesciences.org/articles/{article}.xml"
        status, _, body = deps.http.get_public(source_url, max_bytes=8_000_000)
        if status == 200 and body.lstrip().startswith(b"<"):
            xml = body
    if xml is None:
        related, lookup_errors = [], []
        try:
            related = find_related_deposits(deps, doi)
        except (ValueError, OSError, httpx.HTTPError) as exc:
            lookup_errors.append(str(exc))
        body = b""
        if not related:
            try:
                source_url = f"https://doi.org/{doi}"
                status, _, body = deps.http.get_public(source_url, max_bytes=8_000_000)
                if status == 200:
                    for link in linked_urls(body.decode("utf-8", errors="replace"), source_url):
                        if data_source_url(link):
                            try:
                                check_public_url(link, resolve=False)
                            except ValueError:
                                continue
                            related.append(link)
            except (ValueError, OSError, httpx.HTTPError) as exc:
                lookup_errors.append(str(exc))
        if not related:
            raise ValueError(f"paper/data source unresolved for {doi}; not evidence of absent public data. {lookup_errors}")
        pid = retrieve.paper_id_for(doi)
        folder = deps.inbox / pid
        folder.mkdir(parents=True, exist_ok=True)
        text = "# Source metadata for " + doi + "\n\n## Data source links\n" + "\n".join(related)
        (folder / "source-text.md").write_text(text, encoding="utf-8")
        if body:
            (folder / "source.html").write_bytes(body)
        if not hasattr(deps, "acquisition_papers"):
            deps.acquisition_papers = {}
        deps.acquisition_papers[pid] = {"doi":doi, "file":f"{pid}/source-text.md", "supplement_urls":[],
                                      "data_source_urls":related, "screening_handoff_ready":False}
        return pid, False
    converted = convert.jats_to_markdown(xml)
    pid = retrieve.paper_id_for(doi)
    folder = deps.inbox / pid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "source.xml").write_bytes(xml)
    (folder / "source-text.md").write_text(converted.markdown, encoding="utf-8")
    base = f"https://pmc.ncbi.nlm.nih.gov/articles/{rec['pmcid']}/" if rec.get("pmcid") else source_url
    from urllib.parse import urljoin
    supplements = [urljoin(base, "bin/" + u if rec.get("pmcid") and "/" not in u else u)
                   for u in converted.supplements]
    if not hasattr(deps, "acquisition_papers"):
        deps.acquisition_papers = {}
    deps.acquisition_papers[pid] = {"doi": doi, "title": converted.title, "file": f"{pid}/source-text.md",
        "supplement_urls": supplements, "source_url": source_url,
        "screening_handoff_ready": False, "conversion_failure": report}
    return pid, False


def prioritize_paper_links(deps, paper_id):
    """Select data-bearing contexts rather than every software citation in the paper."""
    from .datasets import _paper
    meta = _paper(deps, paper_id)
    if "data_source_urls" in meta:
        return meta
    text = (deps.inbox / meta["file"]).read_text(encoding="utf-8")
    selected, section = [], ""
    has_availability = bool(re.search(r"^#+ .*availab", text, re.I | re.M))
    for line in text.splitlines():
        if line.startswith("#"):
            section = line.lower()
        if ("availab" in section or (not has_availability and re.search(r"\b(data|dataset|raw)\b.{0,180}\b(available|deposited|accessible)\b|\b(available|deposited|accessible)\b.{0,100}\bdata\b", line, re.I))):
            selected.extend(u for u in linked_urls(line, meta.get("source_url", "")) if data_source_url(u))
            selected.extend(f"https://zenodo.org/records/{m}" for m in re.findall(r"10\.5281/zenodo\.(\d+)", line))
    meta["data_source_urls"] = list(dict.fromkeys(u.rstrip(").,;]") for u in selected))
    # Index rows are loaded afresh by the tools; preserve this selection in run-local state.
    if not hasattr(deps, "acquisition_papers"):
        deps.acquisition_papers = {}
    deps.acquisition_papers[paper_id] = meta
    return meta
