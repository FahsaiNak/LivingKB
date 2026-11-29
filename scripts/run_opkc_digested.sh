#!/bin/bash
# Run the ACTION stage over a whole folder of already-digested (screened) papers, then diff
# the resulting KB against the authoritative baseline CSV.
#
# This is the folder-level counterpart to scripts/run_opkc_paper.sh (which runs retrieval +
# screening + action on ONE paper). Here retrieval and screening are already done: the input is
# a subfolder of completed screening records, e.g. desk/runs/11-28/opkc_digested.
#
# All the real work is in scripts/run_opkc_digested.py; this wrapper just forwards to it with the
# repo's venv python, matching the run_opkc_paper.sh convention.
#
# This wrapper is for a LOGIN NODE or a local machine. For a Slurm batch job use
# scripts/hpc/run_opkc_digested.sbatch instead: under `sbatch` the submitted script is copied to a
# spool directory (e.g. /var/spool/slurmd), so it cannot locate the repo venv from its own path
# (that is exactly the "no Python at /var/spool/slurmd/.venv" error).
#
# Usage (from anywhere):
#   scripts/run_opkc_digested.sh                                   # defaults: 11-28/opkc_digested
#   scripts/run_opkc_digested.sh --source desk/runs/<run>/opkc_digested --run-name my_rerun --auto-recruit
#   scripts/run_opkc_digested.sh --in-place --keep-kb --no-reset   # act on the source as-is
#   REPO=/path/to/LivingKB scripts/run_opkc_digested.sh ...        # if auto-detection fails
#
# The diff is written to KB/opkc-og/<run-name>.diff. See the Python script's --help for options.

set -euo pipefail

# Prefer an explicit REPO; otherwise the script's own directory; otherwise the current directory.
if [[ -z "${REPO:-}" ]]; then
    REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." 2>/dev/null && pwd)" || REPO=""
fi
[[ -f "$REPO/scripts/run_opkc_digested.py" ]] || REPO="$(pwd)"
if [[ ! -f "$REPO/scripts/run_opkc_digested.py" ]]; then
    echo "ERROR: could not locate the LivingKB repo (set REPO=/path/to/LivingKB)." >&2
    echo "       For a Slurm job run: sbatch scripts/hpc/run_opkc_digested.sbatch" >&2
    exit 1
fi

PY="${PY:-$REPO/.venv/bin/python}"
[[ -x "$PY" ]] || PY="$REPO/.venv/Scripts/python.exe"
[[ -x "$PY" ]] || { echo "ERROR: no Python at $REPO/.venv (set PY=/path/to/python)" >&2; exit 1; }

exec "$PY" "$REPO/scripts/run_opkc_digested.py" --python "$PY" "$@"
