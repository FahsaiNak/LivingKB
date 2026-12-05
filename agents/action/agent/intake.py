"""Hand-off from the screening demo to the KB-maintenance agent.

Coupling to the screener:
  - Screening run with <paper_id>/screening.json entries (or historical flat JSON) and reports/paper_status_index.json (older: outputs/)
  - OR standalone screened paper output files (schema versions declared by agents/schemas/screening_record.schema.json) containing
    {doi, status, preparation, record, data_acquisition, error}
  - fixtures/papers.json (paper text lookup, optional if text is embedded or reconstructed)

Nothing here imports the screener's code.
"""
import hashlib
import json
import os
from functools import lru_cache
import tempfile
from dataclasses import dataclass
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError
from agent import settings
from agents.common import handoff, desk_layout

SCREENING_SCHEMA = settings.store.ROOT.parents[1] / "agents/schemas/screening_record.schema.json"
SUPPORTED_SCHEMAS = frozenset(json.loads(SCREENING_SCHEMA.read_text())['properties']['schema_version']['enum'])


@lru_cache(maxsize=1)
def _validator():
    return Draft202012Validator(json.loads(SCREENING_SCHEMA.read_text()))


def is_supported_schema(version: str) -> bool:
    return isinstance(version, str) and version in SUPPORTED_SCHEMAS


def _record_schema_problem(record):
    if isinstance(record, dict) and not is_supported_schema(record.get("schema_version")):
        return f"record schema error: unsupported schema_version {record.get('schema_version')!r}"
    try:
        _validator().validate(record)
    except ValidationError as exc:
        location = ".".join(map(str, exc.path)) or "record"
        return f"record schema error at {location}: {exc.message}"
    for name in ("record_id", "paper_id"):
        if not record[name].strip():
            return f"record schema error: {name} must not be empty"
    return None


def _record_policy_problem(record):
    if record.get("review_status") == "pending":
        return "review_status=pending"
    if "final_label" in record and (record["final_label"] is None or
                                    record["final_label"] != record["label"]["status"]):
        return "final_label is unresolved or disagrees with label.status"
    if record.get("verification_resolution", {}).get("route") in {"human_review", "recovery_needed"}:
        return "verification recovery/review remains unresolved"
    if record["schema_version"] == "1.6" and record.get("verification_resolution", {}).get("route") != "resolved":
        return "verification recovery/review remains unresolved"
    return None


# Screening labels this agent acts on, and what each one implies.
LABEL_HINTS = {
    "DE": (
        "Screening found NEW individual-level data that is open and "
        "machine-readable. Expect 'recruit', unless the KB already holds "
        "rows for this study."
    ),
    "DAI": (
        "Screening says this paper is already represented in the KB "
        "(see kb_match). Find the existing rows with kb_match.study_id / "
        "kb_match.doi: the paper's own DOI may be a preprint DOI that the "
        "KB rows do not carry. Expect 'revise', 'retire' or 'no_action', "
        "not 'recruit'."
    ),
}
ELIGIBLE_LABELS = set(LABEL_HINTS)

# review_status values whose label can be trusted as a real decision.
TRUSTED_REVIEW = {"auto_accepted", "curator_reviewed"}
DEMO_REVIEW = "demo_auto_curator"   # label was copied from the gold fixture


@dataclass
class Intake:
    key: str
    record: dict
    paper_text: str
    record_path: Path
    envelope: dict | None = None
    data_acquisition: dict | None = None
    preparation: dict | None = None
    handoff: dict | None = None
    source_verified: bool = False
    paper_source_path: str | None = None
    # Concrete reasons a previous action attempt on this paper failed, preserved in the overlay
    # (prior_failure) across a retry reset. Fed to the agent so an informed retry addresses them.
    prior_failure: list | None = None

    @property
    def doi(self) -> str | None:
        return (
            (self.record.get("paper") or {}).get("doi")
            or (self.envelope or {}).get("doi")
            or (self.preparation or {}).get("doi")
            or self.key
        )

    @property
    def paper_id(self) -> str | None:
        return (
            self.record.get("paper_id")
            or (self.preparation or {}).get("paper_id")
            or (self.envelope or {}).get("doi")
        )

    @property
    def data_sources(self) -> list[dict]:
        return (self.record.get("data_access") or {}).get("sources", [])

    @property
    def artifacts(self) -> list[dict]:
        if self.data_acquisition:
            return self.data_acquisition.get("artifacts", [])
        return []


