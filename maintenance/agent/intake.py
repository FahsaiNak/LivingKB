"""Hand-off from the screening demo to the KB-maintenance agent.

Coupling to the screener:
  - Screening directory with outputs/paper_status_index.json and outputs/<paper_id>.json
  - OR standalone screened paper output files (schema 1.0 - 1.4) containing
    {doi, status, preparation, record, data_acquisition, error}
  - fixtures/papers.json (paper text lookup, optional if text is embedded or reconstructed)

Nothing here imports the screener's code.
"""
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_SCHEMA = "1.0"
SUPPORTED_SCHEMAS = {"1.0", "1.1", "1.2", "1.3", "1.4"}


def is_supported_schema(version: str) -> bool:
    if not isinstance(version, str):
        return False
    if version in SUPPORTED_SCHEMAS:
        return True
    parts = version.split(".")
    return len(parts) == 2 and parts[0] == "1" and parts[1].isdigit()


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


def _outputs(screening_dir) -> Path:
    return Path(screening_dir) / "outputs"


def _index_entry_from_data(data: dict, file_path: Path, rel_base: Path) -> tuple[str, dict]:
    record, env, acq, prep = parse_screening_payload(data)
    doi = (env or {}).get("doi") or (record.get("paper") or {}).get("doi")
    paper_id = (prep or {}).get("paper_id") or record.get("paper_id")
    record_id = record.get("record_id")
    label = (record.get("label") or {}).get("status")

    review = record.get("review") or {}
    if review.get("curator"):
        review_status = "curator_reviewed"
    elif review.get("required"):
        review_status = "pending_review"
    else:
        review_status = "auto_accepted"

    if env and env.get("status"):
        proc_status = env["status"]
    elif acq and acq.get("screening_handoff_ready") is False:
        proc_status = "not_ready"
    else:
        proc_status = "screened"
    if env and env.get("error"):
        proc_status = f"error: {env['error']}"

    rel_path = file_path.name
    try:
        rel_path = str(file_path.relative_to(rel_base))
    except ValueError:
        pass

    entry = {
        "paper_id": paper_id or doi or file_path.stem,
        "record_id": record_id,
        "screening_label": label,
        "review_status": review_status,
        "processing_status": proc_status,
        "record_path": rel_path,
        "updated_at": record.get("created_at") or (env or {}).get("created_at", ""),
        "file_path": str(file_path),
        "doi": doi,
    }
    key = doi or paper_id or file_path.stem
    return key, entry


def load_index(screening_dir) -> dict:
    s_path = Path(screening_dir)
    # 1. Single file passed directly
    if s_path.is_file():
        try:
            data = json.loads(s_path.read_text(encoding="utf-8"))
            key, entry = _index_entry_from_data(data, s_path, s_path.parent)
            return {key: entry}
        except Exception as e:
            raise FileNotFoundError(f"Cannot load screening file {s_path}: {e}")

    # 2. Existing paper_status_index.json
    path = _outputs(screening_dir) / "paper_status_index.json"
    if not path.exists() and (s_path / "paper_status_index.json").exists():
        path = s_path / "paper_status_index.json"
    if path.exists():
        return json.loads(path.read_text())

    # 3. Dynamic scan for screened paper outputs in outputs/ or screening_dir
    candidate_dirs = []
    if _outputs(screening_dir).is_dir():
        candidate_dirs.append(_outputs(screening_dir))
    if s_path.is_dir():
        candidate_dirs.append(s_path)

    index = {}
    ignored_names = {"paper_status_index.json", "papers.json", "repos.json", "mock_responses.json"}
    for c_dir in candidate_dirs:
        for json_file in c_dir.glob("*.json"):
            if json_file.name in ignored_names:
                continue
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and ("record" in data or "schema_version" in data or "record_id" in data):
                    key, entry = _index_entry_from_data(data, json_file, c_dir)
                    if key and key not in index:
                        index[key] = entry
            except Exception:
                continue

    if index:
        return index

    raise FileNotFoundError(f"No status index at {_outputs(screening_dir) / 'paper_status_index.json'}. Has the screener run?")


def list_ready(screening_dir, allow_demo=False):
    """Return (ready_keys, skipped) where skipped is [(key, reason)]."""
    ready, skipped = [], []
    trusted = TRUSTED_REVIEW | ({DEMO_REVIEW} if allow_demo else set())
    for key, e in load_index(screening_dir).items():
        if e.get("processing_status") != "screened":
            skipped.append((key, f"processing_status={e.get('processing_status')}"))
        elif e.get("screening_label") not in ELIGIBLE_LABELS:
            skipped.append((key, f"label {e.get('screening_label')} is not actioned here"))
        elif e.get("review_status") not in trusted:
            skipped.append((key, f"review_status={e.get('review_status')}"))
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
            return (fixtures / rel).read_text()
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


