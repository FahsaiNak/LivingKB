"""Cross-source reference data from the screening and retrieval stages.

The maintenance agent acts on one screening record, but the wider pipeline leaves
useful JSON/CSV that tells us, for a given DOI:
  - whether the paper is already DIGESTED into the KB and under which study_id
    (retrieval kb_index.csv / opkc_papers.csv),
  - a verified data repository and the SHA-256 of its raw files
    (retrieval data_manifest.json),
  - the canonical title (retrieval corpus.json).

This helps BOTH the recommendation (a DIGESTED/DAI paper is usually no_action or
revise, not a fresh recruit) and the verification (cross-check the proposed source
and DOI against a known-good repository).

Everything here is read-only, best-effort, and cached. If the reference files are
not present the lookups return "unknown" and the agent simply proceeds without them.
"""
import csv
import json
from functools import lru_cache
from pathlib import Path

from agent import settings


def _norm_doi(doi) -> str:
    return (doi or "").strip().lower().removeprefix("https://doi.org/").removeprefix("doi:").strip()


@lru_cache(maxsize=8)
def _load(dir_str: str, index_hash: str = "") -> dict:
    """Read the reference files once per directory. Keyed by normalised DOI."""
    base = Path(dir_str)
    by_doi: dict[str, dict] = {}

    def entry(doi):
        return by_doi.setdefault(_norm_doi(doi), {})

    # retrieval kb_index.csv / opkc_papers.csv: DOI -> study_id, status, pathogen, title
    for name in ("kb_index.csv", "opkc_papers.csv"):
        path = base / name
        if not path.exists():
            continue
        try:
            for row in csv.DictReader(path.open(encoding="utf-8")):
                doi = row.get("doi")
                if not doi:
                    continue
                e = entry(doi)
                e.setdefault("title", row.get("title") or None)
                e.setdefault("pathogen", row.get("pathogen") or None)
                # study_id may be under study_id (kb_index) or name (opkc_papers)
                e.setdefault("study_id", row.get("study_id") or row.get("name") or None)
                e.setdefault("corpus_status", row.get("status") or row.get("label") or None)
                # A curator-confirmed related publication (kb_index confirmed_source_dois): some of its
                # observations are in this KB study. Whether all of them are is screening's coverage
                # decision (DAI vs DE), so this is a status the agent sees, not 'already in KB'.
                for source in (row.get("confirmed_source_dois") or "").split(";"):
                    if source.strip() and _norm_doi(source) != _norm_doi(doi):
                        s = entry(source)
                        s.setdefault("study_id", row.get("study_id") or None)
                        s.setdefault("corpus_status", "IN_KB_RELATED")
                        s.setdefault("provenance", f"observations from this publication are included in KB study "
                                                   f"{row.get('study_id')} (DOI {row.get('doi')}); recruit only "
                                                   f"observations that study does not hold")
        except Exception:
            continue

    # retrieval data_manifest.json: DOI -> verified repository + file hashes
    manifest = base / "data_manifest.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            for case in data.get("cases", []):
                e = entry(case.get("doi"))
                e["reference_status"] = case.get("reference_status")
                e["expected_repository"] = case.get("expected_repository")
                e["provenance"] = case.get("provenance")
                e["verified_artifacts"] = [
                    {"filename": a.get("filename"), "sha256": a.get("sha256")}
                    for a in case.get("artifacts", [])
                ]
        except Exception:
            pass

    # retrieval corpus.json: DOI -> title (fills any gap)
    corpus = base / "corpus.json"
    if corpus.exists():
        try:
            for p in json.loads(corpus.read_text(encoding="utf-8")).get("papers", []):
                entry(p.get("doi")).setdefault("title", p.get("title") or None)
        except Exception:
            pass

    return by_doi


def _index() -> dict:
    d = settings.corpus_dir()
    if not d:
        return {}
    # Include index contents in the cache key so an applied revision is visible.
    import hashlib
    index = d / "kb_index.csv"
    digest = hashlib.sha256(index.read_bytes()).hexdigest() if index.exists() else ""
    return _load(str(d), digest)


# "already in the KB" statuses the retrieval/screening stages use.
_DIGESTED = {"in_kb", "digested", "dai", "ided"}


def lookup(doi: str) -> dict:
    """Everything the reference data knows about one DOI. Always returns a dict;
    'known' is False when the DOI is absent from every reference file."""
    rec = _index().get(_norm_doi(doi))
    if not rec:
        return {"doi": doi, "known": False}
    status = (rec.get("corpus_status") or "").strip()
    out = {"doi": doi, "known": True,
           "already_in_kb": status.lower() in _DIGESTED,
           "corpus_status": status or None}
    for k in ("study_id", "title", "pathogen", "reference_status",
              "expected_repository", "provenance", "verified_artifacts"):
        if rec.get(k):
            out[k] = rec[k]
    return out


def recommendation_note(doi: str) -> str:
    """A short line for the agent/verifier prompt about how the wider corpus sees this DOI."""
    info = lookup(doi)
    if not info.get("known"):
        return f"Corpus reference: DOI {doi} is not in the retrieval/screening reference index."
    bits = [f"corpus_status={info.get('corpus_status')}"]
    if info.get("study_id"):
        bits.append(f"study_id={info['study_id']!r}")
    if info.get("corpus_status", "").upper() == "IN_KB":
        bits.append("the target KB contains measurements for this DOI. Inspect actual rows and "
                    "source coverage before deciding revise, no_action or additional recruitment; "
                    "DOI presence alone does not establish complete source coverage")
    elif info.get("already_in_kb"):
        bits.append("the retrieval stage marks this paper as ALREADY represented in the KB. "
                    "Do NOT recruit. Default to no_action. Only propose a revise if the paper "
                    "reports a value that DIFFERS from what the KB holds (check with get_opkc_record); "
                    "never 'revise' a value to the one already stored")
    if info.get("expected_repository"):
        bits.append(f"verified repository={info['expected_repository']}")
    return "Corpus reference for " + doi + ": " + "; ".join(bits)
