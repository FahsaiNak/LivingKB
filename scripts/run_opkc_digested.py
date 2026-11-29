#!/usr/bin/env python3
"""Run the action agent over a whole folder of ALREADY-DIGESTED (screened) papers, then
diff the resulting knowledge base against the authoritative baseline CSV.

Unlike scripts/run_opkc_paper.sh (retrieval -> screening -> action on ONE paper), this starts
from a subfolder of completed screening records (e.g. desk/runs/<date>/opkc_digested) and only
runs the ACTION stage, over every paper that is ready.

Steps:
  1. copy the source digested folder into a fresh run dir under desk/runs/<run-name>, so the
     original snapshot is never mutated (skip with --in-place);
  2. reset each paper's action processing_status back to `screened` so the whole set is
     re-processed from a clean slate (skip with --no-reset);
  3. back up and empty the working KB (KB/opkc/opkc.csv) to a header-only file, so the diff
     reflects exactly what this run produced (skip with --keep-kb);
  4. run `run_maintenance.py run-screened --all --retry-failed [--auto-recruit]` on the copy;
  5. diff the resulting KB against the baseline and write KB/opkc-og/<run-name>.diff.

Each digested paper that is not already represented is recruited into the KB; one already
represented (duplicate data or a DAI label) stays no_action (see agents/action).

Usage (from the repo root; use the repo's venv python):
  .venv/Scripts/python.exe scripts/run_opkc_digested.py \
      --source desk/runs/11-28/opkc_digested --run-name opkc_digested_rerun --auto-recruit

  .venv/Scripts/python.exe scripts/run_opkc_digested.py \
      --source desk/runs/11-28/opkc_digested --in-place --keep-kb --no-reset
"""
import argparse
import csv
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

OG_CSV = REPO / "KB" / "opkc-og" / "combined_cleaned_data_published.csv"
WORKING_KB = REPO / "KB" / "opkc" / "opkc.csv"
ACTION_DIR = REPO / "agents" / "action"

# Action statuses left over from a previous action run; resetting them to `screened` lets the
# whole set re-run. `screened` and `kb_agent_failed` are already actionable and left alone.
RESETTABLE = {"kb_review_pending", "kb_updated", "kb_no_change", "kb_proposal_approved",
              "kb_proposal_rejected", "kb_agent_failed"}


