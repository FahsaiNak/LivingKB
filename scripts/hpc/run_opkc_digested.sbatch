#!/bin/bash
# Run the ACTION stage over a whole folder of already-digested (screened) papers, then diff the
# resulting KB against the authoritative baseline CSV. Runs on one H200 MIG slice (3g.71gb) with a
# private Ollama server, the same setup as run_opkc_action.sbatch.
#
# This is the folder-level, batch counterpart to scripts/run_opkc_digested.py. The real work is in
# that Python script; this wrapper only provides the Slurm/Ollama environment the cluster needs
# (the plain scripts/run_opkc_digested.sh resolves its python from a path relative to itself, which
# fails under sbatch because Slurm copies the submitted script to a spool directory).
#
# Submit from anywhere:
#   sbatch scripts/hpc/run_opkc_digested.sbatch
#   SOURCE=desk/runs/11-28/opkc_digested RUN_NAME=opkc_digested_rerun sbatch scripts/hpc/run_opkc_digested.sbatch
# Submit with automatic approval:
#   AUTO_APPROVE=1 sbatch scripts/hpc/run_opkc_digested.sbatch
#
# Submit with automatic recruitment and approval:
#   AUTO_RECRUIT=1 AUTO_APPROVE=1 sbatch scripts/hpc/run_opkc_digested.sbatch
#
# Overrides (export before sbatch, or pass with --export=ALL,VAR=value):
#   SOURCE        folder of completed screening records   (default: desk/runs/11-28/opkc_digested)
#   RUN_NAME      name for the copied run and the diff file
#                                      (default: <source-name>_<UTC timestamp>)
#   AUTO_RECRUIT  1 = apply a verified recruit of a not-yet-represented paper without the human
#                 pause (a batch job cannot prompt, so an interactive recruit would only be saved
#                 as a pending proposal); 0 = leave recruits pending for later approval  (default: 1)
#   AUTO_APPROVE  1 = automatically approve proposals entering pending_approval
#                 using the action agent's approval workflow; 0 = leave them
#                 pending for human review (default: 1)
#   KEEP_KB       1 = do NOT empty the working KB first (diff reflects its full contents)  (default: 0)
#   IN_PLACE      1 = act on SOURCE directly instead of copying it to a fresh run dir     (default: 0)
#   SECOND_PASS   1 = after pass 1, run a second action pass that retries ONLY the papers that
#                 failed in pass 1, processing each paper once (--retry-failed, no --all-streams);
#                 successful pass-1 outcomes are kept and not re-run, adding to the same KB
#                 (default: 0)
#   LENIENT_EXTRACTION   1 = demote policy-level extraction blocks (output-unit representation,
#                 cross-publication cohort lineage, pooled-source readiness) to reviewer warnings so a
#                 sound extraction still reaches approval; 0 = strict  (default: 1)
#   ACCEPT_UNACTIONABLE  1 = accept a paper with no insertable observation (figure data needs
#                 digitization, or every source row is indeterminate) as a no-op no_action instead of
#                 failing it; 0 = fail it as before  (default: 1)
#   MEMORY        1 = force feedback memory ON so each auto-approved proposal records an approve
#                 decision (keyed by DOI in desk/memory.json) to recall on a later run of the same
#                 paper; 0 = off  (default: 1). MEMORY_PATH overrides the store location.
#   BASELINE      baseline KB CSV            (default: KB/opkc-og/combined_cleaned_data_published.csv)
#   EXTRA_ARGS    any additional flags passed through to run_opkc_digested.py (e.g. --json)
#
# Action readiness is ALWAYS re-derived from the screener output: every run resets prior action-run
# statuses (kb_updated, kb_agent_failed, kb_review_pending, ...) back to `screened`, so a re-run
# never inherits a previous action run's outcomes. There is no longer a NO_RESET knob.
#
# Models come from config.json (action.model / action.verifier_model). The diff is written to
# KB/opkc-og/<RUN_NAME>.diff. Recruits left pending can be approved later from a login node:
#   cd agents/action && ../../.venv/bin/python run_maintenance.py approve THREAD_ID
#
# RESUMING after walltime: re-submit with the SAME RUN_NAME plus
#   IN_PLACE=1 KEEP_KB=1
# so it continues on the already-copied run and keeps the KB rows already written. The statuses are
# still reset to the screener baseline each run, so previously completed papers run again (idempotent
# against the screener output). A fresh run (no IN_PLACE) copies SOURCE anew and empties the KB.

#SBATCH --job-name=opkc-digested
#SBATCH --partition=ah200
#SBATCH --qos=gpu-normal
#SBATCH --gres=gpu:h200_3g.71gb
#SBATCH --nodes=1
#SBATCH --ntasks=4
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=12:00:00
#SBATCH --output=/scratch/alpine/rala5772/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail

REPO=/scratch/alpine/rala5772/LivingKB
PY="$REPO/.venv/bin/python"
source "$REPO/scripts/workflow_defaults.sh"

SOURCE=${SOURCE:-desk/runs/12-01/opkc_digested}
RUN_NAME=${RUN_NAME:-}
AUTO_RECRUIT=${AUTO_RECRUIT:-1}
AUTO_APPROVE=${AUTO_APPROVE:-1}
KEEP_KB=${KEEP_KB:-0}
IN_PLACE=${IN_PLACE:-0}
SECOND_PASS=${SECOND_PASS:-1}
BASELINE=${BASELINE:-$REPO/KB/opkc-og/combined_cleaned_data_published.csv}
EXTRA_ARGS=${EXTRA_ARGS:-}

