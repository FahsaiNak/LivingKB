
#!/usr/bin/env python3
"""Run the action agent over a folder of ALREADY-DIGESTED papers,
then diff the resulting knowledge base against the authoritative baseline CSV.

The paper inventory and screening statuses come from the SCREENER'S OWN output in
<run>/reports/index.csv (falling back to summary.json), never from the action agent's
paper_status_index.json. The action overlay is only cleared so readiness re-derives from the
screener; it is read back afterwards only to report what the action agent did this run.

Steps:
  1. Copy the source digested folder into a fresh run directory
     under desk/runs/<run-name> (skip with --in-place).
  2. Clear previous action-run outcomes so readiness is always re-derived from the screener output
     (this happens every run; --no-reset is accepted but ignored).
  3. Back up and empty the working KB
     (skip with --keep-kb).
  4. Run run_maintenance.py run-screened --all --retry-failed.
  5. With --second-pass, run a second action pass that retries ONLY the papers that failed in the
     first pass, processing each paper once (--retry-failed, no --all-streams), adding to the same
     KB. Successful pass-1 outcomes are left untouched and are not re-run.

Thorough mode (--thorough, on by default) combs each paper harder and approves every eligible
paper by enabling the action agent's lenient extraction, un-actionable acceptance and auto-recruit
for the run (via environment overrides; the shipped config.json defaults are unchanged). Pass
--no-thorough to keep the plain action defaults.
  6. Diff the resulting KB against the baseline.

Progress monitoring:
  - Initial total paper count and screening-status breakdown (from index.csv).
  - Live action-agent paper progress.
  - Final status breakdown (action outcomes over the screener inventory).
  - Total execution time.

Usage:
  .venv/Scripts/python.exe scripts/run_opkc_digested.py \
      --source desk/runs/11-28/opkc_digested \
      --run-name opkc_digested_rerun \
      --auto-recruit

  .venv/Scripts/python.exe scripts/run_opkc_digested.py \
      --source desk/runs/11-28/opkc_digested \
      --in-place --keep-kb --no-reset
"""

import argparse
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time

from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

OG_CSV = (
    REPO
    / "KB"
    / "opkc-og"
    / "combined_cleaned_data_published.csv"
)

WORKING_KB = (
    REPO
    / "KB"
    / "opkc"
    / "opkc.csv"
)

ACTION_DIR = REPO / "agents" / "action"


# Previous action statuses that should be reset
# when starting a fresh processing run.
RESETTABLE = {
    "kb_review_pending",
    "kb_updated",
    "kb_no_change",
    "kb_no_action",
    "kb_proposal_approved",
    "kb_proposal_rejected",
    "kb_agent_failed",
}


def log(msg):
    print(
        f"[{dt.datetime.now():%H:%M:%S}] {msg}",
        flush=True,
    )


# Interpreter used by action/diff subprocesses.
# Can be overridden with --python.
_PYTHON = None


def python_exe():
    if _PYTHON:
        return _PYTHON

    for candidate in (
        REPO / ".venv/bin/python",
        REPO / ".venv/Scripts/python.exe",
    ):
        if candidate.exists():
            return str(candidate)

    return sys.executable


def reports_index(run_dir: Path) -> Path:
    """The action status overlay the action agent writes/reads, resolved the SAME way the action
    agent resolves it (agents/action/agent/intake._index_path): prefer an existing file, then the
    nested reports/ location when reports/ is a directory (the action agent writes there), then
    outputs/, then the run dir. Resolving this consistently matters because the overlay usually does
    not exist yet before pass 1 runs; a path that disagrees with where the agent writes would make
    the pass-2 reset read the wrong (absent) file and clear nothing."""

    nested = run_dir / "reports" / "paper_status_index.json"
    outputs = run_dir / "outputs" / "paper_status_index.json"
    direct = run_dir / "paper_status_index.json"

    for existing in (nested, outputs, direct):
        if existing.exists():
            return existing

    if (run_dir / "reports").is_dir():
        return nested
    return outputs if (run_dir / "outputs").is_dir() else direct


def _reports_dir(run_dir: Path) -> Path:
    """The screener's reports folder (holds index.csv, summary.json), or the run dir itself."""
    nested = run_dir / "reports"
    return nested if nested.is_dir() else run_dir


