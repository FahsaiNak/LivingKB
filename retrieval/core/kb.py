"""What we already know about: the KB index, screening's status index, our own inbox.

The retrieval agent only reads these. It never edits the KB (the Action agent
and the curator do), so a lookup here only decides "fetch it or skip it".
"""
import csv
import json
import re
from pathlib import Path

from .sources import normalize_doi

STOP = {"a", "an", "the", "of", "in", "and", "for", "with", "to", "on", "by", "from", "at",
        "during", "after", "among", "using", "study", "patients", "data"}


def title_words(title):
    return {w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if w not in STOP and len(w) > 2}


def title_similarity(a, b):
    """Jaccard overlap of content words, 0..1."""
    wa, wb = title_words(a), title_words(b)
    return round(len(wa & wb) / len(wa | wb), 3) if wa and wb else 0.0


class KnownPapers:
    def __init__(self, kb_index=None, status_index=None, inbox=None):
        self.rows = {}  # doi -> {"where", "study_id", "status", "title"}
        if kb_index and Path(kb_index).exists():
            with open(kb_index, newline="") as f:
                for r in csv.DictReader(f):
                    doi = normalize_doi(r.get("doi"))
                    if doi:
                        self.rows[doi] = {"where": "kb_index", "study_id": r.get("study_id"),
                                          "status": r.get("status"), "title": r.get("title", ""),
                                          "date": r.get("date", ""), "pathogen": r.get("pathogen", ""),
                                          "tags": r.get("tags", "")}
        if status_index and Path(status_index).exists():
            for doi, r in json.loads(Path(status_index).read_text()).items():
                self.rows.setdefault(normalize_doi(doi), {
                    "where": "screening_status_index", "study_id": r.get("paper_id"),
                    "status": r.get("screening_label") or r.get("processing_status"), "title": ""})
        self.inbox = Path(inbox) if inbox else None

    def lookup(self, doi):
        """Where `doi` is already known, or None if it is new."""
        doi = normalize_doi(doi)
        if doi in self.rows:
            return self.rows[doi]
        if self.inbox:
            idx = self.inbox / "papers.json"
            if idx.exists():
                for pid, r in json.loads(idx.read_text()).items():
                    if normalize_doi(r.get("doi")) == doi:
                        return {"where": "retrieval_inbox", "study_id": pid,
                                "status": "RETRIEVED", "title": r.get("title", "")}
        return None

    def similar_titles(self, title, threshold=0.5):
        """KB entries with a similar title: catches a published version under a new DOI."""
        hits = [(title_similarity(title, r["title"]), doi, r) for doi, r in self.rows.items()
                if r.get("title")]
        return [{"doi": d, "similarity": s, **r} for s, d, r in sorted(hits, reverse=True)
                if s >= threshold][:3]

    def overview(self, recent=12):
        """A compact picture of the KB: counts by pathogen and host tag, and recent papers."""
        kb = {d: r for d, r in self.rows.items() if r["where"] == "kb_index"}
        by_pathogen, by_tag = {}, {}
        for r in kb.values():
            for p in (r.get("pathogen") or "unlabeled").split():
                by_pathogen[p] = by_pathogen.get(p, 0) + 1
            for t in (r.get("tags") or "").split():
                by_tag[t] = by_tag.get(t, 0) + 1
        newest = sorted(kb.items(), key=lambda kv: kv[1].get("date") or "", reverse=True)[:recent]
        return {"n_papers": len(kb),
                "by_status": {s: sum(r["status"] == s for r in kb.values())
                              for s in sorted({r["status"] for r in kb.values()})},
                "by_pathogen": dict(sorted(by_pathogen.items(), key=lambda kv: -kv[1])),
                "by_tag": dict(sorted(by_tag.items(), key=lambda kv: -kv[1])),
                "most_recent": [{"doi": d, "title": (r.get("title") or "")[:110], "date": r.get("date"),
                                 "status": r["status"], "pathogen": r.get("pathogen")}
                                for d, r in newest]}