def parse_screening_payload(data: dict) -> tuple[dict, dict | None, dict | None, dict | None]:
    """Return (record, envelope, data_acquisition, preparation) from either
    an outer screening envelope or a direct screening record."""
    if isinstance(data, dict) and "record" in data and isinstance(data["record"], dict):
        record = data["record"]
        envelope = data
        data_acq = data.get("data_acquisition")
        prep = data.get("preparation")
    else:
        record = data
        envelope = None
        data_acq = None
        prep = None
    return record, envelope, data_acq, prep


def synthesize_paper_text(record: dict) -> str:
    """Build a readable paper summary with quotes and sections from the screening record
    when raw paper markdown/text file is not present on disk."""
    paper = record.get("paper") or {}
    title = paper.get("title", "")
    doi = paper.get("doi", "")
    lines = []
    if title:
        lines.append(f"# {title}\n")
    if doi:
        lines.append(f"DOI: {doi}\n")

    sections: dict[str, list[str]] = {}

    for fact in (record.get("facts") or {}).values():
        if isinstance(fact, dict):
            for ev in fact.get("evidence", []):
                q = ev.get("quote")
                if q:
                    sections.setdefault(ev.get("section") or "Extracted Quotes", []).append(q)

    for ev_list in (record.get("necessary_evidence") or {}).values():
        if isinstance(ev_list, list):
            for ev in ev_list:
                if isinstance(ev, dict):
                    q = ev.get("quote")
                    if q:
                        sections.setdefault(ev.get("section") or "Extracted Quotes", []).append(q)

    for assign in (record.get("identifier_assignments") or {}).values():
        if isinstance(assign, dict):
            for ev in assign.get("evidence", []):
                if isinstance(ev, dict):
                    q = ev.get("quote")
                    if q:
                        sections.setdefault(ev.get("section") or "Extracted Quotes", []).append(q)

    for sec_name, quotes in sections.items():
        lines.append(f"## {sec_name}")
        seen = set()
        for q in quotes:
            if q not in seen:
                seen.add(q)
                lines.append(q)
        lines.append("")

    return "\n".join(lines).strip()


def _normalize_doi(value):
    import re
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I).lower()


# A failed action attempt changed nothing in the KB; it may be retried when asked explicitly.
RETRYABLE_STATUSES = {"kb_agent_failed"}


def _legacy_streams(entry):
    """Entries written before per-stream tracking: the stream of the paper's one proposal, from its plan."""
    path = entry.get("kb_proposal_path")
    if not path or entry.get("processing_status") == "screened":
        return {}
    path = Path(path) if Path(path).is_absolute() else Path(__file__).resolve().parents[1] / path
    try:
        plan = (json.loads(path.read_text()).get("proposal") or {}).get("extraction_plan") or {}
    except (OSError, ValueError):
        return {}
    sid = plan.get("source_mapping_id")
    return {sid: {"processing_status": entry.get("processing_status")}} if sid else {}


def _entry_problem(entry, allow_demo=False, retry_failed=False, stream=None):
    if entry.get("input_error"):
        return entry["input_error"]
    allowed = {"screened"} | (RETRYABLE_STATUSES if retry_failed else set())
    streams = entry.get("streams") or _legacy_streams(entry)
    if stream and streams:
        # One proposal per measurement stream: a stream is gated by its own status, so a pending or
        # failed stream of the same paper does not block another.
        own = (streams.get(stream) or {}).get("processing_status")
        if own is not None and own not in allowed:
            return f"stream {stream[:12]} processing_status={own}"
    elif entry.get("processing_status") not in allowed:
        return f"processing_status={entry.get('processing_status')}"
    if entry.get("screening_label") not in ELIGIBLE_LABELS:
        return f"label {entry.get('screening_label')} is not actioned here"
    trusted = TRUSTED_REVIEW | ({DEMO_REVIEW} if allow_demo else set())
    if entry.get("review_status") not in trusted:
        return f"review_status={entry.get('review_status')}"
    return None