def screening_index_path(run_dir: Path) -> Path:
    """The screener's own paper inventory (index.csv), independent of any action run."""
    return _reports_dir(run_dir) / "index.csv"


def screening_summary_path(run_dir: Path) -> Path:
    """The screener's full per-paper output (summary.json), independent of any action run."""
    return _reports_dir(run_dir) / "summary.json"


def load_screening_index(run_dir: Path) -> dict:
    """Read the screener's index.csv into {paper_id: {doi, status, review_status, ...}}.

    This is the screener's authoritative inventory and status; the action agent never writes it.
    Falls back to summary.json when index.csv is absent (older runs)."""
    path = screening_index_path(run_dir)
    if path.exists():
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        index = {}
        for row in rows:
            key = (row.get("resolved_paper_id") or row.get("paper_id") or row.get("doi") or "").strip()
            if not key:
                continue
            index[key] = {
                "paper_id": row.get("paper_id"),
                "doi": (row.get("doi") or "").strip() or None,
                "screening_status": (row.get("status") or "").strip() or "unknown",
                "label": (row.get("final_label") or row.get("derived_label")
                          or row.get("proposed_label") or "").strip() or None,
                "review_status": (row.get("review_status") or "").strip() or None,
                "acquisition_status": (row.get("acquisition_status") or "").strip() or None,
                "error": (row.get("error") or "").strip() or None,
            }
        return index

    summary = screening_summary_path(run_dir)
    if summary.exists():
        data = json.loads(summary.read_text(encoding="utf-8"))
        index = {}
        for entry in (data if isinstance(data, list) else []):
            key = (entry.get("paper_id") or entry.get("doi") or "").strip()
            if not key:
                continue
            index[key] = {
                "paper_id": entry.get("paper_id"),
                "doi": entry.get("doi"),
                "screening_status": entry.get("status") or "unknown",
                "label": None, "review_status": None,
                "acquisition_status": (entry.get("data_acquisition") or {}).get("status"),
                "error": entry.get("error"),
            }
        return index

    return {}


def _failure_reasons(proposal_path) -> list:
    """Read the concrete failure/verification reasons from a saved `*-failed.json` proposal, so the
    second pass can tell the agent WHY the first attempt failed instead of retrying blind. Returns a
    de-duplicated list of short reason strings; empty when the file is missing or unreadable."""
    if not proposal_path:
        return []
    p = Path(proposal_path)
    if not p.is_absolute():
        p = (ACTION_DIR / proposal_path)
    if not p.exists():
        # Proposals are written relative to the action agent's cwd (agents/action).
        alt = ACTION_DIR / Path(proposal_path).name
        p = alt if alt.exists() else p
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    reasons, seen = [], set()
    # The blocking failures first, then the verifier's specific errors; skip the generic give-up line.
    candidates = list(data.get("failure") or [])
    verification = data.get("verification") or {}
    candidates += list(verification.get("errors") or [])
    for text in candidates:
        text = " ".join(str(text).split())
        if not text or "Repeated identical invalid proposal" in text:
            continue
        key = text[:200].casefold()
        if key not in seen:
            seen.add(key)
            reasons.append(text if len(text) <= 600 else text[:597] + "...")
    return reasons[:8]


def reset_statuses(index_path: Path, statuses=None) -> int:
    """Clear previous action outcomes from the action overlay so readiness re-derives from the
    screener's records. A missing overlay is fine: the action agent then starts purely from the
    screener output (load_index reads the per-paper screening records and treats the absent overlay
    as all-screened).

    `statuses` limits which prior outcomes are reset to `screened`; it defaults to every resettable
    action outcome (a full fresh run). Pass a narrower set -- e.g. just {"kb_agent_failed"} -- to
    re-queue ONLY those papers while leaving successful outcomes in place, so a later `--all`
    picks up only the papers that failed.

    When a `kb_agent_failed` entry is reset, its concrete failure reasons are preserved on the entry
    as `prior_failure` (read from its saved proposal) BEFORE the proposal path is dropped, so the
    next pass can feed them into the agent's prompt as informed retry guidance."""

    resettable = RESETTABLE if statuses is None else (set(statuses) & RESETTABLE)

    if not index_path.exists():
        return 0

    index = json.loads(
        index_path.read_text(encoding="utf-8")
    )

    reset = 0

    for entry in index.values():

        if entry.get("processing_status") in resettable:

            # Carry the pass-1 failure reasons forward (read from the proposal before its path is
            # dropped), so an informed retry can address them. Only for genuinely failed papers.
            if entry.get("processing_status") == "kb_agent_failed":
                reasons = _failure_reasons(entry.get("kb_proposal_path"))
                if reasons:
                    entry["prior_failure"] = reasons

            entry["processing_status"] = "screened"

            for key in (
                "kb_thread_id",
                "kb_proposal_path",
                "kb_application_id",
                "kb_receipt_path",
                "streams",
            ):
                entry.pop(key, None)

            reset += 1

    index_path.write_text(
        json.dumps(index, indent=2) + "\n",
        encoding="utf-8",
    )

    return reset