# Action readiness is always re-derived from the SCREENER output: prior action-run statuses are
# reset to `screened` on every run (run_opkc_digested.py no longer honours --no-reset), so a re-run
# never inherits a previous action run's outcomes. Leniency knobs below let a scientifically sound
# extraction reach approval; export =0 to restore the strict defaults.
LENIENT_EXTRACTION=${LENIENT_EXTRACTION:-1}
ACCEPT_UNACTIONABLE=${ACCEPT_UNACTIONABLE:-1}
export KB_LENIENT_EXTRACTION="$LENIENT_EXTRACTION"
export KB_ACCEPT_UNACTIONABLE="$ACCEPT_UNACTIONABLE"

# Feedback memory: force it ON for the digested run so each auto-approved proposal records an
# approve decision (keyed by DOI in desk/memory.json), standing in for the human. A later run of
# the same paper then surfaces that decision to the agent. Set MEMORY=0 to turn it off; set
# MEMORY_PATH to use a different store. Forced here so the digested workflow does not depend on
# config.json's memory.enabled flag.
MEMORY=${MEMORY:-1}
export KB_MEMORY="$MEMORY"
[[ -n "${MEMORY_PATH:-}" ]] && export KB_MEMORY_PATH="$MEMORY_PATH"

# Resolve SOURCE relative to the repo when it is not already absolute.
case "$SOURCE" in /*) ;; *) SOURCE="$REPO/$SOURCE" ;; esac
case "$BASELINE" in /*) ;; *) BASELINE="$REPO/$BASELINE" ;; esac
[[ -d "$SOURCE" ]] || { echo "SOURCE folder not found: $SOURCE" >&2; exit 1; }
[[ -f "$BASELINE" ]] || { echo "baseline CSV not found: $BASELINE" >&2; exit 1; }

echo "[$(date)] job $SLURM_JOB_ID on $(hostname); source=$SOURCE run_name=${RUN_NAME:-<auto>}"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# ---- Private Ollama server (same setup as run_opkc_action.sbatch) ----------------------
export OLLAMA_MODELS=/scratch/alpine/rala5772/my_ollama_models
set +u                                 # Lmod scripts reference unset variables
module purge
module load ollama
set -u
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_HOST=127.0.0.1:$((20000 + SLURM_JOB_ID % 20000))
mkdir -p "$OLLAMA_TMPDIR"
OLLAMA_LOG="$REPO/outputs/ollama-$SLURM_JOB_ID.log"

ollama serve >"$OLLAMA_LOG" 2>&1 &
OLLAMA_PID=$!
cleanup() { kill "$OLLAMA_PID" 2>/dev/null || true; }
trap cleanup EXIT

for _ in $(seq 1 60); do
    ollama list >/dev/null 2>&1 && break
    sleep 2
done
ollama list >/dev/null 2>&1 || { echo "Ollama did not start; see $OLLAMA_LOG"; exit 1; }

# Fail early if a configured Ollama model is missing locally (no pulls on compute nodes).
MODELS=$(cd "$REPO/agents/action" && "$PY" -c "
from agent import settings
print(' '.join(sorted({settings.model_name(r) for r in ('main', 'verifier')
                       if settings.provider(r) == 'ollama'})))")
for m in $MODELS; do
    ollama show "$m" >/dev/null 2>&1 || { echo "Missing Ollama model: $m (run 'ollama pull $m')"; exit 1; }
done
echo "Local models OK: $MODELS"

# ---- Run the digested-folder workflow ---------------------------------------------------
export PYTHONUNBUFFERED=1
ARGS=("$REPO/scripts/run_opkc_digested.py" --source "$SOURCE" --baseline "$BASELINE" --python "$PY")
[[ -n "$RUN_NAME" ]]        && ARGS+=(--run-name "$RUN_NAME")
[[ "$AUTO_RECRUIT" == 1 ]]  && ARGS+=(--auto-recruit)
[[ "$AUTO_APPROVE" == 1 ]]  && ARGS+=(--auto-approve)
[[ "$KEEP_KB" == 1 ]]       && ARGS+=(--keep-kb)
[[ "$IN_PLACE" == 1 ]]      && ARGS+=(--in-place)
[[ "$SECOND_PASS" == 1 ]]   && ARGS+=(--second-pass)
# Batch jobs cannot prompt: always non-interactive (the Python default), never pass --interactive.
# shellcheck disable=SC2206
[[ -n "$EXTRA_ARGS" ]]      && ARGS+=($EXTRA_ARGS)

echo "[$(date)] ${PY} ${ARGS[*]}"
# Run in the background so the USR1 walltime trap can stop it cleanly.
RUN_PID=
on_timeout() {
    echo "[$(date)] walltime nearly reached; stopping. Re-submit to continue (completed papers are kept)."
    [[ -n "$RUN_PID" ]] && kill -TERM "$RUN_PID" 2>/dev/null || true
    exit 0
}
trap on_timeout USR1

"$PY" "${ARGS[@]}" &
RUN_PID=$!
STATUS=0
wait "$RUN_PID" || STATUS=$?
echo "[$(date)] run_opkc_digested.py exited with status $STATUS"
exit $STATUS