# Screening envelope statuses that mean "no usable record was produced" (so the action
# agent cannot act), mapped to a clear reason for the skip list.
_SCREENING_NOT_DONE = {
    "screening_failed": "screening failed",
    "preparation_failed": "paper preparation failed",
    "awaiting_full_text": "awaiting full text (the paper could not be retrieved)",
    "pending_recovery": "screening left recovery tasks unresolved",
    "pending_review": "screening left review unresolved",
}


def _screening_not_done(record, envelope):
    """When screening did not produce a usable record, return a clear reason, else None.
    A failed screening writes {status, error, record: null}; parse_screening_payload then
    hands `record` = the whole envelope (no schema_version). Report the envelope status/
    error rather than the misleading 'unsupported schema_version'."""
    env = envelope or (record if isinstance(record, dict) and "record" in record else None)
    if not isinstance(env, dict):
        return None
    # A genuine screening record carries schema_version; a failure envelope does not but
    # does carry a screening status / error.
    inner = env.get("record")
    if isinstance(inner, dict) and inner.get("schema_version"):
        return None
    status = env.get("status")
    reason = _SCREENING_NOT_DONE.get(status)
    if reason:
        detail = (env.get("error") or "").split(":")[0].strip()
        return f"{reason}" + (f" ({detail})" if detail and detail != reason else "")
    return None


def _index_entry_from_data(data: dict, file_path: Path, rel_base: Path) -> tuple[str, dict]:
    record, env, acq, prep = parse_screening_payload(data)
    problem = _screening_not_done(record, env) or _record_schema_problem(record)
    if any(value is not None and not isinstance(value, dict) for value in (acq, prep)):
        problem = "record schema error: acquisition/preparation must be objects"
    paper = record.get("paper") if isinstance(record, dict) else None
    doi = (env or {}).get("doi") or (paper.get("doi") if isinstance(paper, dict) else None)
    doi = _normalize_doi(doi) if isinstance(doi, str) else None
    paper_id = record.get("paper_id") if isinstance(record, dict) else None
    paper_id = paper_id if isinstance(paper_id, str) else None
    entry = {
        'entry_id':desk_layout.record_id(file_path),
        "paper_id": paper_id or doi or desk_layout.record_id(file_path),
        "record_id": record.get("record_id") if isinstance(record, dict) else None,
        # POSIX separators so the stored key and its forward-slash aliases match on every platform
        # (Windows would otherwise store 'submission\\screening.json' and miss 'submission/...').
        "record_path": file_path.relative_to(rel_base).as_posix(),
        "file_path": str(file_path.resolve()), "doi": doi,
        "screening_label": None, "review_status": "invalid", "processing_status": "invalid",
    }
    key = doi or paper_id or desk_layout.record_id(file_path)
    if problem:
        return key, {**entry, "input_error": problem}
    review = record["review"]
    review_status = ("curator_reviewed" if review.get("curator") else
                     "pending_review" if review.get("required") else "auto_accepted")
    proc_status = (env or {}).get("status") or "screened"
    if (acq or {}).get("screening_handoff_ready") is False:
        proc_status = "not_ready"
    if (env or {}).get("error"):
        proc_status = f"error: {env['error']}"
    entry.update(screening_label=record.get("final_label") if "final_label" in record else record["label"]["status"],
                 review_status=review_status,
                 processing_status=proc_status, updated_at=record["created_at"])
    problem = _record_policy_problem(record) or _entry_problem(entry, allow_demo=True)
    if problem:
        entry["input_error"] = problem
    return key, entry


def _folder(screening_dir):
    return desk_layout.run_dir(screening_dir)


def _index_path(screening_dir):
    folder = _folder(screening_dir)
    reports = folder / "reports/paper_status_index.json"
    nested = folder / "outputs/paper_status_index.json"
    direct = folder / "paper_status_index.json"
    for existing in (reports, nested, direct):
        if existing.exists():
            return existing
    if (folder / "reports").is_dir():
        return reports
    return nested if (folder / "outputs").is_dir() else direct


