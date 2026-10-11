"""Literature sources: Europe PMC, OpenAlex and the bioRxiv/medRxiv API.

Each function makes one or two plain HTTP calls and returns small dicts with
the same keys, so the agent sees one record shape whatever the source.
No API keys are needed.
"""
import re
from urllib.parse import quote

EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
OPENALEX = "https://api.openalex.org"
BIORXIV = "https://api.biorxiv.org/details"
# bioRxiv/medRxiv DOIs: 10.1101 until 2026, then openRxiv's 10.64898.
PREPRINT_PREFIXES = ("10.1101/", "10.64898/")
NCBI_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"


def normalize_doi(doi):
    """'https://doi.org/10.1101/X.Yv2' -> '10.1101/x.y' (lowercase, no version suffix)."""
    doi = (doi or "").strip().lower()
    doi = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", doi).removeprefix("doi:")
    if is_rxiv(doi):
        doi = re.sub(r"v\d+$", "", doi)
    return doi


def is_rxiv(doi):
    """A bioRxiv/medRxiv DOI (old or new prefix)."""
    return (doi or "").lower().startswith(PREPRINT_PREFIXES)


def doi_version(doi):
    """'10.1101/2025.02.01.636082v1' -> 'v1'; None when the DOI carries no version."""
    m = re.search(r"10\.(?:1101|64898)/.*?(v\d+)$", (doi or "").strip().lower())
    return m.group(1) if m else None


# ---------------------------------------------------------------- Europe PMC

def _epmc_record(r):
    authors = [a.get("lastName") or a.get("fullName", "") for a in
               (r.get("authorList") or {}).get("author", [])]
    urls = [u.get("url") for u in (r.get("fullTextUrlList") or {}).get("fullTextUrl", [])
            if u.get("documentStyle") == "pdf"]
    # Europe PMC's own fulltextRepo PDF links expire; keep publisher links only.
    urls = [u for u in urls if u and "europepmc.org/api/fulltextRepo" not in u]
    return {
        "doi": normalize_doi(r.get("doi")),
        "title": (r.get("title") or "").rstrip("."),
        "authors": authors,
        "journal": (r.get("journalInfo") or {}).get("journal", {}).get("title")
        or r.get("bookOrReportDetails", {}).get("publisher"),
        "date": r.get("firstPublicationDate"),
        "is_preprint": r.get("source") == "PPR",
        "pmcid": r.get("pmcid"),
        "epmc_id": f"{r.get('source')}/{r.get('id')}",
        "open_access": r.get("isOpenAccess") == "Y",
        "abstract": re.sub(r"<[^>]+>", " ", r.get("abstractText") or ""),  # space: labels are tags
        "pdf_urls": urls,
    }


def epmc_search_with_count(http, query, limit=10):
    """Europe PMC search (journal articles and preprints) -> (total hits, first `limit` records).
    `query` uses Europe PMC syntax."""
    url = (f"{EPMC}/search?query={quote(query)}&format=json&resultType=core"
           f"&pageSize={int(limit)}")
    data = http.get_json(url) or {}
    return data.get("hitCount", 0), [_epmc_record(r) for r in data.get("resultList", {}).get("result", [])]


def epmc_search(http, query, limit=10):
    return epmc_search_with_count(http, query, limit)[1]


def epmc_by_doi(http, doi):
    hits = epmc_search(http, f'DOI:"{normalize_doi(doi)}"', limit=3)
    return next((h for h in hits if h["doi"] == normalize_doi(doi)), None)


def epmc_fulltext_xml(http, pmcid):
    """JATS XML for an open-access PMC article, or None.

    Tries Europe PMC first, then NCBI's own copy (Europe PMC sometimes returns HTTP 500
    for recently added articles)."""
    for url in pmc_xml_urls(pmcid):
        status, _, body = http.get(url)
        if status == 200 and body.lstrip().startswith(b"<") and b"<body" in body:
            return body
    return None


def pmc_xml_urls(pmcid):
    return [f"{EPMC}/{pmcid}/fullTextXML",
            f"{NCBI_EFETCH}?db=pmc&id={pmcid.removeprefix('PMC')}&rettype=xml"]


# ---------------------------------------------------------------- OpenAlex

def _openalex_record(w):
    return {
        "doi": normalize_doi(w.get("doi")),
        "title": w.get("display_name") or "",
        "authors": [a["author"]["display_name"].split()[-1] for a in w.get("authorships", [])],
        "date": w.get("publication_date"),
        "is_preprint": w.get("type") == "preprint",
        "openalex_id": w.get("id", "").rsplit("/", 1)[-1],
        "cited_by_count": w.get("cited_by_count"),
        "is_retracted": w.get("is_retracted", False),
        "pdf_url": (w.get("best_oa_location") or {}).get("pdf_url"),
    }


def openalex_work(http, doi):
    w = http.get_json(f"{OPENALEX}/works/doi:{normalize_doi(doi)}")
    return (_openalex_record(w), w) if w else (None, None)


def openalex_citing(http, doi, limit=25):
    """Works that cite `doi`, most cited first (forward citation chasing)."""
    rec, _ = openalex_work(http, doi)
    if not rec:
        return []
    data = http.get_json(f"{OPENALEX}/works?filter=cites:{rec['openalex_id']}"
                         f"&sort=cited_by_count:desc&per-page={int(limit)}") or {}
    return [_openalex_record(w) for w in data.get("results", [])]


def openalex_references(http, doi, limit=25):
    """Works that `doi` cites (backward citation chasing)."""
    _, raw = openalex_work(http, doi)
    ids = [i.rsplit("/", 1)[-1] for i in (raw or {}).get("referenced_works", [])][:int(limit)]
    if not ids:
        return []
    data = http.get_json(f"{OPENALEX}/works?filter=openalex_id:{'|'.join(ids)}"
                         f"&per-page={len(ids)}") or {}
    return [_openalex_record(w) for w in data.get("results", [])]


# ---------------------------------------------------------------- bioRxiv / medRxiv

def preprint_versions(http, doi):
    """All posted versions of a bioRxiv/medRxiv preprint, oldest first.

    Each item: version, date, server, jats_url, published_doi (None until the
    server records a journal version, which it often never does).
    """
    doi = normalize_doi(doi)
    if not is_rxiv(doi):
        return []
    for server in ("biorxiv", "medrxiv"):
        data = http.get_json(f"{BIORXIV}/{server}/{doi}") or {}
        items = data.get("collection") or []
        if items:
            return [{"version": f"v{c['version']}", "date": c["date"], "server": server,
                     "jats_url": c.get("jatsxml"),
                     "published_doi": None if c.get("published") in (None, "", "NA")
                     else normalize_doi(c["published"])} for c in items]
    return []
