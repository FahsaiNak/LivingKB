
#!/usr/bin/env python3
"""Run the action agent over a folder of ALREADY-DIGESTED papers,
then diff the resulting knowledge base against the authoritative baseline CSV.

Steps:
  1. Copy the source digested folder into a fresh run directory
     under desk/runs/<run-name> (skip with --in-place).
  2. Reset previous action-run statuses to `screened` so readiness is always re-derived
     from the screener output (this now happens every run; --no-reset is accepted but ignored).
  3. Back up and empty the working KB
     (skip with --keep-kb).
  4. Run run_maintenance.py run-screened --all --retry-failed.
  5. Diff the resulting KB against the baseline.

Progress monitoring:
  - Initial total paper count and status breakdown.
  - Live action-agent paper progress.
  - Final status breakdown.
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
    """Find the action status index."""

    nested = (
        run_dir
        / "reports"
        / "paper_status_index.json"
    )

    if nested.exists():
        return nested

    return run_dir / "paper_status_index.json"


def reset_statuses(index_path: Path) -> int:
    """Reset previous action outcomes to screened."""

    index = json.loads(
        index_path.read_text(encoding="utf-8")
    )

    reset = 0

    for entry in index.values():

        if entry.get("processing_status") in RESETTABLE:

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


def summarize_papers(index_path: Path):
    """Count papers by processing status."""

    index = json.loads(
        index_path.read_text(encoding="utf-8")
    )

    statuses = {}

    for entry in index.values():

        status = entry.get(
            "processing_status",
            "unknown",
        )

        statuses[status] = (
            statuses.get(status, 0) + 1
        )

    return len(index), statuses


def print_paper_summary(
    index_path: Path,
    heading="PAPER STATUS SUMMARY",
):
    """Print total papers and their processing-status breakdown."""

    total, statuses = summarize_papers(index_path)

    print("\n" + "=" * 65)
    print(heading)
    print("=" * 65)

    print(f"Total papers: {total}")

    for status, count in sorted(statuses.items()):

        percentage = (
            count / total * 100
            if total else 0
        )

        print(
            f"  {status}: {count} "
            f"({percentage:.1f}%)"
        )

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
    # VALIDATE SOURCE
    # -------------------------------------------------

    source = args.source.resolve()

    if not source.is_dir():
        ap.error(f"not a directory: {source}")

    if not reports_index(source).exists():
        ap.error(
            f"no paper_status_index.json under {source}; "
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

    log(
        f"Reset {n} paper(s) from a previous action run back to `screened` "
        f"({index_path.relative_to(REPO)})"
    )

    # -------------------------------------------------
    # INITIAL STATUS SUMMARY
    # -------------------------------------------------

    total_papers = print_paper_summary(
        index_path,
        "INITIAL PAPER STATUS SUMMARY",
    )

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

        log("Starting action agent")

        run_action(
            run_dir,
            args.auto_recruit,
            args.interactive,
            args.auto_approve,
        )

        log("Action agent finished")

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

    final_total, final_statuses = summarize_papers(
        index_path
    )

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
    print("RUN COMPLETED SUCCESSFULLY")
    print("=" * 65)


if __name__ == "__main__":
    main()