def _count(statuses: dict) -> dict:
    """Count papers per status value from {key: status_string}."""
    counts = {}
    for status in statuses.values():
        counts[status] = counts.get(status, 0) + 1
    return counts


def screening_statuses(run_dir: Path):
    """(total, {screening_status: count}) straight from the screener's index.csv/summary.json.

    Independent of any action run: this is the screener's own output."""
    index = load_screening_index(run_dir)
    return len(index), _count({k: v["screening_status"] for k, v in index.items()})


# Action outcomes ranked best -> worst. When a paper is run in more than one pass (a second pass
# re-runs applied papers to reach their extra streams, and an already-applied paper can wrongly flip
# to kb_agent_failed on the re-run even though its pass-1 rows are safely in the KB), the FINAL
# summary reports the BEST outcome the paper ever reached. A higher rank wins.
_ACTION_STATUS_RANK = {
    "kb_updated": 5,          # rows written to the KB
    "kb_proposal_approved": 4,
    "kb_review_pending": 3,   # a usable proposal awaiting a human
    "kb_no_change": 2,        # a clean no-op (already represented / nothing to insert)
    "kb_no_action": 2,
    "kb_proposal_rejected": 1,
    "kb_agent_failed": 0,     # worst action outcome
}


def _action_rank(status) -> int:
    """Ordering key for choosing the better of two statuses. Action outcomes rank above any
    screening status (which is the baseline when the agent never produced an action outcome)."""
    if status in _ACTION_STATUS_RANK:
        return _ACTION_STATUS_RANK[status]
    return -1   # a screening status (screened / pending_* / invalid) sits below every action outcome


def _overlay_action_map(overlay: dict) -> dict:
    """{'doi:<doi>'|'pid:<paper_id>': processing_status} for ACTION-RUN outcomes only (kb_*).

    A leftover screening status in the overlay is ignored so it cannot override the screener's own
    index.csv status for a paper the action agent did not touch."""
    out = {}
    for entry in overlay.values():
        status = entry.get("processing_status")
        if not status or not status.startswith("kb_"):
            continue
        if entry.get("doi"):
            out[f"doi:{str(entry['doi']).strip().lower()}"] = status
        if entry.get("paper_id"):
            out[f"pid:{str(entry['paper_id']).strip()}"] = status
    return out


