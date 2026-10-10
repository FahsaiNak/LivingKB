"""Hand-off from the screening demo to the KB-maintenance agent.

The only coupling to the screener is its files:

  <screening_dir>/outputs/paper_status_index.json   status index (key = DOI or paper_id)
  <screening_dir>/outputs/<paper_id>.json           Screening Record (schema 1.0)
  <screening_dir>/fixtures/papers.json              paper text lookup

Nothing here imports the screener's code.
"""
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_SCHEMA = "1.0"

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


def _outputs(screening_dir) -> Path:
    return Path(screening_dir) / "outputs"


def load_index(screening_dir) -> dict:
    path = _outputs(screening_dir) / "paper_status_index.json"
    if not path.exists():
        raise FileNotFoundError(f"No status index at {path}. Has the screener run?")
    return json.loads(path.read_text())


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


def _paper_text(screening_dir, paper_id) -> str:
    fixtures = Path(screening_dir) / "fixtures"
    papers = json.loads((fixtures / "papers.json").read_text())
    if paper_id not in papers:
        raise ValueError(f"{paper_id}: not in fixtures/papers.json, cannot load its text")
    meta = papers[paper_id]
    # The screener's loader reads "file"; its newer example metadata uses "paper_md".
    rel = meta.get("file") or meta.get("paper_md")
    if not rel:
        raise KeyError(f"papers.json[{paper_id}] has neither 'file' nor 'paper_md'")
    return (fixtures / rel).read_text()


def load_intake(screening_dir, key, allow_demo=False) -> Intake:
    """Load one record plus its paper text, refusing anything unsafe to act on."""
    ready, skipped = list_ready(screening_dir, allow_demo)
    if key not in ready:
        reason = dict(skipped).get(key, "key not in index")
        raise ValueError(f"{key}: not ready for KB maintenance ({reason})")

    entry = load_index(screening_dir)[key]
    record_path = _outputs(screening_dir) / entry["record_path"]
    record = json.loads(record_path.read_text())

    if record.get("schema_version") != SUPPORTED_SCHEMA:
        raise ValueError(f"{key}: record schema {record.get('schema_version')!r}, "
                         f"expected {SUPPORTED_SCHEMA!r}")
    if record["record_id"] != entry["record_id"]:
        raise ValueError(f"{key}: index and record disagree on record_id; re-screen it")

    text = _paper_text(screening_dir, record["paper_id"])
    digest = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
    if digest != record["paper"]["content_hash"]:
        raise ValueError(f"{key}: paper text changed since screening "
                         f"(hash mismatch); re-screen before acting")
    return Intake(key, record, text, record_path)


def mark_status(screening_dir, key, record_id, status, **extra):
    """Update processing_status for one paper, atomically.

    Refuses if the entry now points at a different record (the screener
    re-screened the paper meanwhile). Sequential writers only, like the
    screener's own index writes.
    """
    path = _outputs(screening_dir) / "paper_status_index.json"
    index = json.loads(path.read_text())
    entry = index.get(key)
    if entry is None or entry.get("record_id") != record_id:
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
    links = {"screening_record_id": record["record_id"],
             "source_doi": record["paper"].get("doi")}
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
              f"open_questions: {_short(record.get('open_questions'), 600)}",
              "", "UPSTREAM TOOL LOG (cite by id):"]
    for e in record.get("tool_log", []):
        lines.append(f"[{e['id']}] {e['tool']}({_short(e['args'], 200)}) -> "
                     f"{_short(e['result'], tool_result_chars)}")
    return "\n".join(lines)
