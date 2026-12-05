"""KB-maintenance agent CLI.

  python run_maintenance.py queue
  python run_maintenance.py run-screened KEY
  python run_maintenance.py run-screened --all --interactive
  python run_maintenance.py run paper.md
  python run_maintenance.py approve THREAD_ID
  python run_maintenance.py reject THREAD_ID

Choose the model (flags go before the command):
  python run_maintenance.py --provider openai --model gpt-4o-mini run-screened KEY
  python run_maintenance.py --provider anthropic run-screened --all
  python run_maintenance.py --provider openai --base-url http://localhost:1234/v1 --model my-model run paper.md
  python run_maintenance.py --verifier-provider anthropic run-screened KEY

Progress:
  - Displays the total number of papers before a batch starts.
  - Displays the current paper number and elapsed time.
  - Saves batch progress to reports/action_batch_progress.json.
  - Prints a final completed/failed/skipped summary.
  - Uses a unique batch ID for each execution.

The screener's folder comes from --screening-dir or $SCREENING_DIR.
Papers whose label was copied from the gold fixture (demo_auto_curator)
are skipped unless --allow-demo is given.
"""

import argparse
import os
import uuid
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from langgraph.types import Command

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agents.common import runtime, desk_layout, memory


# ---------------------------------------------------------------------------
# Model configuration
# ---------------------------------------------------------------------------

def _model_args():
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    p.add_argument("--config", type=Path, help="user configuration JSON")

    g = p.add_argument_group("model selection (put these BEFORE the command)")
    g.add_argument(
        "--provider",
        choices=["ollama", "openai", "anthropic"],
        help="default: $KB_PROVIDER or ollama",
    )
    g.add_argument(
        "--model",
        help="model name, default: $KB_MODEL or the provider's default",
    )
    g.add_argument("--base-url", help="custom endpoint, e.g. http://localhost:1234/v1")
    g.add_argument("--verifier-provider", choices=["ollama", "openai", "anthropic"])
    g.add_argument("--verifier-model")
    return p


if __name__ == "__main__":
    _parser = _model_args()
    _pre, _ = _parser.parse_known_args()

    try:
        if _pre.config:
            os.environ["LIVINGKB_CONFIG"] = str(
                _pre.config.expanduser().resolve()
            )
        runtime.load()
    except ValueError as exc:
        _parser.error(str(exc))

    for _value, _env in (
        (_pre.provider, "KB_PROVIDER"),
        (_pre.model, "KB_MODEL"),
        (_pre.base_url, "KB_BASE_URL"),
        (_pre.verifier_provider, "KB_VERIFIER_PROVIDER"),
        (_pre.verifier_model, "KB_VERIFIER_MODEL"),
    ):
        if _value:
            os.environ[_env] = _value


from agent import application, intake, llm, settings, trajectory, usage
from maintain_graph import graph  # noqa: E402


# ---------------------------------------------------------------------------
# Status and progress tracking
# ---------------------------------------------------------------------------

STATUS_MAP = {
    "applied": "kb_updated",
    "approved_manual": "kb_proposal_approved",
    "rejected": "kb_proposal_rejected",
    "no_change": "kb_no_change",
    "failed": "kb_agent_failed",
    "needs_digitization": "kb_review_pending",
    "needs_source_bytes": "kb_review_pending",
}