def load_intake(screening_dir, key=None, allow_demo=False) -> Intake:
    """Load one record plus its paper text, refusing anything unsafe to act on."""
    s_path = Path(screening_dir)
    entry = None

    # Determine if screening_dir or key directly points to a file
    if s_path.is_file():
        record_path = s_path
        key = key or s_path.stem
    elif key and Path(key).is_file():
        record_path = Path(key)
        key = Path(key).stem
    elif key and (s_path / key).is_file():
        record_path = s_path / key
    elif key and (_outputs(screening_dir) / key).is_file():
        record_path = _outputs(screening_dir) / key
    else:
        index = load_index(screening_dir)
        ready, skipped = list_ready(screening_dir, allow_demo)

        matched_key = key
        if key not in index:
            for k, e in index.items():
                if e.get("paper_id") == key or e.get("doi") == key or e.get("record_id") == key or Path(e.get("record_path", "")).name == key:
                    matched_key = k
                    break

        if matched_key not in ready:
            reason = dict(skipped).get(matched_key or key, "key not in index")
            raise ValueError(f"{key}: not ready for KB maintenance ({reason})")

        entry = index[matched_key]
        candidate_paths = [
            _outputs(screening_dir) / entry["record_path"],
            s_path / entry["record_path"],
            Path(entry.get("file_path", "")),
        ]
        record_path = next((p for p in candidate_paths if p and p.exists()), None)
        if not record_path:
            record_path = _outputs(screening_dir) / entry["record_path"]

    raw = record_path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    record, envelope, data_acquisition, preparation = parse_screening_payload(payload)

    schema_ver = record.get("schema_version")
    if not is_supported_schema(str(schema_ver)):
        raise ValueError(f"{key}: record schema {schema_ver!r}, "
                         f"expected {SUPPORTED_SCHEMA!r}")
    if entry and record.get("record_id") and entry.get("record_id") and record["record_id"] != entry["record_id"]:
        raise ValueError(f"{key}: index and record disagree on record_id; re-screen it")

    text = None
    fixtures_dir = s_path / "fixtures" if s_path.is_dir() else record_path.parent / "fixtures"
    if (fixtures_dir / "papers.json").exists():
        try:
            text = _paper_text(fixtures_dir.parent, record["paper_id"])
            digest = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
            if digest != record["paper"]["content_hash"]:
                raise ValueError(f"{key}: paper text changed since screening "
                                 f"(hash mismatch); re-screen before acting")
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
                text = tf.read_text(encoding="utf-8")
                break

    if text is None:
        text = synthesize_paper_text(record)

    resolved_key = key or (record.get("paper") or {}).get("doi") or record.get("paper_id") or record_path.stem
    return Intake(resolved_key, record, text, record_path, envelope, data_acquisition, preparation)


def mark_status(screening_dir, key, record_id, status, **extra):
    """Update processing_status for one paper, atomically.

    Refuses if the entry now points at a different record (the screener
    re-screened the paper meanwhile). Sequential writers only, like the
    screener's own index writes.
    """
    out_dir = _outputs(screening_dir)
    path = out_dir / "paper_status_index.json"
    if not path.exists():
        if (Path(screening_dir) / "paper_status_index.json").exists():
            path = Path(screening_dir) / "paper_status_index.json"
        else:
            target_dir = out_dir if out_dir.exists() else Path(screening_dir)
            target_dir.mkdir(parents=True, exist_ok=True)
            path = target_dir / "paper_status_index.json"
            path.write_text("{}")

    index = json.loads(path.read_text())
    entry = index.get(key)
    if entry is None:
        for k, e in index.items():
            if e.get("record_id") == record_id or e.get("paper_id") == key or e.get("doi") == key:
                entry = e
                break

    if entry is None:
        entry = {
            "record_id": record_id,
            "processing_status": status,
        }
        index[key] = entry
    elif entry.get("record_id") != record_id:
        raise RuntimeError(f"{key}: index entry changed since intake; status not updated")

    entry["processing_status"] = status
    entry.update({f"kb_{k}": v for k, v in extra.items() if v is not None})
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(index, f, indent=2)
    os.replace(tmp, path)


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