def _read_overlay(overlay_path: Path) -> dict:
    if overlay_path and overlay_path.exists():
        try:
            return json.loads(overlay_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def action_statuses(run_dir: Path, prior_overlays=()):
    """(total, {processing_status: count}) after an action run.

    The inventory comes from the screener's index.csv; each paper's status is the BEST action
    outcome it reached across the current overlay and any `prior_overlays` snapshots (pass-1 vs
    pass-2), falling back to the screener's own status when the agent never actioned it. This keeps
    the paper set screener-defined and never reports a paper worse than a pass it already passed."""
    screening = load_screening_index(run_dir)
    maps = [_overlay_action_map(o) for o in (*prior_overlays, _read_overlay(reports_index(run_dir)))]

    statuses = {}
    for key, meta in screening.items():
        doi = (meta.get("doi") or "").strip().lower()
        pid = str(meta.get("paper_id")).strip()
        candidates = [m[k] for m in maps for k in (f"doi:{doi}", f"pid:{pid}") if k in m]
        statuses[key] = max(candidates, key=_action_rank) if candidates else meta["screening_status"]
    return len(screening), statuses


def _merge_streams(a, b):
    """Union of two per-stream status dicts, keeping the better-ranked status for each stream id, so
    a stream applied in either pass is recorded as done. Returns {} when neither has streams."""
    a, b = a or {}, b or {}
    out = dict(a)
    for sid, meta in b.items():
        kept = out.get(sid)
        if kept is None or _action_rank((meta or {}).get("processing_status")) > _action_rank((kept or {}).get("processing_status")):
            out[sid] = meta
    return out


def _entry_keys(entry: dict):
    """Lookup keys for matching an overlay entry across passes: DOI first, then paper_id."""
    keys = []
    if entry.get("doi"):
        keys.append(f"doi:{str(entry['doi']).strip().lower()}")
    if entry.get("paper_id"):
        keys.append(f"pid:{str(entry['paper_id']).strip()}")
    return keys


def merge_best_outcomes(run_dir: Path, prior_overlays=()) -> int:
    """Persist the BEST action outcome per paper back into the on-disk status index.

    After a second pass, the overlay holds pass-2's last write, which can be WORSE than pass 1 (a
    re-run of an already-applied paper can flip to kb_agent_failed even though its rows are in the
    KB). For any paper whose pass-1 snapshot holds a strictly higher-ranked action outcome, this
    restores that snapshot's WHOLE entry -- including its kb_thread_id / kb_proposal_path /
    kb_application_id / streams -- so a later `run_maintenance approve` or re-run sees the applied
    result and its artifacts, not the inferior re-run. Returns the number of entries restored.

    Never downgrades: a current entry is replaced only by a strictly better prior one. Writes
    atomically and leaves the index untouched when nothing improves."""
    overlay_path = reports_index(run_dir)
    current = _read_overlay(overlay_path)
    if not current or not prior_overlays:
        return 0

    # Index every prior-snapshot entry by its lookup keys, keeping the best-ranked per key.
    best_prior = {}
    for snapshot in prior_overlays:
        for entry in snapshot.values():
            status = entry.get("processing_status")
            if not status or not status.startswith("kb_"):
                continue
            for key in _entry_keys(entry):
                kept = best_prior.get(key)
                if kept is None or _action_rank(status) > _action_rank(kept.get("processing_status")):
                    best_prior[key] = entry

    restored = 0
    for overlay_key, entry in list(current.items()):
        candidate = next((best_prior[k] for k in _entry_keys(entry) if k in best_prior), None)
        if candidate is None:
            continue
        if _action_rank(candidate.get("processing_status")) > _action_rank(entry.get("processing_status")):
            # Restore the better pass-1 entry, but keep the current entry's screener-owned identity
            # fields (record_id / record_path / file_path / entry_id) so intake still resolves it,
            # and merge the per-stream progress best-per-stream so an extra stream a later pass
            # applied is not dropped from the index.
            preserved = {k: entry[k] for k in
                         ("record_id", "record_path", "file_path", "entry_id",
                          "screening_label", "review_status") if k in entry}
            merged = {**candidate, **preserved}
            merged_streams = _merge_streams(candidate.get("streams"), entry.get("streams"))
            if merged_streams:
                merged["streams"] = merged_streams
            current[overlay_key] = merged
            restored += 1

    if restored:
        tmp = overlay_path.with_suffix(overlay_path.suffix + ".tmp")
        tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
        tmp.replace(overlay_path)
    return restored


def load_token_usage(token_log: Path):
    """Read the action agent's per-run token log into (per_paper, totals).

    per_paper maps the paper key (DOI, else screening_key, else thread_id) to summed
    {input_tokens, output_tokens, total_tokens, model_calls, runs}; a paper run as several streams
    is summed. totals holds the run-wide sums. Missing/partial lines are skipped so a crash mid-run
    still reports what was recorded."""
    per_paper, totals = {}, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                             "model_calls": 0, "runs": 0}
    if not token_log or not token_log.exists():
        return per_paper, totals
    for line in token_log.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = entry.get("doi") or entry.get("screening_key") or entry.get("thread_id") or "unknown"
        bucket = per_paper.setdefault(key, {"input_tokens": 0, "output_tokens": 0,
                                            "total_tokens": 0, "model_calls": 0, "runs": 0})
        for field in ("input_tokens", "output_tokens", "total_tokens", "model_calls"):
            value = int(entry.get(field) or 0)
            bucket[field] += value
            totals[field] += value
        bucket["runs"] += 1
        totals["runs"] += 1
    return per_paper, totals


