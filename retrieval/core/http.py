"""HTTP GET with an on-disk cache.

Every response is stored under `cache_dir`, keyed by URL, so a run can be
replayed offline (tests, a recorded demo) and the same request is never sent
twice. `offline=True` raises instead of touching the network.
"""
import gzip
import hashlib
import json
import os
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

    def get(self, url):
        """Return (status, content_type, body_bytes)."""
        path = self._path(url)
        if path.exists():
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
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(gzip.compress(head + b"\n" + resp.content))
            tmp.replace(path)  # atomic, so parallel runs never read a half-written entry
        return status, ctype, resp.content

    def get_json(self, url):
        status, _, body = self.get(url)
        if status != 200:
            return None
        return json.loads(body)