_HUMAN_DECISION = {
    "applied": "approve",
    "approved_manual": "approve",
    "rejected": "reject",
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _format_duration(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        return f"{hours}h {minutes}m {seconds}s"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def _config(thread_id):
    return {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": 80,
    }


def _new_thread(label):
    return f"{label}-{uuid.uuid4().hex}"


def _paper_identity(result):
    """Return (title, DOI) for this run."""
    paper = ((result.get("screening") or {}).get("paper")) or {}
    title = paper.get("title")
    proposal = result.get("proposal")

    doi = (
        paper.get("doi")
        or getattr(proposal, "source_doi", None)
        or result.get("screening_key")
    )

    return title, doi


def _short(value, limit=160):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


class BatchProgress:
    """Track the progress and outcome of a run-screened --all batch.

    Progress is saved after every paper so the report remains useful if
    processing is interrupted.
    """

    def __init__(self, screening_dir, total, skipped=None):
        self.screening_dir = Path(screening_dir)
        self.total = total
        self.batch_id = uuid.uuid4().hex[:12]
        self.started_at = time.time()
        self.completed = 0
        self.failed = 0
        self.skipped = 0
        self.current = None
        self.results = []
        self.initially_skipped = skipped or []

        reports = self.screening_dir / "reports"
        reports.mkdir(parents=True, exist_ok=True)

        self.report_path = reports / "action_batch_progress.json"

        self._save("running")

    def _payload(self, status):
        elapsed = time.time() - self.started_at

        return {
            "batch_id": self.batch_id,
            "status": status,
            "started_at": datetime.fromtimestamp(
                self.started_at, timezone.utc
            ).isoformat(timespec="seconds"),
            "updated_at": _now(),
            "finished_at": _now() if status == "finished" else None,
            "total_papers": self.total,
            "completed_papers": self.completed,
            "failed_papers": self.failed,
            "skipped_papers": self.skipped + len(self.initially_skipped),
            "current_paper": self.current,
            "elapsed_seconds": round(elapsed, 2),
            "elapsed": _format_duration(elapsed),
            "initially_skipped": self.initially_skipped,
            "results": self.results,
        }

    def _save(self, status="running"):
        """Atomically save progress to avoid leaving a partial JSON file."""
        payload = self._payload(status)
        temporary = self.report_path.with_suffix(".tmp")

        try:
            temporary.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            temporary.replace(self.report_path)
        except OSError as exc:
            print(f"WARNING: Could not save batch progress: {exc}")

    def start_paper(self, number, key):
        self.current = {
            "number": number,
            "key": key,
            "started_at": _now(),
        }

        print("\n" + "=" * 76)
        print(f"PAPER {number} OF {self.total}")
        print(f"KEY: {key}")
        print(f"BATCH: {self.batch_id}")
        print("=" * 76)

        self._save()

    def finish_paper(self, key, status, elapsed, error=None):
        self.completed += 1

        if status == "failed":
            self.failed += 1
        elif status == "skipped":
            self.skipped += 1

        entry = {
            "key": key,
            "status": status,
            "elapsed_seconds": round(elapsed, 2),
            "elapsed": _format_duration(elapsed),
            "finished_at": _now(),
        }

        if error:
            entry["error"] = str(error)

        self.results.append(entry)
        self.current = None

        self._save()

        print("\n" + "-" * 76)
        print(
            f"PROGRESS: {self.completed}/{self.total} papers processed"
        )
        print(f"RESULT: {key} -> {status}")
        print(f"PAPER TIME: {_format_duration(elapsed)}")

        if self.total:
            percentage = self.completed / self.total * 100
            print(f"OVERALL: {percentage:.1f}%")

        print("-" * 76)

    def finish(self):
        elapsed = time.time() - self.started_at
        status = "finished"

        self._save(status)

        print("\n" + "=" * 76)
        print("BATCH PROCESSING FINISHED")
        print("=" * 76)
        print(f"Batch ID:          {self.batch_id}")
        print(f"Total papers:      {self.total}")
        print(f"Processed:         {self.completed}")
        print(f"Failed:            {self.failed}")
        print(f"Skipped:           {self.skipped + len(self.initially_skipped)}")
        print(f"Total elapsed:     {_format_duration(elapsed)}")
        print(f"Progress report:   {self.report_path}")
        print("=" * 76)


# ---------------------------------------------------------------------------
# Mapper amendment reporting
# ---------------------------------------------------------------------------

def _change_lines(change):
    """Readable before -> after lines for one Mapper change."""
    field = change.get("field")
    before = change.get("before") or {}
    after = change.get("after") or {}

    if field != "*":
        return [f"  {field}: {_short(before)} -> {_short(after)}"]

    lines = []

    for key in (
        "time_unit",
        "time_anchor",
        "time_quote",
        "time_quote_source",
        "raw_scale",
        "raw_units",
        "cohort",
    ):
        if before.get(key) != after.get(key):
            lines.append(
                f"  {key}: {_short(before.get(key))} -> "
                f"{_short(after.get(key))}"
            )

    old = before.get("bindings") or {}
    new = after.get("bindings") or {}

    for name in sorted(set(old) | set(new)):
        if old.get(name) != new.get(name):
            lines.append(
                f"  {name}: {_short(old.get(name))} -> "
                f"{_short(new.get(name))}"
            )

    return lines or ["  (no field-level differences)"]


def print_mapping_amendment(amendment):
    """Show the Mapper's amendment before approval."""
    if not amendment:
        return

    print(
        "\nMAPPER AMENDMENT "
        "(screened source interpretation changed before extraction): "
        f"{amendment.get('status')} via {amendment.get('method', '?')}"
    )

    if amendment.get("error"):
        print("  error:", amendment["error"])

    for issue in amendment.get("issues_before") or []:
        print("  resolved/open issue before:", issue)

    for issue in amendment.get("issues_after") or []:
        print("  still open:", issue)

    for change in amendment.get("changes") or []:
        for line in _change_lines(change):
            print(line)


# ---------------------------------------------------------------------------
# Workflow result display
# ---------------------------------------------------------------------------

def print_result(result):
    print("\n" + "=" * 70 + "\nWORKFLOW RESULT\n" + "=" * 70)

    print(
        "Status:",
        "awaiting review"
        if result.get("__interrupt__")
        else result.get("status"),
    )

    title, doi = _paper_identity(result)

    if title:
        print("PAPER:", title)

    if doi:
        print("DOI:", doi)

    proposal = result.get("proposal")

    if proposal:
        print(
            f"\nACTION: {proposal.action}"
            f"\n\nREASONING:\n{proposal.reasoning_summary}"
            f"\n\nCONFIDENCE: {proposal.confidence}"
            "\n\nCHANGES:"
        )

        for change in proposal.changes:
            print(
                f"  {change.field}: "
                f"{change.old_value!r} -> {change.new_value!r}"
            )

    validation = result.get("validation")

    if validation:
        print("\nVALIDATION:", validation.valid)

        for error in validation.errors:
            print("  ERROR:", error)

        for warning in validation.warnings:
            print("  WARNING:", warning)

    verification = result.get("verification")

    if verification:
        print(
            "\nVERIFICATION:",
            verification.approved,
            "\n  ",
            verification.summary,
        )

        for error in verification.errors:
            print("  ERROR:", error)

    for failure in result.get("failure") or []:
        print("  FAILURE:", failure)

    others = (
        (result.get("planning_context") or {}).get("other_sources") or []
    )

    if others:
        print(
            f"\nOTHER VERIFIED TABLES ({len(others)}), best first -- "
            "extract one next with "
            "run-screened <KEY> --source-mapping-id <ID>:"
        )

        for other in others:
            where = (
                (other.get("file") or "?").rsplit("/", 1)[-1]
                + (
                    f" [{other['sheet']}]"
                    if other.get("sheet")
                    else ""
                )
            )

            print(
                f"  {other.get('source_mapping_id')}  "
                f"{where}  "
                f"measurement={other.get('measurement')}  "
                f"({other.get('readiness')})"
            )

    pending = result.get("__interrupt__")

    memory_note = (
        pending[0].value.get("memory_note")
        if pending
        else None
    )

    if memory_note:
        print("\n" + memory_note)

    from maintain_graph import mapping_amendment as _amendment

    print_mapping_amendment(
        pending[0].value.get("mapping_amendment")
        if pending
        else _amendment(result)
    )

    review_path = (
        pending[0].value.get("proposal_path")
        if pending
        else None
    )

    if review_path or result.get("proposal_path"):
        print(
            "\nProposal saved:",
            review_path or result["proposal_path"],
        )

    if result.get("application_plan"):
        plan = result["application_plan"]

        print(
            f"\nConcrete row operations: "
            f"{len(plan['operations'])}; "
            f"KB before: {plan['before_sha256']}"
        )

        print("Exact diff:", review_path or result.get("proposal_path"))

    if result.get("receipt_path"):
        print("Application receipt:", result["receipt_path"])

# ---------------------------------------------------------------------------
# Interactive review and source tracking
# ---------------------------------------------------------------------------

def _ask_human(result, config):
    """Prompt in-process, resume the graph until it stops pausing."""
    while result.get("__interrupt__"):
        payload = result["__interrupt__"][0].value

        print_result(result)

        for warning in payload.get("warnings", []):
            print("  WARNING:", warning)

        answer = input(
            "\nApprove this change? [approve/reject]: "
        ).strip().lower()

        result = graph.invoke(
            Command(
                resume="approve" if answer == "approve" else "reject"
            ),
            config,
        )

    return result


def _stream_count(result):
    known = result.get("planning_context") or {}
    return len(known.get("sources") or [])


def active_stream(result):
    """Return the source mapping (measurement stream) this run extracted."""
    known = result.get("planning_context") or {}
    sources = known.get("sources") or []
    index = known.get("active_source_index", 0)

    return result.get("source_mapping_id") or (
        sources[index].get("source_mapping_id")
        if 0 <= index < len(sources)
        else None
    )


def _record_status(result, thread_id):
    """Write this run's outcome into the screener's status index."""
    key = result.get("screening_key")

    if not key:
        return

    if result.get("__interrupt__"):
        status = "kb_review_pending"
    else:
        status = STATUS_MAP.get(
            result.get("status"),
            "kb_agent_failed",
        )

    try:
        intake.mark_status(
            result["screening_dir"],
            key,
            result["screening_record_id"],
            status,
            stream=active_stream(result),
            thread_id=thread_id,
            proposal_path=result.get("proposal_path"),
            receipt_path=result.get("receipt_path"),
            application_id=result.get("application_id"),
        )

    except (RuntimeError, OSError) as exc:
        if not result.get("receipt_path"):
            raise

        print(
            "KB application has a durable receipt; "
            "screening status needs reconciliation:",
            exc,
        )

        print(
            "Replay without inserting again: "
            "python run_maintenance.py recover-application",
            result["application_id"],
        )
        return

    print(f"Index: {key} -> {status}")


REVIEW_COLUMNS = [
    "GlobalIndivID",
    "InfectionID",
    "TimeDays",
    "SampleID",
    "BiomarkerQuantity",
    "Units",
    "BelowLOD",
    "LOD_max",
    "SampleSource",
]


def _md(text, limit=220):
    return (
        " ".join(
            str(text if text is not None else "").split()
        )
        .replace("|", "\\|")[:limit]
    )


def _unique(items):
    seen = set()
    output = []

    for item in items or []:
        key = re.sub(
            r"[\W_]+",
            " ",
            str(item).replace(
                "(restated by the verifier) ",
                "",
            ),
        ).casefold().strip()[:200]

        if key not in seen:
            seen.add(key)
            output.append(item)

    return output


# ---------------------------------------------------------------------------
# Human-readable proposal review
# ---------------------------------------------------------------------------

def review_markdown(proposal, thread_id=None, other_sources=None):
    """Create a human-readable review of one saved proposal."""
    plan = (
        (proposal.get("proposal") or {}).get("extraction_plan")
        or {}
    )

    application_plan = proposal.get("application_plan") or {}

    rows = [
        operation.get("after") or {}
        for operation in application_plan.get("operations") or []
    ]

    verification = proposal.get("verification") or {}
    decision = proposal.get("decision")

    lines = [
        f"# Review: {proposal.get('screening_record_id') or 'proposal'}",
        "",
        (
            f"- **Outcome:** {decision} · "
            f"action `{(proposal.get('proposal') or {}).get('action')}` · "
            f"**{len(rows)} rows** to add"
            + (
                f" · KB before `{str(application_plan.get('before_sha256'))[:12]}`"
                if rows
                else ""
            )
        ),
        (
            f"- **Verifier:** "
            f"{'approved' if verification.get('approved') else 'not approved'}"
        ),
    ]

    if thread_id and decision == "review_pending":
        lines += [
            f"- **Decide** (from `agents/action`): "
            f"`python run_maintenance.py approve {thread_id}` "
            f"or `python run_maintenance.py reject {thread_id}`"
        ]

    confirm = _unique(
        list(proposal.get("warnings") or [])
        + list(verification.get("warnings") or [])
    )

    if confirm:
        lines += [
            "",
            "## Decisions to confirm (tick them in ../action_tasks.md)",
            "",
        ] + [
            f"- {_md(warning, 400)}"
            for warning in confirm
        ]

    fields = plan.get("fields") or {}

    if fields:
        lines += [
            "",
            "## How each KB field is sourced",
            "",
            "| Field | From | Evidence quote |",
            "| --- | --- | --- |",
        ]

        for name, binding in fields.items():
            source = (
                f"column `{binding.get('column')}`"
                if binding.get("column")
                else f"value **{_md(binding.get('value'), 60)}**"
            )

            lines.append(
                f"| {name} | {source} | "
                f"{_md(binding.get('quote'), 160) or '—'} |"
            )

        lines += [
            "",
            f"Time: unit `{plan.get('time_unit')}`, "
            f"anchor `{_md(plan.get('time_anchor'), 80)}`, "
            f"evidence `{_md(plan.get('time_quote'), 120)}`",
        ]

    amendment = proposal.get("mapping_amendment") or {}

    if amendment:
        lines += [
            "",
            "## Mapper (screened interpretation changed before extraction)",
            "",
            f"- result: {amendment.get('status')} via {amendment.get('method')}",
        ]

        for change in amendment.get("changes") or []:
            lines += [
                f"- {_md(line.strip(), 300)}"
                for line in _change_lines(change)
            ]

        lines += [
            f"- still open: {_md(issue)}"
            for issue in amendment.get("issues_after") or []
        ]

    problems = _unique(
        list(verification.get("errors") or [])
        + [
            failure
            for failure in proposal.get("failure") or []
            if "Repeated identical invalid proposal" not in failure
        ]
    )

    if problems:
        lines += [
            "",
            "## Problems blocking approval",
            "",
        ] + [
            f"- {_md(problem, 400)}"
            for problem in problems
        ]

    if rows:
        picks = rows[:5]

        picks += [
            row
            for row in rows
            if row.get("SampleID")
        ][:2]

        picks += [
            row
            for row in rows
            if str(row.get("BelowLOD")) == "true"
        ][:2]

        picks = [
            row
            for index, row in enumerate(picks)
            if row not in picks[:index]
        ][:10]

        lines += [
            "",
            f"## Sample rows ({len(picks)} of {len(rows)})",
            "",
            "| " + " | ".join(REVIEW_COLUMNS) + " |",
            "| " + " | ".join("---" for _ in REVIEW_COLUMNS) + " |",
        ]

        lines += [
            "| "
            + " | ".join(
                _md(row.get(column), 40)
                for column in REVIEW_COLUMNS
            )
            + " |"
            for row in picks
        ]

        constants = {
            column: rows[0].get(column)
            for column in (
                "Pathogen",
                "IndivSpecies",
                "AssayType",
                "Biomarker",
                "StudyID",
                "DOI",
            )
        }

        lines += [
            "",
            "Same on every row: "
            + ", ".join(
                f"{key} = `{_md(value, 60)}`"
                for key, value in constants.items()
            ),
        ]

    if other_sources:
        lines += [
            "",
            "## Other verified tables (extract next with `--source-mapping-id`)",
            "",
        ]

        lines += [
            f"- `{other.get('source_mapping_id')}` "
            f"{(other.get('file') or '').rsplit('/', 1)[-1]}"
            + (
                f" [{other['sheet']}]"
                if other.get("sheet")
                else ""
            )
            + f" — {other.get('measurement')} ({other.get('readiness')})"
            for other in other_sources
        ]

    return "\n".join(lines).rstrip() + "\n"


def write_review(
    proposal_path,
    thread_id=None,
    other_sources=None,
    screening_dir=None,
    paper_key=None,
    stream=None,
):
    """Write a human-readable review summary and return its path."""
    path = Path(proposal_path)

    text = review_markdown(
        json.loads(path.read_text()),
        thread_id,
        other_sources,
    )

    text += f"\nFull proposal and exact diff: `{path.resolve()}`\n"

    if screening_dir:
        text = text.replace(
            "\n",
            "\n\nBack to the checklist: [action_tasks.md](../action_tasks.md)\n",
            1,
        )

        key = (
            paper_key
            or (
                path.name.split("-")[1]
                if path.name.count("-") >= 2
                else path.stem
            )
        )

        name = re.sub(
            r"[^A-Za-z0-9]+",
            "_",
            str(key),
        ).strip("_")

        if stream:
            name += f"__{stream[:8]}"

        target = (
            Path(screening_dir)
            / "reports"
            / "action_reviews"
            / f"{name}.md"
        )

        target.parent.mkdir(parents=True, exist_ok=True)

    else:
        target = path.with_name(
            path.name.removesuffix(".json") + ".review.md"
        )

    target.write_text(text)
    return target


# ---------------------------------------------------------------------------
# Mapping task report
# ---------------------------------------------------------------------------

def record_mapping_task(result):
    """Keep reports/source_mapping_tasks.md current."""
    from maintain_graph import mapping_amendment

    screening_dir = result.get("screening_dir")
    key = result.get("screening_key")

    known = result.get("planning_context") or {}
    sources = known.get("sources") or []
    index = known.get("active_source_index", 0)

    if not (
        screening_dir
        and key
        and 0 <= index < len(sources)
    ):
        return None

    source = sources[index]
    amendment = mapping_amendment(result) or {}

    reports = Path(screening_dir) / "reports"
    store_path = reports / "source_mapping_tasks.json"

    try:
        store = json.loads(store_path.read_text())
    except (OSError, ValueError):
        store = {}

    entry_key = (
        f"{key}|{source.get('source_mapping_id')}"
    )

    readiness = source.get("extraction_readiness") or {}
    ready = readiness.get("status") == "ready"

    if ready:
        store.pop(entry_key, None)

    else:
        store[entry_key] = {
            "paper": key,
            "source_mapping_id": source.get("source_mapping_id"),
            "file": (source.get("file") or "").rsplit("/", 1)[-1],
            "sheet": source.get("sheet"),
            "open_issues": (
                amendment.get("issues_after")
                or readiness.get("issues", [])
            ),
            "mapper": (
                amendment.get("method")
                or amendment.get("status")
                or "not run"
            ),
            "action_status": (
                result.get("status")
                or (
                    "awaiting review"
                    if result.get("__interrupt__")
                    else None
                )
            ),
        }

    reports.mkdir(parents=True, exist_ok=True)

    store_path.write_text(
        json.dumps(store, indent=2) + "\n"
    )

    lines = [
        "# Source mapping tasks",
        "",
        (
            f"{len(store)} selected data sources could not be mapped "
            "automatically by action (the Mapper ran first)."
        ),
        "",
        "> Fix the evidence for each listed issue, then re-run action for that source:",
        "> `python run_maintenance.py --screening-dir <run> run-screened <paper> --source-mapping-id <id>`",
        "",
    ]

    for item in store.values():
        where = item["file"]

        if item.get("sheet"):
            where += f" [{item['sheet']}]"

        lines += [
            f"## {item['paper']} · `{where}`",
            "",
            f"- source mapping id: `{item['source_mapping_id']}`",
            f"- Mapper: {item['mapper']}; action: {item['action_status']}",
            "- still open:",
        ]

        lines += [
            f"  - {issue}"
            for issue in item["open_issues"]
        ] or [
            "  - (none recorded)"
        ]

        lines.append("")

    (
        reports / "source_mapping_tasks.md"
    ).write_text(
        "\n".join(lines).rstrip() + "\n"
    )

    return entry_key

# A single source run can fail because the one source extraction produced no usable
# observations (the wrong measurement column or table, BUG-05). When the caller did not
# pin a specific source, the next-ranked verified alternative is tried automatically
# (BUG-07). Bounded so a run never fans out across every table on the paper.
MAX_SOURCE_FALLBACKS = 3

# Failures that mean "this source cannot yield observations", so another table is worth trying.
# A repeated-proposal give-up or a human/verification rejection is NOT a source problem.
_SOURCE_LEVEL_FAILURE = re.compile(
    r"(?i)no complete observations|measurement column is likely wrong|"
    r"selected measurement column|choose another verified table|"
    r"Duplicate or conflicting measurement identity|names a pathogen classification")


# A pure time/date-conversion drop ("...the measurement column X is fine...") is NOT a source-level
# failure: every verified table of the paper shares the same time column structure, so swapping
# tables cannot help. The fix is a date-alignment origin, handled on the selected source.
_TIME_ONLY_FAILURE = re.compile(r"(?i)the measurement column .* is fine|could not be read as a day number")


def _is_source_level_failure(result) -> bool:
    """True when a failed result's cause is the selected source itself (a wrong measurement column or
    a conflicting identity), not the proposal and not a time-only conversion drop."""
    if (result or {}).get("status") != "failed":
        return False
    text = "\n".join(result.get("failure") or [])
    if _TIME_ONLY_FAILURE.search(text):
        return False   # trying another table will not fix a time-column/date-origin problem
    return bool(_SOURCE_LEVEL_FAILURE.search(text))


def _ranked_alternatives(result, tried):
    """Verified alternative source mappings, best first, excluding ones already tried.
    Skips sources with no measurement column: they cannot supply the selected quantity."""
    others = (result.get("planning_context") or {}).get("other_sources") or []
    return [o["source_mapping_id"] for o in others
            if o.get("source_mapping_id") and o["source_mapping_id"] not in tried
            and o.get("measurement")]


def _remember_decision(result):
    """Persist the human's approve/reject decision for this paper, when one was made this run."""
    try:
        path = memory.store_path()
    except (ValueError, OSError):
        return
    if path is None or result.get('__interrupt__'):
        return
    decision = _HUMAN_DECISION.get(result.get('status'))
    if not decision:
        return
    title, doi = _paper_identity(result)
    if not doi:
        return
    proposal = result.get('proposal')
    warnings = (result.get('validation').warnings if result.get('validation') else None) or []
    try:
        memory.remember_action(path, doi, decision=decision,
                               action=getattr(proposal, 'action', None),
                               warnings=warnings, source_mapping_id=active_stream(result),
                               record_id=result.get('screening_record_id'),
                               proposal_path=result.get('proposal_path'))
    except (ValueError, OSError) as exc:
        print('human decision not remembered:', exc)


def _record_tokens(result, thread_id):
    """Report this run's token usage and append it to KB_TOKEN_LOG when set.

    Called once per source run (a paper may run several streams; the orchestrator sums them per
    paper). Always prints a human-readable line so token spend is visible even without the log."""
    _, doi = _paper_identity(result)
    status = ("awaiting_review" if result.get("__interrupt__") else result.get("status"))
    snapshot = usage.record_run(thread_id, screening_key=result.get("screening_key"),
                                doi=doi, status=status,
                                extra={"stream": active_stream(result)})
    if snapshot:
        print(f"TOKENS (this run): input={snapshot['input_tokens']} "
              f"output={snapshot['output_tokens']} total={snapshot['total_tokens']} "
              f"over {snapshot['model_calls']} model call(s)")


def _record_trajectory(result, thread_id):
    """Write this thread's node-by-node agent trajectory to an output file."""
    _, doi = _paper_identity(result)
    path = trajectory.record(graph, _config(thread_id), result, thread_id,
                             screening_key=result.get("screening_key"), doi=doi)
    if path:
        print("Trajectory:", path)


def _finish(result, thread_id):
    print_result(result)
    _record_status(result, thread_id)
    _remember_decision(result)
    _record_tokens(result, thread_id)
    _record_trajectory(result, thread_id)
    try:
        record_mapping_task(result)
    except (OSError, ValueError, KeyError) as exc:
        print('source mapping task report not updated:', exc)
    pending = result.get('__interrupt__')
    path = (pending[0].value.get('proposal_path') if pending else None) or result.get('proposal_path')
    if path and Path(path).exists():
        try:
            review = write_review(path, thread_id, (result.get('planning_context') or {}).get('other_sources'),
                                  result.get('screening_dir'), result.get('screening_key'),
                                  active_stream(result) if _stream_count(result) > 1 else None)
            print('Review summary:', review)
        except (OSError, ValueError, KeyError) as exc:
            print('review summary not written:', exc)
    if result.get('screening_dir'):
        try:
            from review_report import write_action_tasks
            print('Action tasks:', write_action_tasks(result['screening_dir']))
        except (OSError, ValueError, KeyError) as exc:
            print('action task list not written:', exc)
    if result.get("__interrupt__"):
        print(f"\nPaused for review. Resume with:\n  python run_maintenance.py approve {thread_id}"
              f"\n  python run_maintenance.py reject {thread_id}")


def run_screened(screening_dir, key, allow_demo=False, interactive=False,
                 source_mapping_id=None, retry_failed=False, auto_recruit=None,
                 auto_approve=False):
    """Run action against the best source, falling back to ranked alternatives on a
    source-level failure. Explicitly pinning source_mapping_id disables the fallback."""
    result = _run_source_once(
        screening_dir,
        key,
        allow_demo,
        interactive,
        source_mapping_id,
        retry_failed,
        auto_recruit,
        auto_approve,
    )
    if source_mapping_id is not None or not _is_source_level_failure(result):
        return result

    tried, attempts = set(), 0
    plan = getattr(result.get("proposal"), "extraction_plan", None) if result.get("proposal") else None
    if plan and plan.source_mapping_id:
        tried.add(plan.source_mapping_id)
    primary_failure = result.get("failure") or []
    for mapping in _ranked_alternatives(result, tried):
        if attempts >= MAX_SOURCE_FALLBACKS:
            break
        attempts += 1
        tried.add(mapping)
        print(f"\nPrimary source produced no observations; automatically trying verified "
              f"alternative {mapping[:12]} ({attempts}/{MAX_SOURCE_FALLBACKS}).")
        alternative = _run_source_once(
            screening_dir,
            key,
            allow_demo,
            interactive,
            mapping,
            retry_failed,
            auto_recruit,
            auto_approve,
        )
        if not _is_source_level_failure(alternative):
            # A usable proposal (recruit/revise/no_action/review): record the recovery path taken.
            alternative["recovered_from_sources"] = sorted(tried - {mapping})
            return alternative
        result = alternative
    if attempts:
        result.setdefault("failure", primary_failure)
        result["failure"] = list(dict.fromkeys(
            (result.get("failure") or []) +
            [f"Tried {attempts} verified alternative table(s) automatically; none produced "
             f"complete observations. Manual source review is required."]))
    return result


def _run_source_once(
    screening_dir,
    key,
    allow_demo=False,
    interactive=False,
    source_mapping_id=None,
    retry_failed=False,
    auto_recruit=None,
    auto_approve=False,
):
    item = intake.load_intake(
        screening_dir, key, allow_demo, retry_failed, stream=source_mapping_id
    )

    if item.handoff:
        from agent.planning import prefer_offset_time
        item.handoff = prefer_offset_time(
            item.handoff, Path(item.record_path).resolve().parent
        )

    thread_id = _new_thread(f"kb-{item.record['record_id']}")
    config = _config(thread_id)

    state = {
        'source_mapping_id': source_mapping_id,
        "auto_recruit": settings.auto_recruit() if auto_recruit is None else auto_recruit,
        "paper_path": str(item.record_path.resolve()),
        "paper_text": item.paper_text,
        "handoff": item.handoff,
        "source_verified": item.source_verified,
        "paper_source_path": item.paper_source_path,
        "screening": item.record,
        "screening_dir": str(Path(screening_dir).resolve()),
        "screening_key": item.key,
        "screening_record_id": item.record["record_id"],
        'workflow_configuration': settings.effective_config(),
        "attempt": 0,
        "max_attempts": runtime.load()['action']['max_attempts'],
        "agent_feedback": [],
        "status": "running",
    }

    if item.envelope:
        state["envelope"] = item.envelope
    if item.data_acquisition:
        state["data_acquisition"] = item.data_acquisition
    if item.preparation:
        state["preparation"] = item.preparation
    if item.prior_failure:
        # Informed retry: a previous attempt failed for these concrete reasons. The proposer and
        # explorer see them so this attempt addresses them instead of repeating the same mistake.
        state["prior_failure"] = item.prior_failure
        print(f"INFORMED RETRY: {len(item.prior_failure)} reason(s) from the previous failed attempt "
              "will be shown to the agent.")

    run_folder = desk_layout.run_dir(item.record_path)
    reports = desk_layout.reports_dir(run_folder)

    if not reports.is_dir():
        reports = run_folder

    record_configuration(
        reports, state['workflow_configuration'], thread_id
    )

    print(f"\n{'=' * 70}")
    print(f"STARTING PAPER: {key}")
    print(f"THREAD: {thread_id}")
    print(f"{'=' * 70}")
    print("Workflow started. Processing may take several minutes.")

    # Count tokens for THIS source run only: reset the shared tracker before the graph runs, so the
    # per-paper total recorded in _finish covers exactly this paper's model calls (planner, mapper,
    # verifier, all structured/tool-bound wrappers).
    usage.reset_usage()

    result = graph.invoke(state, config)

    # Automatically approve any pending proposals using the
    # existing LangGraph approval/resume mechanism.
    if auto_approve:
        while result.get("__interrupt__"):
            print(
                f"\nAUTO-APPROVING proposal for paper: {key}"
            )

            result = graph.invoke(
                Command(resume="approve"),
                config,
            )

    elif interactive:
        result = _ask_human(result, config)

    _finish(result, thread_id)
    return result


def record_configuration(reports, configuration, thread_id):
    """Record each distinct action configuration and its associated threads."""
    path = Path(reports) / 'action_configuration.json'

    try:
        saved = json.loads(path.read_text())['configurations']
    except (OSError, ValueError, KeyError, TypeError):
        saved = []

    entry = next(
        (e for e in saved if e.get('configuration') == configuration),
        None
    )

    if entry is None:
        entry = {'configuration': configuration, 'threads': []}
        saved.append(entry)

    if thread_id not in entry['threads']:
        entry['threads'].append(thread_id)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(
        {'configurations': saved}, indent=2
    ) + '\n')

    return path


def run_standalone(paper_path, interactive=False, auto_recruit=None):
    p = Path(paper_path)

    if p.suffix.lower() == ".json":
        return run_screened(
            str(p.parent),
            p.name,
            interactive=interactive,
            auto_recruit=auto_recruit
        )

    thread_id = _new_thread(p.stem)
    config = _config(thread_id)

    print(f"\n{'=' * 70}")
    print(f"STARTING STANDALONE PAPER: {p.name}")
    print(f"THREAD: {thread_id}")
    print(f"{'=' * 70}")

    result = graph.invoke({
        "paper_path": str(paper_path),
        "paper_text": p.read_bytes().decode("utf-8"),
        "source_verified": True,
        "paper_source_path": str(p.resolve()),
        "auto_recruit": settings.auto_recruit() if auto_recruit is None else auto_recruit,
        'workflow_configuration': settings.effective_config(),
        "attempt": 0,
        "max_attempts": runtime.load()['action']['max_attempts'],
        "agent_feedback": [],
        "status": "running",
    }, config)

    if interactive:
        result = _ask_human(result, config)

    _finish(result, thread_id)
    return result


def resume(thread_id, decision):
    print(f"\nResuming workflow: {thread_id}")
    result = graph.invoke(
        Command(resume=decision),
        _config(thread_id)
    )
    _finish(result, thread_id)


def recover_application(application_id):
    receipt = application.recover(application_id)

    context = (
        application.journal(application_id)['plan'].get('context') or {}
    )

    print('Application receipt:', receipt['receipt_path'])

    if context.get('screening_key'):
        try:
            intake.mark_status(
                context['screening_dir'],
                context['screening_key'],
                context['screening_record_id'],
                'kb_updated',
                receipt_path=receipt['receipt_path'],
                application_id=application_id
            )
        except (RuntimeError, OSError) as exc:
            print(
                'KB application is recorded; screening status '
                'needs reconciliation:',
                exc
            )

    return receipt


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[_model_args()]
    )

    ap.add_argument(
        "--screening-dir",
        default=os.environ.get("SCREENING_DIR"),
        help="A screening run folder, e.g. desk/runs/<run>"
    )

    sub = ap.add_subparsers(dest="command")

    q = sub.add_parser("queue")
    q.add_argument("--allow-demo", action="store_true")

    r = sub.add_parser("run-screened")
    r.add_argument("key", nargs="?")
    r.add_argument("--all", action="store_true")
    r.add_argument("--allow-demo", action="store_true")
    r.add_argument(
        '--interactive',
        action=argparse.BooleanOptionalAction,
        default=runtime.load()['execution']['interactive']
    )
    r.add_argument('--source-mapping-id')
    r.add_argument('--all-streams', action='store_true')
    r.add_argument('--retry-failed', action='store_true')
    r.add_argument(
        '--auto-recruit',
        action=argparse.BooleanOptionalAction,
        default=settings.auto_recruit()
    )
    r.add_argument(
        '--auto-approve',
        action=argparse.BooleanOptionalAction,
        default=False,
        help=(
            "automatically approve proposals that pause for "
            "pending approval"
        ),
    )

    s = sub.add_parser("run")
    s.add_argument("paper")
    s.add_argument(
        '--interactive',
        action=argparse.BooleanOptionalAction,
        default=runtime.load()['execution']['interactive']
    )
    s.add_argument(
        '--auto-recruit',
        action=argparse.BooleanOptionalAction,
        default=settings.auto_recruit()
    )
    

    sub.add_parser("approve").add_argument("thread_id")

    review_parser = sub.add_parser("review")
    review_parser.add_argument("proposal", type=Path)
    review_parser.add_argument("--thread-id")
    review_parser.add_argument("--paper-key")

    sub.add_parser("reject").add_argument("thread_id")
    sub.add_parser('recover-application').add_argument('application_id')

    export = sub.add_parser(
        'export-handoff',
        help='Reuse a ready screening decision with portable source bytes'
    )
    export.add_argument('key')
    export.add_argument('--inbox', required=True, type=Path)
    export.add_argument('--artifact-root', type=Path)
    export.add_argument('--output', required=True, type=Path)
    export.add_argument('--allow-demo', action='store_true')

    a = ap.parse_args()

    key_is_file = (
        getattr(a, 'key', None)
        and Path(a.key).is_file()
    )

    if (
        a.command in ('queue', 'run-screened', 'export-handoff')
        and not a.screening_dir
        and not key_is_file
    ):
        ap.error(
            '--screening-dir is required: '
            'provide a screening run folder'
        )

    if a.command in ("run-screened", "run"):
        print(
            f"\nModel: {llm.describe('main')} "
            f"| Verifier: {llm.describe('verifier')}"
        )

    if a.command == "queue":
        ready, skipped = intake.list_ready(
            a.screening_dir,
            a.allow_demo
        )

        print("\n" + "=" * 70)
        print("MAINTENANCE QUEUE")
        print("=" * 70)
        print(f"Total ready papers: {len(ready)}")
        print(f"Total skipped papers: {len(skipped)}")

        for key in ready:
            print(f"  READY: {key}")

        for key, why in skipped:
            print(f"  SKIPPED: {key}: {why}")

    elif a.command == "run-screened":

        if a.all:
            keys = intake.list_ready(
                a.screening_dir,
                a.allow_demo
            )[0]

        elif a.key:
            key_path = Path(a.key)

            if key_path.is_file():
                keys = [key_path.name]
                a.screening_dir = str(key_path.parent)
            else:
                keys = [a.key]

        else:
            ap.error("Give a KEY or --all")

        total = len(keys)
        completed = 0
        failed = 0
        paused = 0

        import time
        start_time = time.monotonic()

        print("\n" + "=" * 70)
        print("BATCH MAINTENANCE STARTED")
        print("=" * 70)
        print(f"Total papers queued: {total}")
        print(f"Completed: 0 / {total}")
        print("=" * 70)

        for index, key in enumerate(keys, start=1):

            elapsed = time.monotonic() - start_time

            print("\n" + "#" * 70)
            print(f"PAPER {index} OF {total}")
            print(f"Progress: {index - 1}/{total} completed")
            print(f"Elapsed: {elapsed / 60:.1f} minutes")
            print(f"Current paper: {key}")
            print("#" * 70)

            try:
                result = run_screened(
                    a.screening_dir,
                    key,
                    a.allow_demo,
                    a.interactive,
                    a.source_mapping_id,
                    a.retry_failed,
                    a.auto_recruit,
                    a.auto_approve,
                )

                if result.get("__interrupt__"):
                    paused += 1
                elif result.get("status") == "failed":
                    failed += 1
                else:
                    completed += 1

                if a.all_streams:
                    for other in (
                        (result or {}).get('planning_context') or {}
                    ).get('other_sources') or []:

                        print(
                            f"\n===== NEXT STREAM "
                            f"{other.get('source_mapping_id', '')[:12]} "
                            f"OF {key}"
                        )

                        try:
                            stream_result = run_screened(
                                a.screening_dir,
                                key,
                                a.allow_demo,
                                a.interactive,
                                other['source_mapping_id'],
                                a.retry_failed,
                                a.auto_recruit,
                                a.auto_approve,
                            )

                            if stream_result.get("__interrupt__"):
                                paused += 1
                            elif stream_result.get("status") == "failed":
                                failed += 1
                            else:
                                completed += 1

                        except ValueError as exc:
                            print('Skipped stream:', exc)

            except Exception as exc:
                failed += 1
                import traceback
                print(f"\nERROR processing {key}: {exc!r}")
                traceback.print_exc()
                print("Continuing with the next paper.")

            elapsed = time.monotonic() - start_time
            processed = index

            print("\n" + "-" * 70)
            print("BATCH PROGRESS")
            print("-" * 70)
            print(f"Papers processed: {processed}/{total}")
            print(f"Successful: {completed}")
            print(f"Failed: {failed}")
            print(f"Awaiting review: {paused}")
            print(f"Elapsed time: {elapsed / 60:.1f} minutes")
            print("-" * 70)

        elapsed = time.monotonic() - start_time

        print("\n" + "=" * 70)
        print("BATCH PROCESSING FINISHED")
        print("=" * 70)
        print(f"Total papers in batch: {total}")
        print(f"Completed: {completed}")
        print(f"Failed: {failed}")
        print(f"Awaiting human review: {paused}")
        print(f"Total elapsed time: {elapsed / 60:.1f} minutes")
        print("=" * 70)

        if paused:
            print(
                "\nSome papers are awaiting approval. "
                "Use the displayed thread IDs with the approve/reject commands."
            )

        print("\nAll queued papers have been processed.")

    elif a.command == "run":
        run_standalone(
            a.paper,
            a.interactive,
            a.auto_recruit
        )

    elif a.command == "review":
        print(
            'Review summary:',
            write_review(
                a.proposal,
                a.thread_id,
                screening_dir=a.screening_dir,
                paper_key=a.paper_key
            )
        )

    elif a.command == "approve":
        resume(a.thread_id, "approve")

    elif a.command == "reject":
        resume(a.thread_id, "reject")

    elif a.command == 'recover-application':
        recover_application(a.application_id)

    elif a.command == 'export-handoff':
        print(
            intake.export_handoff(
                a.screening_dir,
                a.key,
                a.inbox,
                a.output,
                artifact_root=a.artifact_root,
                allow_demo=a.allow_demo
            )
        )

    else:
        ap.print_help()


if __name__ == "__main__":
    main()