def _find_key(index, key):
    if key is None:
        return None
    if key in index:
        return key
    normalized = _normalize_doi(str(key))
    for candidate,entry in index.items():
        if key==entry.get('entry_id'):return candidate
    for candidate, entry in index.items():
        filename=Path(entry.get('record_path') or '').name
        aliases = (entry.get("paper_id"), entry.get("record_id"), entry.get("doi"),
                   entry.get("file_path"),entry.get('record_path'),
                   filename if filename!=desk_layout.SCREENING else f"{entry.get('entry_id')}.json")
        if key in aliases or normalized == candidate:
            return candidate
    return None


def load_index(screening_dir) -> dict:
    """Merge current screening records with statuses for the same record version.

    The JSON index is an overlay, never the only inventory of available papers.
    Re-screened records invalidate old action outcomes and checkpoint references.
    """
    folder = _folder(screening_dir)
    index = {}
    for directory in (folder / "outputs", folder):
        if not directory.is_dir():
            continue
        for path in desk_layout.entry_files(directory):
            if path.name == "paper_status_index.json":
                continue
            try:
                data = json.loads(path.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or not ({"record", "schema_version", "record_id"} & data.keys()):
                continue
            key, entry = _index_entry_from_data(data, path, directory)
            if key in index and index[key]["record_id"] != entry["record_id"]:
                entry["input_error"] = "conflicting screening records for this DOI"
            index[key] = entry
    path = _index_path(folder)
    stored = json.loads(path.read_text()) if path.exists() else {}
    overlay_statuses = {}
    for old_key, old in stored.items():
        key = _find_key(index, old_key) or _find_key(index, old.get("record_path", ""))
        if key is None:
            index[old_key] = {**old, "input_error": "screening record not found"}
            continue
        fresh = index[key]
        if old.get("record_id") == fresh["record_id"]:
            status = old.get("processing_status")
            if key in overlay_statuses and overlay_statuses[key] != status:
                index[key]["input_error"] = "conflicting action statuses for this screening record"
                continue
            overlay_statuses[key] = status
            index[key] = {**fresh, **old, "file_path": fresh["file_path"], 'record_path':fresh['record_path']}
            # Existing metadata cannot override an ineligible or invalid source.
            if fresh.get("input_error"):
                index[key]["input_error"] = fresh["input_error"]
            else:
                index[key].pop("input_error", None)
    if not index:
        raise FileNotFoundError(f"No screening records or status index under {folder}. Has the screener run?")
    if Path(screening_dir).is_file():
        key = _find_key(index, str(Path(screening_dir).resolve()))
        if key is not None:
            return {key: index[key]}
    return index


def list_ready(screening_dir, allow_demo=False):
    """Return ready canonical keys and explanations for skipped records."""
    ready, skipped = [], []
    for key, entry in load_index(screening_dir).items():
        reason = _entry_problem(entry, allow_demo)
        if reason:
            skipped.append((key, reason))
        else:
            ready.append(key)
    return ready, skipped


def _paper_text(screening_dir, paper_id, record=None) -> str:
    fixtures = Path(screening_dir) / "fixtures"
    papers_path = fixtures / "papers.json"
    if papers_path.exists():
        papers = json.loads(papers_path.read_text())
        if paper_id in papers:
            meta = papers[paper_id]
            # The screener's loader reads "file"; its newer example metadata uses "paper_md".
            rel = meta.get("file") or meta.get("paper_md")
            if not rel:
                raise KeyError(f"papers.json[{paper_id}] has neither 'file' nor 'paper_md'")
            return (fixtures / rel).read_bytes().decode('utf-8')
        elif record is None:
            raise ValueError(f"{paper_id}: not in fixtures/papers.json, cannot load its text")

    # If papers.json is absent or paper_id is not in it, try adjacent files
    candidate_paths = [
        Path(screening_dir) / f"{paper_id}.md",
        Path(screening_dir) / f"{paper_id}.txt",
        Path(screening_dir) / "outputs" / f"{paper_id}.md",
        Path(screening_dir) / "outputs" / f"{paper_id}.txt",
    ]
    for cp in candidate_paths:
        if cp.exists():
            return cp.read_text(encoding="utf-8")

    if record is not None:
        return synthesize_paper_text(record)

    raise ValueError(f"{paper_id}: not in fixtures/papers.json, cannot load its text")


def load_intake(screening_dir, key=None, allow_demo=False, retry_failed=False, stream=None) -> Intake:
    """Load one record plus its paper text, refusing anything unsafe to act on."""
    requested = Path(screening_dir)
    s_path = _folder(screening_dir)
    if requested.is_file():
        key = str(requested.resolve())
    elif key and Path(key).is_file():
        key = str(Path(key).resolve())
    index = load_index(s_path)
    matched_key = _find_key(index, key)
    if matched_key is None:
        raise ValueError(f"{key}: not ready for KB maintenance (key not in index)")
    entry = index[matched_key]
    reason = _entry_problem(entry, allow_demo, retry_failed, stream)
    if reason:
        hint = '; re-run with --retry-failed' if entry.get('processing_status') in RETRYABLE_STATUSES else ''
        raise ValueError(f"{key}: not ready for KB maintenance ({reason}{hint})")
    paths = [s_path / "outputs" / entry["record_path"], s_path / entry["record_path"]]
    if entry.get("file_path"):
        paths.append(Path(entry["file_path"]))
    record_path = next((path for path in paths if path.is_file()), None)
    if record_path is None:
        raise ValueError(f"{key}: not ready for KB maintenance (screening record not found)")
    payload = json.loads(record_path.read_text(encoding="utf-8"))
    record, envelope, data_acquisition, preparation = parse_screening_payload(payload)
    _, current = _index_entry_from_data(payload, record_path, record_path.parent)
    reason = _entry_problem(current, allow_demo, retry_failed)
    if reason:
        raise ValueError(f"{key}: not ready for KB maintenance ({reason})")
    if record["record_id"] != entry["record_id"]:
        raise ValueError(f"{key}: index and record disagree on record_id; re-screen it")

    text = None
    bundle = (envelope or {}).get("handoff")
    source_verified = False
    paper_source_path = None
    if bundle is not None:
        if not isinstance(bundle, dict) or bundle.get('version') != '1' or bundle.get('record_id') != record['record_id']:
            raise ValueError('Handoff version/record identity mismatch')
        if not bundle.get('paper'):
            raise ValueError('Full-text handoff unavailable; resolve the full_text task')
        text = handoff.read_verified(record_path.parent, bundle['paper']).decode('utf-8')
        if 'sha256:' + handoff.sha256(text.encode()) != record['paper']['content_hash']:
            raise ValueError('Handoff paper hash mismatch with screening record')
        source_verified = True
        paper_source_path = str((record_path.parent / bundle['paper']['path']).resolve())
    fixtures_dir = s_path / "fixtures" if s_path.is_dir() else record_path.parent / "fixtures"
    if text is None and (fixtures_dir / "papers.json").exists():
        try:
            text = _paper_text(fixtures_dir.parent, record["paper_id"])
            digest = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
            if digest != record["paper"]["content_hash"]:
                raise ValueError(f"{key}: paper text changed since screening "
                                 f"(hash mismatch); re-screen before acting")
            source_verified = True
            meta = json.loads((fixtures_dir / 'papers.json').read_text())[record['paper_id']]
            paper_source_path = str((fixtures_dir / (meta.get('file') or meta['paper_md'])).resolve())
        except ValueError as e:
            if "hash mismatch" in str(e):
                raise
            text = None

    if text is None:
        candidate_text_files = [
            record_path.with_suffix(".md"),
            record_path.with_suffix(".txt"),
            record_path.parent / f"{record.get('paper_id')}.md",
            record_path.parent / f"{record.get('paper_id')}.txt",
        ]
        for tf in candidate_text_files:
            if tf.exists():
                text = tf.read_bytes().decode('utf-8')
                if 'sha256:' + hashlib.sha256(text.encode()).hexdigest() != record['paper']['content_hash']:
                    raise ValueError('Adjacent paper hash mismatch; re-screen before acting')
                source_verified = True
                paper_source_path = str(tf.resolve())
                break

    if text is None:
        text = synthesize_paper_text(record)

    prior_failure = entry.get("prior_failure") if isinstance(entry.get("prior_failure"), list) else None
    return Intake(matched_key, record, text, record_path, envelope, data_acquisition, preparation,
                  bundle, source_verified, paper_source_path, prior_failure=prior_failure)


def mark_status(screening_dir, key, record_id, status, stream=None, **extra):
    """Update processing_status for one paper, atomically.

    Refuses if the entry now points at a different record (the screener
    re-screened the paper meanwhile). Sequential writers only, like the
    screener's own index writes.
    """
    path = _index_path(screening_dir)
    index = load_index(_folder(screening_dir))
    canonical = _find_key(index, key)
    entry = index.get(canonical)
    if entry is None or entry.get("record_id") != record_id:
        raise RuntimeError(f"{key}: index entry changed since intake; status not updated")
    if entry.get("input_error") == "screening record not found":
        raise RuntimeError(f"{key}: screening record changed since intake; status not updated")
    path.parent.mkdir(parents=True, exist_ok=True)

    if stream and not entry.get("streams"):
        # First stream recorded on an entry from before stream tracking: keep its existing proposal as
        # its own stream, so a pending review is not lost when the paper-level fields are overwritten.
        legacy = _legacy_streams(entry)
        for sid in legacy:
            if sid != stream:
                entry["streams"] = {sid: {"processing_status": entry.get("processing_status"),
                                          **{k: v for k, v in entry.items() if k.startswith("kb_")}}}
    entry["processing_status"] = status
    entry.update({f"kb_{k}": v for k, v in extra.items() if v is not None})
    if stream:   # per measurement stream (source mapping): its own status, thread and proposal
        entry.setdefault("streams", {})[stream] = {"processing_status": status,
                                                   **{f"kb_{k}": v for k, v in extra.items() if v is not None}}
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(index, f, indent=2)
    os.replace(tmp, path)


def export_handoff(screening_dir, key, inbox, output, *, artifact_root=None, allow_demo=False):
    """Export an existing ready decision without rerunning retrieval or screening."""
    index = load_index(screening_dir)
    canonical = _find_key(index, key)
    if canonical is None:
        raise ValueError('Screening key not in index')
    reason = _entry_problem(index[canonical], allow_demo)
    if reason:
        raise ValueError(f'Screening record is not ready: {reason}')
    source = Path(index[canonical]['file_path'])
    data = json.loads(source.read_text())
    _, current = _index_entry_from_data(data, source, source.parent)
    reason = _entry_problem(current, allow_demo)
    if reason:
        raise ValueError(f'Screening record is not ready: {reason}')
    record, envelope, _, _ = parse_screening_payload(data)
    row = dict(envelope) if envelope else {'record': record, 'status': 'screened'}
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / source.parent.name / desk_layout.SCREENING if source.name==desk_layout.SCREENING else output/source.name
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        raise ValueError('Export destination already exists; use a fresh output folder')
    row['handoff'] = handoff.build(row, inbox, destination.parent, artifact_root=artifact_root)
    if not row['handoff']['paper']:
        raise ValueError('Cannot export without verified full-text bytes: ' + str(row['handoff']['unresolved']))
    with destination.open('x') as stream:
        json.dump(row, stream, indent=2)
    return destination


def proposal_links(record) -> dict:
    """Fields the graph stamps onto a proposal itself (never trusted to the LLM).

    source_doi is the screened paper's DOI (a preprint DOI for preprints).
    study_id comes from kb_match, because for a DAI paper the existing KB
    rows are filed under the matched study, not under the preprint's DOI.
    """
    if isinstance(record, dict) and "record" in record and isinstance(record["record"], dict):
        record = record["record"]
    paper = record.get("paper") or {}
    links = {"screening_record_id": record.get("record_id"),
             "source_doi": paper.get("doi")}
    match = record.get("kb_match")
    if match and match.get("study_id"):
        links["study_id"] = match["study_id"]
    return {k: v for k, v in links.items() if v}


# ------------------------------------------------------------ prompt context
def _short(value, limit):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "...[truncated]"


def screening_context(record, tool_result_chars=1200) -> str:
    """Readable summary of a screening record for the agent's prompt."""
    if isinstance(record, dict) and "record" in record and isinstance(record["record"], dict):
        envelope = record
        record = record["record"]
    else:
        envelope = None

    label = record["label"]
    lines = [
        "SCREENING RESULT",
        f"record_id: {record['record_id']}",
        f"label: {label['status']} (derived by agents: {label['derived']}; rule: {label['rule']})",
        f"hint: {LABEL_HINTS.get(label['status'], '')}",
        f"paper: doi={record['paper'].get('doi')} preprint={record['paper'].get('is_preprint')} "
        f"version={record['paper'].get('version')}",
        f"study_type: {record.get('study_type')}",
        f"kb_match: {_short(record.get('kb_match'), 600)}",
        "",
        "FACTS (value, evidence):",
    ]
    for name, fact in (record.get("facts") or {}).items():
        ev = []
        for e in fact.get("evidence", []):
            ev.append(f"tool:{e['tool_call_id']}" if e.get("tool_call_id")
                      else f"quote:{e.get('quote', '')!r}")
        lines.append(f"- {name} = {fact.get('value')}  [{'; '.join(ev)}]")
    lines += ["", f"necessary_fields: {_short(record.get('necessary_fields'), 600)}",
              f"open_questions: {_short(record.get('open_questions'), 600)}"]

    # Verified Data Sources (from new screening output format)
    sources = (record.get("data_access") or {}).get("sources", [])
    if sources:
        lines += ["", "VERIFIED DATA SOURCES:"]
        for s in sources:
            loc = s.get("location") or {}
            cols = s.get("columns") or {}
            target = loc.get("file") or loc.get("url") or loc.get("local_path")
            sheet_info = f", sheet: {loc.get('sheet')}" if loc.get("sheet") else ""
            lines.append(f"- source ({s.get('status')}): {target} "
                         f"[method: {s.get('extraction_method')}{sheet_info}]")
            if cols:
                lines.append(f"  columns: individual_id={cols.get('individual_id')} "
                             f"time={cols.get('time')} measurement={cols.get('measurement')}")
            preview = s.get("preview")
            if preview and len(preview) > 0:
                header = preview[0]
                lines.append(f"  table header: {header}")
                if len(preview) > 1:
                    lines.append(f"  sample row: {preview[1]}")

    # Identifier assignments (from new screening output format)
    id_assign = record.get("identifier_assignments") or {}
    if id_assign:
        lines += ["", "IDENTIFIER ASSIGNMENTS:"]
        for k, v in id_assign.items():
            basis = v.get("basis") if isinstance(v, dict) else str(v)
            lines.append(f"- {k}: {basis}")

    # Necessary evidence summary (from new screening output format)
    nec_ev = record.get("necessary_evidence") or {}
    if nec_ev:
        lines += ["", "NECESSARY EVIDENCE:"]
        for field, ev_list in nec_ev.items():
            if isinstance(ev_list, list):
                quotes = [e.get("quote", "") for e in ev_list if e.get("quote")]
                if quotes:
                    lines.append(f"- {field}: {quotes[0]!r}")

    # Data acquisition summary (from envelope)
    acq = (envelope or {}).get("data_acquisition")
    if acq:
        lines += [
            "",
            "DATA ACQUISITION:",
            f"status: {acq.get('status')}; handoff_ready: {acq.get('screening_handoff_ready')}; "
            f"downloaded_files: {acq.get('data_files_downloaded')}",
        ]

    lines += ["", "UPSTREAM TOOL LOG (cite by id):"]
    for e in record.get("tool_log", []):
        lines.append(f"[{e['id']}] {e['tool']}({_short(e['args'], 200)}) -> "
                     f"{_short(e['result'], tool_result_chars)}")
    return "\n".join(lines)
