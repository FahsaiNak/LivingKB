import json
import re
from typing import Annotated

from langgraph.prebuilt import InjectedState

from langchain.tools import tool

from agent import corpus
from agent.columns import annotate_schema, load_schema
from agent.database import duplicate_summary, get_record, load_kb, search_kb


@tool
def search_opkc(query: str) -> str:
    """Search every column of the OPKC database for a text (a DOI, StudyID,
    pathogen, species, cohort name...). Returns the number of matching rows,
    a per-study breakdown, and a few sample rows. It never returns all rows."""
    return json.dumps(search_kb(query), indent=1)


@tool
def get_opkc_record(
    patient_id: str | None = None,
    doi: str | None = None,
    study_id: str | None = None,
    time: str | None = None,
) -> str:
    """Retrieve specific OPKC rows (at most 20, with the total count). Use this
    before a REVISE: each row includes its exact current cell values and a
    'revise_target' you copy into target_rows[].match. Set the change's old_value
    to the row's current value and new_value to the correction; only include a
    field if its value actually changes.
    patient_id is a GlobalIndivID such as 'Study2024_12' (a study-local IndivID
    also works); time is in days (TimeDays). Give at least one argument."""
    return json.dumps(get_record(patient_id=patient_id, doi=doi, study_id=study_id, time=time), indent=1)


@tool
def find_opkc_duplicates(
    doi: str | None = None,
    study_id: str | None = None,
    patient_id: str | None = None,
) -> str:
    """Count and summarise OPKC rows that share a DOI, StudyID or individual
    with a paper. Use it before proposing to add (recruit) a study."""
    return json.dumps(duplicate_summary(doi=doi, study_id=study_id, patient_id=patient_id), indent=1)


@tool
def get_opkc_schema(fields: list[str] | None = None) -> str:
    """Read the shared OPKC contract. With no fields, return a compact overview
    of all canonical columns, types, tiers and observed values. Before proposing
    values, pass their canonical field names to read the full definitions,
    evidence requirements, derivations and counterexamples shared with screening.
    IndivID is study-local; GlobalIndivID is derived from StudyID and IndivID.
    """
    schema = load_schema()
    if fields:
        unknown = [name for name in fields if name not in schema["fields"]]
        if unknown:
            return json.dumps({"error": "Unknown canonical field(s): " + ", ".join(unknown)})
        return json.dumps({"version": schema.get("version"),
                           "fields": {name: schema["fields"][name] for name in fields}})
    return json.dumps(annotate_schema(schema, load_kb()))


# ------------------------------------------------------------ reading the paper / screening record
def _sentences(text: str):
    """Rough sentence/line units from the (possibly fragmentary) paper text."""
    units = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # split a line into sentences but keep each piece as it appears
        start = 0
        for m in re.finditer(r"(?<=[.!?])\s+", line):
            units.append(line[start:m.start()].strip())
            start = m.end()
        tail = line[start:].strip()
        if tail:
            units.append(tail)
    return [u for u in units if u]


@tool
def search_paper(query: str, state: Annotated[dict, InjectedState], max_hits: int = 5) -> str:
    """Search the SOURCE PAPER text for a word or phrase and return the exact
    sentences that contain it, VERBATIM. Copy one of these sentences into a
    change's Evidence 'quote' (do not edit it). Use this to ground a value in
    the paper before proposing it."""
    text = state.get("paper_text", "")
    if not text:
        return json.dumps({"error": "no paper loaded"})
    q = (query or "").strip().lower()
    if not q:
        return json.dumps({"error": "give a word or phrase to search for"})
    hits = [s for s in _sentences(text) if q in s.lower()]
    return json.dumps({"query": query, "total": len(hits), "sentences": hits[:max_hits]}, ensure_ascii=False)


@tool
def get_field_evidence(state: Annotated[dict, InjectedState], field: str = "") -> str:
    """Return the screening agent's already-verified evidence for OPKC fields
    (Pathogen, TimeDays, Biomarker, BiomarkerQuantity, AssayType, Units, DOI,
    IndivID, IndivSpecies, ...). Each item is a 'quote' from the paper or a
    'tool_call_id' you can cite directly as Evidence. Pass a field name for one
    field, or leave empty for all. Prefer this evidence: it is known to verify."""
    rec = state.get("screening") or {}
    nec = (rec.get("necessary_evidence") or {}) if isinstance(rec, dict) else {}
    if not nec:
        return json.dumps({"error": "no necessary_evidence in this record; use search_paper instead"})
    want = (field or "").strip().lower()
    out = {}
    for name, evs in nec.items():
        if want and want not in name.lower():
            continue
        items = []
        for e in (evs if isinstance(evs, list) else []):
            if e.get("quote"):
                items.append({"quote": e["quote"], "section": e.get("section")})
            elif e.get("tool_call_id"):
                items.append({"tool_call_id": e["tool_call_id"]})
        if items:
            out[name] = items[:4]
    if not out:
        return json.dumps({"error": f"no evidence for {field!r}", "available_fields": list(nec)})
    return json.dumps(out, ensure_ascii=False, indent=1)


@tool
def get_verified_data_source(state: Annotated[dict, InjectedState]) -> str:
    """Return the individual-level data source the screening agent verified for
    this paper: its location, the column mapping (which raw column is the
    individual id, the time, the measurement) and a preview of real rows.
    Use the MAPPED meaning, not the raw column name, as a value (e.g. the
    individual id column holds ids, it is not itself the species or pathogen)."""
    rec = state.get("screening") or {}
    sources = (rec.get("data_access") or {}).get("sources", []) if isinstance(rec, dict) else []
    verified = [s for s in sources if s.get("status") == "verified"] or sources
    if not verified:
        return json.dumps({"error": "no verified data source in this record"})
    out = []
    for s in verified[:3]:
        loc = s.get("location") or {}
        out.append({
            "status": s.get("status"),
            "extraction_method": s.get("extraction_method"),
            "file": loc.get("file") or loc.get("url"),
            "column_mapping": s.get("columns"),
            "preview": (s.get("preview") or [])[:4],
        })
    return json.dumps({"sources": out}, ensure_ascii=False, indent=1)


@tool
def lookup_corpus(state: Annotated[dict, InjectedState], doi: str = "") -> str:
    """Look up a paper's DOI in the retrieval/screening reference data (the wider
    pipeline's output). Tells you whether the paper is already DIGESTED into the KB
    and under which study_id, its verified data repository and file hashes, and its
    canonical title. Use this to decide recruit vs revise/no_action and to confirm a
    data source. With no doi, uses the paper under review."""
    doi = (doi or "").strip() or ((state.get("screening") or {}).get("paper") or {}).get("doi", "")
    if not doi:
        return json.dumps({"error": "no DOI given and none on the paper under review"})
    return json.dumps(corpus.lookup(doi), ensure_ascii=False, indent=1)


TOOLS = [
    search_opkc,
    get_opkc_record,
    find_opkc_duplicates,
    get_opkc_schema,
    search_paper,
    get_field_evidence,
    get_verified_data_source,
    lookup_corpus,
]