def log(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# The interpreter used for the action/diff subprocesses. Overridable with --python so a batch
# job (sbatch) can pass the exact venv python it already resolved, instead of this script having
# to guess it from a path relative to the repo (which fails when sbatch copies the script to a
# spool directory). Set in main() before any subprocess runs.
_PYTHON = None


def python_exe():
    if _PYTHON:
        return _PYTHON
    for candidate in (REPO / ".venv/bin/python", REPO / ".venv/Scripts/python.exe"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def reports_index(run_dir: Path) -> Path:
    """The action status index: <run>/reports/paper_status_index.json, or the flat fallback."""
    nested = run_dir / "reports" / "paper_status_index.json"
    if nested.exists():
        return nested
    return run_dir / "paper_status_index.json"


def reset_statuses(index_path: Path) -> int:
    """Flip every resettable action status back to `screened` so the paper re-runs, and drop the
    per-paper kb_* bookkeeping and stream statuses. Returns how many entries were reset."""
    index = json.loads(index_path.read_text())
    reset = 0
    for entry in index.values():
        if entry.get("processing_status") in RESETTABLE:
            entry["processing_status"] = "screened"
            for key in ("kb_thread_id", "kb_proposal_path", "kb_application_id",
                        "kb_receipt_path", "streams"):
                entry.pop(key, None)
            reset += 1
    index_path.write_text(json.dumps(index, indent=2) + "\n")
    return reset


def empty_kb(kb_path: Path) -> Path:
    """Back up the working KB and replace it with a header-only file. Returns the backup path."""
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = kb_path.with_name(f"{kb_path.stem}.backup_{stamp}{kb_path.suffix}")
    if kb_path.exists():
        shutil.copy2(kb_path, backup)
        with kb_path.open(newline="", encoding="utf-8") as fh:
            header = next(csv.reader(fh))
    else:
        # Fall back to the baseline's header so the empty KB has the right schema.
        with OG_CSV.open(newline="", encoding="utf-8") as fh:
            header = next(csv.reader(fh))
    kb_path.parent.mkdir(parents=True, exist_ok=True)
    with kb_path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow(header)
    return backup


def run_action(run_dir: Path, auto_recruit: bool, interactive: bool):
    args = [python_exe(), "run_maintenance.py", "--screening-dir", str(run_dir),
            "run-screened", "--all", "--retry-failed"]
    args.append("--interactive" if interactive else "--no-interactive")
    args.append("--auto-recruit" if auto_recruit else "--no-auto-recruit")
    log("Action: " + " ".join(args[1:]))
    subprocess.run(args, cwd=ACTION_DIR, check=True)


def run_diff(run_name: str, new_kb: Path, old_kb: Path, output: Path, write_json: bool):
    args = [python_exe(), str(REPO / "scripts" / "kb_diff.py"),
            "--new", str(new_kb), "--old", str(old_kb),
            "--output", str(output), "--run-name", run_name]
    if write_json:
        args.append("--json")
    subprocess.run(args, cwd=REPO, check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=REPO / "desk/runs/11-28/opkc_digested",
                    help="folder of completed screening records (default: desk/runs/11-28/opkc_digested)")
    ap.add_argument("--run-name", default=None,
                    help="name for the copied run and the diff file (default: <source-name>_<UTC timestamp>)")
    ap.add_argument("--in-place", action="store_true",
                    help="act on --source directly instead of copying it to a fresh run dir")
    ap.add_argument("--no-reset", action="store_true",
                    help="do not reset prior action statuses (only `screened`/failed papers run)")
    ap.add_argument("--keep-kb", action="store_true",
                    help="do not empty the working KB first (diff reflects the KB's full current contents)")
    ap.add_argument("--auto-recruit", action="store_true",
                    help="apply a verified recruit of a not-yet-represented paper without the human pause")
    ap.add_argument("--interactive", action="store_true",
                    help="prompt for approve/reject in this terminal (default: non-interactive)")
    ap.add_argument("--baseline", type=Path, default=OG_CSV, help=f"baseline KB CSV (default: {OG_CSV})")
    ap.add_argument("--json", action="store_true", help="also write the full row lists as <diff>.json")
    ap.add_argument("--skip-action", action="store_true", help="only (re)compute the diff; do not run action")
    ap.add_argument("--python", default=None,
                    help="interpreter for the action/diff subprocesses (default: the repo venv). "
                         "A batch job should pass the exact venv python it resolved.")
    args = ap.parse_args()

    global _PYTHON
    if args.python:
        _PYTHON = args.python

    source = args.source.resolve()
    if not source.is_dir():
        ap.error(f"not a directory: {source}")
    if not reports_index(source).exists():
        ap.error(f"no paper_status_index.json under {source}; is this a completed screening run folder?")

    source_name = source.name if source.name != "." else source.parent.name
    run_name = args.run_name or f"{source_name}_{dt.datetime.now(dt.timezone.utc):%Y-%m-%d_%H-%M-%S}UTC"

    if args.in_place:
        run_dir = source
        log(f"Acting in place on {run_dir}")
    else:
        run_dir = (REPO / "desk" / "runs" / run_name).resolve()
        if run_dir.exists():
            ap.error(f"run dir already exists: {run_dir} (choose another --run-name)")
        log(f"Copying {source} -> {run_dir}")
        shutil.copytree(source, run_dir)

    index_path = reports_index(run_dir)
    if not args.no_reset:
        n = reset_statuses(index_path)
        log(f"Reset {n} paper(s) to `screened` for a clean re-run ({index_path.relative_to(REPO)})")

    if not args.skip_action:
        if not args.keep_kb:
            backup = empty_kb(WORKING_KB)
            log(f"Emptied working KB {WORKING_KB.relative_to(REPO)} (backup: {backup.name})")
        run_action(run_dir, args.auto_recruit, args.interactive)
    else:
        log("--skip-action: computing the diff over the current KB only")

    output = (args.baseline.parent / f"{run_name}.diff").resolve()
    log(f"Diffing {WORKING_KB.relative_to(REPO)} against {args.baseline.name}")
    run_diff(run_name, WORKING_KB, args.baseline.resolve(), output, args.json)
    log(f"Done. Diff: {output}")


if __name__ == "__main__":
    main()
