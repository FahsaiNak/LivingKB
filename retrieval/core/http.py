"""HTTP GET with an on-disk cache.

Every response is stored under `cache_dir`, keyed by URL, so a run can be
replayed offline (tests, a recorded demo) and the same request is never sent
twice. `offline=True` raises instead of touching the network.
"""
import gzip
import hashlib
import json
import os
import uuid
import time
from pathlib import Path

import httpx

USER_AGENT = "LivingKB-retrieval/0.1 (course project; https://github.com/FahsaiNak/LivingKB)"


class OfflineMiss(RuntimeError):
    pass


class Http:
    def __init__(self, cache_dir, offline=False, timeout=30.0):
        self.cache_dir = Path(cache_dir)
        self.offline = offline
        self.client = httpx.Client(timeout=timeout, follow_redirects=True,
                                   headers={"User-Agent": USER_AGENT})
        self.log = []  # (url, status, from_cache) for the run trace

    def _path(self, url):
        return self.cache_dir / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".gz")

    def get(self, url, refresh=False):
        """Return (status, content_type, body_bytes)."""
        path = self._path(url)
        if path.exists() and (not refresh or self.offline):
            head, body = gzip.decompress(path.read_bytes()).split(b"\n", 1)
            meta = json.loads(head)
            self.log.append((url, meta["status"], True))
            return meta["status"], meta["content_type"], body
        if self.offline:
            raise OfflineMiss(f"not in cache: {url}")
        resp = self.client.get(url)
        status, ctype = resp.status_code, resp.headers.get("content-type", "")
        self.log.append((url, status, False))
        if status == 200:  # only successes are cached, so failures are retried next run
            path.parent.mkdir(parents=True, exist_ok=True)
            head = json.dumps({"url": url, "status": status, "content_type": ctype}).encode()
            tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            tmp.write_bytes(gzip.compress(head + b"\n" + resp.content))
            tmp.replace(path)  # atomic, so parallel runs never read a half-written entry
        return status, ctype, resp.content

    def get_json(self, url, refresh=False):
        status, _, body = self.get(url, refresh=True) if refresh else self.get(url)
        if status != 200:
            return None
        return json.loads(body)

    def get_public(self, url, max_bytes=25_000_000, refresh=False):
        """Bounded data fetch; validate each redirect before following it, including DNS."""
        from urllib.parse import urljoin

        check_public_url(url, resolve=False)
        path = self._path("public:" + url)
        if path.exists() and (not refresh or self.offline):
            head, body = gzip.decompress(path.read_bytes()).split(b"\n", 1)
            if len(body) > max_bytes:
                raise ValueError("download exceeds byte budget")
            meta = json.loads(head)
            self.log.append((url, meta["status"], True))
            return meta["status"], meta["content_type"], body
        if self.offline:
            raise OfflineMiss(f"not in cache: {url}")
        current = url
        deadline = time.monotonic() + 90
        for _ in range(6):
            check_public_url(current)
            with self.client.stream("GET", current, follow_redirects=False) as response:
                if response.is_redirect:
                    current = urljoin(current, response.headers["location"])
                    # Some DOI records still advertise HTTP. Request the HTTPS
                    # equivalent, then apply the same host/DNS/port checks.
                    if current.startswith('http://'):
                        current = 'https://' + current.removeprefix('http://')
                    continue
                if int(response.headers.get("content-length", 0)) > max_bytes:
                    raise ValueError("download exceeds byte budget")
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise ValueError("download time budget exceeded")
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError("download exceeds byte budget")
                    chunks.append(chunk)
                body = b"".join(chunks)
                status, ctype = response.status_code, response.headers.get("content-type", "")
            self.log.append((url, status, False))
            if status == 200:
                path.parent.mkdir(parents=True, exist_ok=True)
                meta = json.dumps({"url": url, "status": status, "content_type": ctype}).encode()
                tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                tmp.write_bytes(gzip.compress(meta + b"\n" + body))
                tmp.replace(path)
            return status, ctype, body
        raise ValueError("too many dataset redirects")


# Dataset acquisition deliberately supports a finite set of public scholarly hosts.
import ipaddress
import socket
from urllib.parse import urlsplit

DATA_HOSTS = {"pmc-oa-opendata.s3.amazonaws.com", "github.com", "api.github.com", "codeload.github.com", "raw.githubusercontent.com", "zenodo.org",
              "figshare.com", "api.figshare.com", "ndownloader.figshare.com", "dryad.org",
              "datadryad.org", "pmc.ncbi.nlm.nih.gov", "europepmc.org", "www.ebi.ac.uk",
              "www.biorxiv.org", "www.medrxiv.org", "biorxiv.org", "medrxiv.org", "data.caltech.edu", "caltech2.osn.mghpcc.org",
              "static-content.springer-cdn.com", "static-content.springer.com", "media.springernature.com", "www.nature.com", "nature.com", "idp.nature.com", "science.org",
              "www.science.org", "journals.plos.org", "academic.oup.com", "oup.silverchair-cdn.com",
              "elifesciences.org", "api.osf.io", "osf.io", "doi.org", "api.datacite.org",
              "s3-eu-west-1.amazonaws.com", "s3.amazonaws.com", "linkinghub.elsevier.com", "www.thelancet.com",
              "pubmed.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "www.pnas.org", "jamanetwork.com",
              "onlinelibrary.wiley.com", "link.springer.com", "www.sciencedirect.com", "www.cell.com",
              "www.jstatsoft.org", "api.elifesciences.org", "cdn.elifesciences.org"}


def check_public_url(url, resolve=True):
    parsed = urlsplit(url)
    allowed = parsed.hostname in DATA_HOSTS or bool(parsed.hostname and parsed.hostname.endswith(".github.io"))
    if (parsed.scheme != "https" or not allowed or parsed.username
            or parsed.password or parsed.port not in (None, 443)):
        raise ValueError("dataset URL must use HTTPS on a supported public repository host")
    if resolve:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError("dataset URL resolves to a non-public address")