def print_token_summary(token_log: Path):
    """Print tokens spent per paper and the run total, from the action agent's token log."""
    per_paper, totals = load_token_usage(token_log)
    print("\n" + "=" * 65)
    print("TOKEN USAGE")
    print("=" * 65)
    if not per_paper:
        print("No token usage recorded (the model may not report token counts, "
              "or no paper was actioned).")
        print("=" * 65)
        return totals
    print(f"{'paper':45}  {'in':>10}  {'out':>10}  {'total':>11}")
    print("-" * 65)
    for key in sorted(per_paper, key=lambda k: per_paper[k]["total_tokens"], reverse=True):
        row = per_paper[key]
        label = key if len(key) <= 45 else "…" + key[-44:]
        print(f"{label:45}  {row['input_tokens']:>10}  {row['output_tokens']:>10}  "
              f"{row['total_tokens']:>11}")
    print("-" * 65)
    print(f"{'TOTAL (' + str(len(per_paper)) + ' papers, ' + str(totals['runs']) + ' runs)':45}  "
          f"{totals['input_tokens']:>10}  {totals['output_tokens']:>10}  {totals['total_tokens']:>11}")
    print(f"Model calls: {totals['model_calls']}")
    if totals["runs"]:
        print(f"Average per paper: {totals['total_tokens'] // max(1, len(per_paper)):,} tokens")
    print("=" * 65)
    return totals


def print_status_summary(total, statuses, heading="PAPER STATUS SUMMARY"):
    """Print total papers and their status breakdown (statuses is {status: count})."""
    print("\n" + "=" * 65)
    print(heading)
    print("=" * 65)
    print(f"Total papers: {total}")
    for status, count in sorted(statuses.items()):
        percentage = count / total * 100 if total else 0
        print(f"  {status}: {count} ({percentage:.1f}%)")
    print("=" * 65)
    return total


def empty_kb(kb_path: Path) -> Path:
    """Back up the working KB and replace it with a header-only CSV."""

    stamp = dt.datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    backup = kb_path.with_name(
        f"{kb_path.stem}.backup_{stamp}{kb_path.suffix}"
    )

    if kb_path.exists():
        # Back up whatever is there, but NEVER reuse its header: a prior interrupted run can leave
        # the working KB empty or with a wrong/partial header, which would then be copied forward
        # and break every per-paper duplicate/column check (KeyError 'DOI'). The authoritative
        # header is always the baseline/schema CSV.
        shutil.copy2(kb_path, backup)

    with OG_CSV.open(
        newline="",
        encoding="utf-8",
    ) as fh:
        header = next(csv.reader(fh))

    kb_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with kb_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as fh:

        csv.writer(fh).writerow(header)

    return backup



