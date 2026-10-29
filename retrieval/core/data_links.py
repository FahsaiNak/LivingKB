"""Normalize and follow source-evidenced dataset links, without executing page content."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit


def canonical_url(url):
    url = url.rstrip(").,;]")
    parts = urlsplit(url)
    caltech = re.fullmatch(r"/api/records/([^/]+)/?", parts.path)
    if parts.hostname == 'data.caltech.edu' and caltech:
        return f"https://data.caltech.edu/records/{caltech[1]}"
    blob = re.fullmatch(r"/([^/]+)/([^/]+)/blob/(.+)", parts.path)
    if parts.hostname == 'github.com' and blob:
        return f"https://raw.githubusercontent.com/{blob[1]}/{blob[2]}/{blob[3]}"
    match = re.search(r"10\.5281/zenodo\.(\d+)", parts.path, re.I)
    if match and parts.hostname in ("doi.org", "dx.doi.org", "zenodo.org"):
        return f"https://zenodo.org/records/{match.group(1)}"
    match = re.search(r"10\.6084/m9\.figshare\.(\d+)", parts.path, re.I)
    if match and parts.hostname in ("doi.org", "dx.doi.org"):
        return f"https://figshare.com/articles/dataset/{match.group(1)}"
    return urlunsplit(("https" if parts.scheme == "http" else parts.scheme,
                       parts.netloc, parts.path, parts.query, ""))


def linked_urls(text, base):
    links = re.findall(r"https?://[^\s<>\"'\]\[()]+", text)
    links += [f"https://zenodo.org/records/{n}" for n in re.findall(r"10\.5281/zenodo\.(\d+)", text)]
    links += [urljoin(base, u) for u in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text)]
    class Anchors(HTMLParser):
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "a" and attrs.get("href"):
                links.append(urljoin(base, attrs["href"]))
    Anchors().feed(text)
    return list(dict.fromkeys(canonical_url(u) for u in links if urlsplit(u).scheme in ("http", "https")))


def repository_data_path(path):
    """Exclude generated plots and repository metadata from raw-file acquisition."""
    parts = path.lower().split('/')
    if any(p in {'.git', '.github', 'node_modules', 'figures', 'plots', 'docs', 'outputs', '__pycache__'} for p in parts[:-1]):
        return False
    return not parts[-1].startswith(('readme', 'license', 'requirements', 'package-lock', 'package.json', 'renv.lock'))


def data_source_url(url):
    parts = urlsplit(canonical_url(url))
    host, path = parts.hostname or '', parts.path.lower()
    if host == 'github.com':
        segments = path.strip('/').split('/')
        return len(segments) >= 2 and (len(segments) == 2 or segments[2] in ('tree', 'blob'))
    if host.endswith('.github.io'):
        return host != 'htmlpreview.github.io'
    if re.search(r'\.(csv|tsv|xlsx?|rds|rda|rdata|zip|gz|bz2|txt|pdf|docx)$', path):
        return True
    if host == 'zenodo.org':
        return bool(re.match(r'^/(?:records?/\d+|doi/10\.5281/zenodo\.\d+)(?:/latest)?/?$', path))
    if host in ('figshare.com', 'www.figshare.com', 'data.caltech.edu'):
        return bool(re.search(r'/(?:articles|records)/', path))
    if host in ('doi.org', 'dx.doi.org'):
        return False  # canonical_url already resolves supported dataset DOI families
    return bool(re.search(r'\.(csv|tsv|xlsx?|rds|rda|rdata|zip|gz|bz2|txt|pdf|docx)$', path))


def documentation_data_links(text):
    """Follow dataset leads in documentation, excluding navigation and software dependencies."""
    selected, in_data_section = [], False
    for line in text.splitlines():
        if line.startswith('#'):
            in_data_section = bool(re.search(r'\bdata(?:set)?s?\b', line, re.I))
        if in_data_section or re.search(r'\b(?:raw data|datasets?|data availab|data (?:are|is|can|at|:)|deposit)', line, re.I):
            selected.extend(u for u in linked_urls(line, '') if data_source_url(u))
    return list(dict.fromkeys(selected))


def download_filename(url):
    path = urlsplit(url).path.rstrip('/')
    if path.endswith('/content') and '/files/' in path:
        path = path.removesuffix('/content')
    from urllib.parse import unquote
    return unquote(path.rsplit('/', 1)[-1])


def data_path_priority(path):
    parts = path.lower().split('/')
    raw = any(p in {'data', 'raw', 'raw_data', 'rawdata', 'inputs', 'input_data', 'data_inference', 'datasets', 'observations', 'empirical'} for p in parts[:-1])
    generated = any(re.search(r'outputs?|simulat', p) for p in parts[:-1])
    return (not raw, generated, path.lower())
