"""Literature sources: Europe PMC, OpenAlex and the bioRxiv/medRxiv API.

Each function makes one or two plain HTTP calls and returns small dicts with
the same keys, so the agent sees one record shape whatever the source.
No API keys are needed.
"""
import re
import json
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import quote, urljoin
from .http import check_public_url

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

def _abstract_text(markup):
    # A tag regex also eats scientific inequalities such as '<92 ... >8'.
    class AbstractText(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []

        def handle_data(self, data):
            self.parts.append(data)

        def handle_starttag(self, tag, attrs):
            if tag in {'p', 'div', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}:
                self.parts.append(' ')

        def handle_endtag(self, tag):
            self.handle_starttag(tag, [])

    parser = AbstractText()
    parser.feed(markup or '')
    parser.close()
    return re.sub(r'\s+', ' ', ''.join(parser.parts)).strip()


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
        "abstract": _abstract_text(r.get("abstractText")),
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


def pmc_by_title(http, title, doi):
    """Search PMC by title; accept only an exact normalized title and DOI match."""
    words = re.findall(r'\w+', _abstract_text(title).casefold())
    if not words:
        return None
    base = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
    query = quote('"' + ' '.join(words) + '"[Title]')
    search_url = base + f'esearch.fcgi?db=pmc&term={query}&retmode=json&retmax=5'
    time.sleep(0.4)  # E-utilities permits at most three unauthenticated requests/s.
    data = http.get_json(search_url)
    if not data or 'esearchresult' not in data:
        raise ValueError('PMC title search failed; see HTTP log')
    ids = [str(i) for i in data.get('esearchresult', {}).get('idlist', [])
           if re.fullmatch(r'\d+', str(i))][:5]
    if not ids:
        return None
    time.sleep(0.4)
    data = http.get_json(base + f'esummary.fcgi?db=pmc&id={",".join(ids)}&retmode=json')
    if not data or 'result' not in data:
        raise ValueError('PMC title summary failed; see HTTP log')
    for uid in ids:
        record = data.get('result', {}).get(uid, {})
        candidate = re.findall(r'\w+', _abstract_text(record.get('title', '')).casefold())
        dois = {normalize_doi(a.get('value')) for a in record.get('articleids', [])
                if a.get('idtype') == 'doi'}
        if candidate == words and dois == {normalize_doi(doi)}:
            return {'pmcid': 'PMC' + uid, 'method': 'title_search', 'evidence_url': search_url}
    return None


def pmc_oai_url(pmcid):
    if not re.fullmatch(r'PMC\d+', pmcid):
        raise ValueError('invalid PMCID')
    return ('https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/?verb=GetRecord'
            f'&identifier=oai:pubmedcentral.nih.gov:{pmcid[3:]}&metadataPrefix=pmc')


def pmc_oai_xml(http, pmcid):
    """Retrieve permitted full-text JATS through PMC's direct OAI-PMH API."""
    url = pmc_oai_url(pmcid)
    status, _, body = http.get_public(url, max_bytes=16_000_000)
    if status not in (200, 400):
        raise ValueError(f'HTTP {status} from {url}')
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        if status != 200:
            raise ValueError(f'HTTP {status} from {url}')
        raise
    error = next((e for e in root.iter() if e.tag.rsplit('}', 1)[-1] == 'error'), None)
    if error is not None:
        raise ValueError(f"PMC OAI {error.get('code', 'error')}: {''.join(error.itertext())}")
    if status != 200:
        raise ValueError(f'HTTP {status} from {url}')
    article = next((e for e in root.iter() if e.tag.rsplit('}', 1)[-1] == 'article'), None)
    if article is None or not any(e.tag.rsplit('}', 1)[-1] == 'body' for e in article.iter()):
        return None
    # OAI's default namespace may be inherited by JATS; retain xlink attributes.
    for element in article.iter():
        element.tag = element.tag.rsplit('}', 1)[-1]
    return ET.tostring(article, encoding='utf-8')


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


def pmc_cloud_files(http, pmcid, doi):
    """Published-version files from PMC's current, anonymous AWS dataset.

    https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/ describes version discovery;
    the highest version number is not necessarily the published version.
    """
    if not re.fullmatch(r'PMC\d+', pmcid):
        return []
    base = 'https://pmc-oa-opendata.s3.amazonaws.com/'
    status, _, body = http.get_public(base + f'?list-type=2&prefix={pmcid}.&delimiter=/',
                                      max_bytes=1_000_000)
    if status != 200:
        return []
    root = ET.fromstring(body)
    prefixes = [e.text for e in root.iter() if e.tag.rsplit('}', 1)[-1] == 'Prefix'
                and e.text and re.fullmatch(pmcid + r'\.\d+/', e.text)]
    files = []
    for prefix in prefixes[:8]:
        status, _, body = http.get_public(base + prefix + prefix.rstrip('/') + '.json',
                                          max_bytes=1_000_000)
        if status != 200:
            continue
        meta = json.loads(body)
        if (meta.get('pmcid') != pmcid or normalize_doi(meta.get('doi')) != normalize_doi(doi)
                or meta.get('is_manuscript') is not False):
            continue
        entry = {}
        for key in ('xml_url', 'pdf_url'):
            url = meta.get(key)
            if url and url.startswith('s3://pmc-oa-opendata/'):
                url = base + url.removeprefix('s3://pmc-oa-opendata/')
            # Keep provenance and downloads within this exact article version.
            entry[key] = url if url and url.startswith(base + prefix) else None
        if entry['xml_url'] or entry['pdf_url']:
            files.append(entry)
    return files


# ---------------------------------------------------------------- OpenAlex

def publisher_pdf_urls(http, url, doi):
    """Discover linked PDFs on an exact-DOI publisher page, never its preview text."""
    status, ctype, body = http.get_public(url, max_bytes=8_000_000)
    if status != 200:
        raise ValueError(f'HTTP {status} from {url}')
    if 'html' not in ctype.lower():
        return []
    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.dois, self.pdfs, self.anchor = set(), [], None

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            name = attrs.get('name', attrs.get('property', '')).lower()
            if tag == 'meta' and name in {'citation_doi', 'dc.identifier', 'dc.identifier.doi', 'prism.doi'}:
                value = normalize_doi(attrs.get('content'))
                if re.fullmatch(r'10\.\d{4,9}/\S+', value):
                    self.dois.add(value)
            if tag == 'meta' and name == 'citation_pdf_url' and attrs.get('content'):
                self.pdfs.append(attrs['content'])
            if tag == 'a' and 'galley-link' in attrs.get('class', '').split():
                self.anchor = [attrs.get('href'), '']

        def handle_data(self, data):
            if self.anchor:
                self.anchor[1] += data

        def handle_endtag(self, tag):
            if tag == 'a' and self.anchor:
                href, label = self.anchor
                if href and label.strip().lower() in {'paper', 'pdf'}:
                    self.pdfs.append(href)
                self.anchor = None

    links = Links()
    links.feed(body.decode('utf-8', errors='replace'))
    if not links.dois:
        return []
    if links.dois != {normalize_doi(doi)}:
        raise ValueError('publisher DOI does not match requested DOI')
    urls = []
    for href in links.pdfs:
        candidate = urljoin(url, href)
        try:
            check_public_url(candidate, resolve=False)
        except ValueError:
            continue
        if candidate not in urls:
            urls.append(candidate)
    return urls[:8]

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
        "publisher_url": ('https://doi.org/' + normalize_doi(w['doi']) if w.get('doi')
                          else (w.get('primary_location') or {}).get('landing_page_url')),
        "pdf_url": (w.get("best_oa_location") or {}).get("pdf_url"),
        "pdf_urls": list(dict.fromkeys(l['pdf_url'] for l in w.get('locations', [])
            if l.get('is_oa') and l.get('version') == 'publishedVersion' and l.get('pdf_url'))),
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

def preprint_versions(http, doi, refresh=False):
    """All posted versions of a bioRxiv/medRxiv preprint, oldest first.

    Each item: version, date, server, jats_url, published_doi (None until the
    server records a journal version, which it often never does).
    """
    doi = normalize_doi(doi)
    if not is_rxiv(doi):
        return []
    for server in ("biorxiv", "medrxiv"):
        url = f"{BIORXIV}/{server}/{doi}"
        data = (http.get_json(url, refresh=True) if refresh else http.get_json(url)) or {}
        items = data.get("collection") or []
        if items:
            versions = [{"version": f"v{int(c['version'])}", "date": c.get("date"), "server": server,
                     "doi": doi, "title": c.get('title'), "abstract": _abstract_text(c.get('abstract')),
                     "jats_url": c.get("jatsxml"),
                     "pdf_url": f"https://www.{server}.org/content/{doi}v{int(c['version'])}.full.pdf",
                     "published_doi": None if c.get("published") in (None, "", "NA")
                     else normalize_doi(c["published"])} for c in items
                        if normalize_doi(c.get('doi')) == doi and str(c.get('version','')).isdigit()]
            if versions:
                return sorted(versions, key=lambda v:int(v['version'][1:]))
    return []