def run_action(
    run_dir: Path,
    auto_recruit: bool,
    interactive: bool,
    auto_approve: bool,
    all_streams: bool = False,
):
    args = [
        python_exe(),
        "run_maintenance.py",
        "--screening-dir",
        str(run_dir),
        "run-screened",
        "--all",
        "--retry-failed",
    ]

    if all_streams:
        args.append("--all-streams")

    args.append(
        "--interactive"
        if interactive
        else "--no-interactive"
    )

    args.append(
        "--auto-recruit"
        if auto_recruit
        else "--no-auto-recruit"
    )

    args.append(
        "--auto-approve"
        if auto_approve
        else "--no-auto-approve"
    )

    log("Action: " + " ".join(args[1:]))

    # Preserve the original action-agent output while saving a copy.
    log_path = run_dir / "workflow.log"

    with log_path.open(
        "w",
        encoding="utf-8",
    ) as logfile:

        process = subprocess.Popen(
            args,
            cwd=ACTION_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        try:
            for line in process.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                logfile.write(line)
                logfile.flush()

        except KeyboardInterrupt:
            process.terminate()
            raise

        finally:
            if process.stdout:
                process.stdout.close()

        returncode = process.wait()

        if returncode != 0:
            raise subprocess.CalledProcessError(
                returncode,
                args,
            )

    log(f"Workflow output saved to: {log_path}")



def run_diff(
    run_name: str,
    new_kb: Path,
    old_kb: Path,
    output: Path,
    write_json: bool,
):
    """Generate the KB diff."""

    args = [
        python_exe(),
        str(REPO / "scripts" / "kb_diff.py"),
        "--new",
        str(new_kb),
        "--old",
        str(old_kb),
        "--output",
        str(output),
        "--run-name",
        run_name,
    ]

    if write_json:
        args.append("--json")

    subprocess.run(
        args,
        cwd=REPO,
        check=True,
    )


def main():

    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    ap.add_argument(
        "--source",
        type=Path,
        default=REPO / "desk/runs/11-28/opkc_digested",
        help="folder of completed screening records",
    )

    ap.add_argument(
        "--run-name",
        default=None,
        help="name for copied run and diff file",
    )

    ap.add_argument(
        "--in-place",
        action="store_true",
        help="act on source directly instead of copying",
    )

    ap.add_argument(
        "--no-reset",
        action="store_true",
        help="DEPRECATED/ignored: action-run statuses are always reset to `screened` "
             "so readiness is re-derived from the screener output every run",
    )

    ap.add_argument(
        "--keep-kb",
        action="store_true",
        help="do not empty the working KB first",
    )

    ap.add_argument(
        "--auto-recruit",
        action="store_true",
        help="automatically recruit verified papers not already represented",
    )

    ap.add_argument(
        "--auto-approve",
        action="store_true",
        help="automatically approve pending action proposals",
    )

    ap.add_argument(
        "--thorough",
        dest="thorough",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="comb each paper more thoroughly and approve every eligible paper: enables the action "
             "agent's lenient extraction, un-actionable acceptance and auto-recruit for this run "
             "(on by default; use --no-thorough to keep the shipped action defaults)",
    )

    ap.add_argument(
        "--interactive",
        action="store_true",
        help="prompt for approve/reject in this terminal",
    )

    ap.add_argument(
        "--baseline",
        type=Path,
        default=OG_CSV,
        help=f"baseline KB CSV (default: {OG_CSV})",
    )

    ap.add_argument(
        "--json",
        action="store_true",
        help="also write full row lists as <diff>.json",
    )

    ap.add_argument(
        "--skip-action",
        action="store_true",
        help="only recompute the diff; do not run action",
    )

    ap.add_argument(
        "--second-pass",
        action="store_true",
        help="after the first action pass, run a second pass that retries ONLY the papers that "
             "failed in pass 1, processing each paper once (--retry-failed, no --all-streams); "
             "successful pass-1 outcomes are kept and not re-run",
    )

    ap.add_argument(
        "--python",
        default=None,
        help="interpreter for action/diff subprocesses",
    )

    args = ap.parse_args()

    # -------------------------------------------------
    # START TIME
    # -------------------------------------------------

    start_time = time.time()

    global _PYTHON

    if args.python:
        _PYTHON = args.python

    # -------------------------------------------------
    # THOROUGH / APPROVE-EVERY-ELIGIBLE-PAPER MODE
    # -------------------------------------------------
    # The action agent reads these as environment overrides (agent/settings.py), so they apply to
    # the action subprocess without changing the shipped config.json defaults. Together they make a
    # scientifically sound extraction reach approval instead of failing on a policy-level block:
    #   - lenient extraction demotes unit-representation / cohort-lineage / specimen-species
    #     interpretation blocks to reviewer warnings;
    #   - un-actionable acceptance turns a figure-only or all-indeterminate source into a no-op
    #     no_action the human can accept, rather than a failure;
    #   - auto-recruit applies a verified NEW paper without a manual pause.
    # Only set when not already provided in the environment, so an explicit export still wins.
    if args.thorough:
        for name in ("KB_LENIENT_EXTRACTION", "KB_ACCEPT_UNACTIONABLE", "KB_AUTO_RECRUIT"):
            os.environ.setdefault(name, "1")
        log(
            "Thorough mode: lenient extraction, un-actionable acceptance and auto-recruit are "
            "enabled for the action agent (use --no-thorough to disable)."
        )

    # Feedback memory: force it ON for the digested run (unless already set in the environment), so
    # each auto-approved proposal records an approve decision in desk/memory.json, standing in for
    # the human. Keyed by DOI, so a later run of the same paper surfaces that decision to the agent.
    # This does not depend on config.json's memory.enabled flag. Only meaningful with --auto-approve
    # (a decision must actually be made to be remembered); set KB_MEMORY=0 to disable.
    os.environ.setdefault("KB_MEMORY", "1")
    if os.environ.get("KB_MEMORY", "1").strip().lower() not in ("0", "off", "false", "no"):
        log(
            "Feedback memory is ON (KB_MEMORY): auto-approved decisions are recorded to "
            "desk/memory.json and recalled on a later run of the same paper."
        )

    # Pass-1 outcome snapshot for the FINAL "best of both passes" summary; filled in only when a
    # second pass runs (before its reset overwrites the overlay). Empty otherwise.
    pass1_overlay = {}

    # -------------------------------------------------
    # VALIDATE SOURCE
    # -------------------------------------------------

    source = args.source.resolve()

    if not source.is_dir():
        ap.error(f"not a directory: {source}")

    if not (screening_index_path(source).exists() or screening_summary_path(source).exists()):
        ap.error(
            f"no screening index.csv or summary.json under {source}/reports; "
            "is this a completed screening run folder?"
        )

    source_name = (
        source.name
        if source.name != "."
        else source.parent.name
    )

    run_name = (
        args.run_name
        or (
            f"{source_name}_"
            f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d_%H-%M-%S}UTC"
        )
    )

    # -------------------------------------------------
    # CREATE OR REUSE RUN DIRECTORY
    # -------------------------------------------------

    if args.in_place:

        run_dir = source

        log(f"Acting in place on {run_dir}")

    else:

        run_dir = (
            REPO
            / "desk"
            / "runs"
            / run_name
        ).resolve()

        if run_dir.exists():
            ap.error(
                f"run dir already exists: {run_dir} "
                "(choose another --run-name)"
            )

        log(
            f"Copying {source} -> {run_dir}"
        )

        shutil.copytree(
            source,
            run_dir,
        )

    index_path = reports_index(run_dir)

    # -------------------------------------------------
    # TOKEN LOG
    # -------------------------------------------------
    # The action agent appends one JSON line per source run to this file (agent/usage.py reads
    # KB_TOKEN_LOG). We aggregate it per paper and overall in the final summary. Start fresh so a
    # re-run of the same run_dir reports only this execution's tokens.
    token_log = (_reports_dir(run_dir) / "action_token_usage.jsonl").resolve()
    token_log.parent.mkdir(parents=True, exist_ok=True)
    token_log.unlink(missing_ok=True)
    os.environ["KB_TOKEN_LOG"] = str(token_log)

    # -------------------------------------------------
    # RESET PAPER STATUSES
    # -------------------------------------------------
    # Readiness is always re-derived from the SCREENER's output: every action-run outcome
    # (kb_updated, kb_agent_failed, kb_review_pending, ...) is reset to `screened` on every run, so
    # a re-run never depends on a previous action run. Screening statuses (invalid,
    # pending_recovery, pending_review) are left untouched because the screener did not produce a
    # usable `screened` record for them. The historical --no-reset flag is accepted but ignored.

    if args.no_reset:
        log(
            "--no-reset is ignored: action readiness is always re-derived from the "
            "screener output, so prior action statuses are reset every run."
        )

    n = reset_statuses(index_path)

    if index_path.exists():
        log(
            f"Cleared {n} prior action outcome(s) so readiness re-derives from the screener "
            f"({index_path.relative_to(REPO)})"
        )
    else:
        log(
            "No action overlay present; readiness comes purely from the screener output "
            "(index.csv / per-paper records)."
        )

    # -------------------------------------------------
    # INITIAL STATUS SUMMARY (from the screener's index.csv/summary.json)
    # -------------------------------------------------

    initial_total, initial_statuses = screening_statuses(run_dir)
    print_status_summary(
        initial_total,
        initial_statuses,
        "INITIAL PAPER STATUS SUMMARY (screening output)",
    )
    total_papers = initial_total

    log(
        f"Starting action pipeline for {total_papers} papers"
    )

    # -------------------------------------------------
    # RUN ACTION AGENT
    # -------------------------------------------------

    if not args.skip_action:

        if not args.keep_kb:

            backup = empty_kb(WORKING_KB)

            log(
                f"Emptied working KB "
                f"{WORKING_KB.relative_to(REPO)} "
                f"(backup: {backup.name})"
            )

        log("Starting action agent (pass 1)")

        run_action(
            run_dir,
            args.auto_recruit,
            args.interactive,
            args.auto_approve,
        )

        log("Action agent finished (pass 1)")

        if args.second_pass:
            # Second pass: retry ONLY the papers that failed in pass 1, running each paper ONCE.
            #
            # Pass 1 wrote its outcomes to the action overlay (resolved by reports_index to the SAME
            # nested reports/ path the action agent writes). We reset ONLY the `kb_agent_failed`
            # entries back to `screened`; every successful pass-1 outcome (kb_updated, kb_no_change,
            # kb_review_pending, ...) is left in place so `--all` does NOT re-queue it. With the
            # failed papers the only ones marked `screened`, pass 2 processes exactly those, once
            # each -- no `--all-streams` fan-out across every verified table of a single paper. The
            # working KB is kept, so pass 2 adds to what pass 1 wrote.
            #
            # Snapshot pass 1's outcomes BEFORE the reset, so the FINAL summary reports the better of
            # each paper's pass-1 / pass-2 result (a retried paper that still fails keeps its pass-1
            # status; a paper that succeeds in pass 2 is upgraded).
            pass1_overlay = _read_overlay(index_path)
            cleared = reset_statuses(index_path, statuses={"kb_agent_failed"})
            if cleared:
                log(
                    f"Pass 2: reset {cleared} failed pass-1 paper(s) to `screened`; successful "
                    f"outcomes are kept so only the failed papers are retried (KB kept)."
                )
            else:
                log(
                    "Pass 2: no failed pass-1 papers to retry "
                    f"(looked in {index_path.relative_to(REPO)}); nothing to re-queue."
                )
            log("Starting action agent (pass 2: retry failed papers, once each)")
            run_action(
                run_dir,
                args.auto_recruit,
                args.interactive,
                args.auto_approve,
                all_streams=False,
            )
            log("Action agent finished (pass 2)")

            # Persist the best-of-both-passes outcome back into the status index. Pass 2 now only
            # re-runs the failed papers, so successful pass-1 entries are never overwritten and this
            # is normally a no-op; it stays as a safety net that never downgrades a paper to an
            # inferior re-run outcome.
            restored = merge_best_outcomes(run_dir, prior_overlays=[pass1_overlay])
            if restored:
                log(
                    f"Restored {restored} paper(s) to their better pass-1 outcome in the status "
                    f"index ({index_path.relative_to(REPO)})."
                )

    else:

        log(
            "--skip-action: computing the diff "
            "over the current KB only"
        )

    # -------------------------------------------------
    # GENERATE KB DIFF
    # -------------------------------------------------

    output = (
        args.baseline.parent
        / f"{run_name}.diff"
    ).resolve()

    log(
        f"Diffing "
        f"{WORKING_KB.relative_to(REPO)} "
        f"against {args.baseline.name}"
    )

    run_diff(
        run_name,
        WORKING_KB,
        args.baseline.resolve(),
        output,
        args.json,
    )

    log(f"Done. Diff: {output}")

    # -------------------------------------------------
    # FINAL STATUS SUMMARY
    # -------------------------------------------------

    elapsed = time.time() - start_time

    # Report the BEST outcome each paper reached across passes: the pass-1 snapshot (taken before the
    # pass-2 reset) plus the final overlay. With no second pass the snapshot is empty and this is just
    # the single overlay.
    final_total, final_status_map = action_statuses(
        run_dir, prior_overlays=[pass1_overlay] if pass1_overlay else [])
    final_statuses = _count(final_status_map)

    print("\n" + "=" * 65)
    print("FINAL RUN SUMMARY")
    print("=" * 65)

    print(
        f"Total papers in run: {final_total}"
    )

    print("\nFinal paper statuses:")

    for status, count in sorted(final_statuses.items()):

        percentage = (
            count / final_total * 100
            if final_total else 0
        )

        print(
            f"  {status}: {count} "
            f"({percentage:.1f}%)"
        )

    print(
        f"\nTotal runtime: {elapsed / 60:.1f} minutes"
    )

    print(
        f"Diff output: {output}"
    )

    print("=" * 65)

    # Tokens spent per paper and overall (from the action agent's token log).
    print_token_summary(token_log)
    log(f"Per-run token log: {token_log}")

    print("=" * 65)
    print("RUN COMPLETED SUCCESSFULLY")
    print("=" * 65)


if __name__ == "__main__":
    main()
