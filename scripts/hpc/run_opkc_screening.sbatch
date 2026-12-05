#!/bin/bash
# Step 2 of 2: screen the OPKC desk prepared by run_opkc_prepare.sbatch, on one H200 MIG slice (3g.71gb) with a
# private Ollama server. Requires the prepared run (same RUN_NAME and MODE). Submit from anywhere:
#
#   sbatch scripts/hpc/run_opkc_screening.sbatch
#
# Papers still missing full text are retried for preparation, then screened if that succeeds.
#
# Overrides (export before sbatch, or pass with --export=ALL,VAR=value):
#   RUN_NAME      output dir name under desk/runs   (default: config.json; otherwise specify the prepared run)
#   MODE          ollama; must match the prepare job
#                 (default: ollama)
#   MAX_RESUBMITS times the job requeues itself when walltime runs out     (default: 4)
#   OLLAMA_FLASH_ATTENTION  1 (default) or 0 to disable flash attention in the private Ollama server
#   DESK          desk JSON for a subset run (default: desk/opkc_papers.json)
#   REUSE_PREPARATION  earlier run dir; a new RUN_NAME takes its preparation results instead
#                 of needing run_opkc_prepare.sbatch (e.g. desk/runs/opkc_all)
#
# KB coverage and acquisition settings come from config.json.
#
# Re-submitting with the same RUN_NAME resumes: completed papers are kept, unresolved ones retried.
# After any config change use a new RUN_NAME: prepare it first, then screen.

#SBATCH --job-name=opkc-screen
#SBATCH --account=ucb535_asc4
#SBATCH --partition=ah200
#SBATCH --qos=gpu-normal
#SBATCH --gres=gpu:h200_3g.71gb:1
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=24:00:00
#SBATCH --signal=B:USR1@900
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail

REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
PY="$REPO/.venv/bin/python"
source "$REPO/scripts/workflow_defaults.sh"
SCRIPT="$REPO/scripts/hpc/run_opkc_screening.sbatch"
RUN_NAME=${RUN_NAME:-$WORKFLOW_RUN_NAME}
: "${RUN_NAME:?set RUN_NAME or execution.run_name to the prepared run name}"
MODE=${MODE:-$WORKFLOW_MODE}
MAX_RESUBMITS=${MAX_RESUBMITS:-4}
RESUBMIT_COUNT=${RESUBMIT_COUNT:-0}
OUT="$REPO/desk/runs/$RUN_NAME"

cd "$REPO"
REUSE_PREPARATION=${REUSE_PREPARATION:-}   # earlier run dir whose preparation is reused as is
DESK=${DESK:-$WORKFLOW_PAPERS}
DESK_ARGS=(); [[ -n "$DESK" ]] && DESK_ARGS=(--desk "$DESK")
if [[ -n "$REUSE_PREPARATION" && ! -f "$REUSE_PREPARATION/reports/summary.json" ]]; then
    echo "REUSE_PREPARATION=$REUSE_PREPARATION has no reports/summary.json"; exit 1
fi
if [[ ! -f "$OUT/reports/run_configuration.json" && -z "$REUSE_PREPARATION" ]]; then
    echo "No prepared run at $OUT; submit scripts/hpc/run_opkc_prepare.sbatch first."
    exit 1
fi
echo "[$(date)] job $SLURM_JOB_ID on $(hostname); run=$RUN_NAME mode=$MODE attempt=$RESUBMIT_COUNT"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# ---- Private Ollama server -------------------------------------------------------------
# CURC Ollama module + a private server for this job.
export OLLAMA_MODELS=/scratch/alpine/fana6609/ollama/models
set +u                                 # Lmod scripts reference unset variables
module purge
module load ollama                     # PATH, LD_LIBRARY_PATH, OLLAMA_TMPDIR, NUM_PARALLEL=1, MAX_LOADED_MODELS=1
set -u
# The module also starts an idle server on the shared fixed port 44242 (logs discarded).
# Screening uses a private server on a job-specific port so it can't hit another job's server.
# Flash attention keeps the 65k-context Critic's KV cache small. Override with OLLAMA_FLASH_ATTENTION=0
# (gpt-oss:20b crashed with 'CUDA error: an illegal memory access' on one Critic prompt with it on).
export OLLAMA_FLASH_ATTENTION=${OLLAMA_FLASH_ATTENTION:-1}
export OLLAMA_HOST=127.0.0.1:$((20000 + SLURM_JOB_ID % 20000))
mkdir -p "$OLLAMA_TMPDIR" "$OUT"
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

# Fail early if any configured model is missing locally (no pulls on compute nodes).
MODELS=$("$PY" -c "
import sys; sys.path.insert(0, 'agents/screening')
from config import Config
c = Config(backend='$MODE')
print(' '.join(sorted({m for t in c.models.values() for m in t.values() if m})))")
for m in $MODELS; do
    ollama show "$m" >/dev/null 2>&1 || { echo "Missing Ollama model: $m (run 'ollama pull $m')"; exit 1; }
done
echo "Local models OK: $MODELS"

# ---- Screening ---------------------------------------------------------------------------
# KB coverage mode comes from config.json. The run must exist (prepared by
# run_opkc_prepare.sbatch with the same RUN_NAME and MODE); --resume requires the saved run
# config to match (same MODE and config.py).
ARGS=(agents/screening/run_desk.py --mode "$MODE" --output "$OUT" "${DESK_ARGS[@]}" --no-interactive)
[[ -f "$OUT/reports/run_configuration.json" ]] && ARGS+=(--resume)
[[ -n "$REUSE_PREPARATION" ]] && ARGS+=(--reuse-preparation "$REUSE_PREPARATION")
export PYTHONUNBUFFERED=1

# Before walltime ends: stop cleanly-ish and requeue this script with --resume.
on_timeout() {
    echo "[$(date)] walltime nearly reached; stopping screening"
    kill -TERM "$RUN_PID" 2>/dev/null || true
    wait "$RUN_PID" 2>/dev/null || true
    if (( RESUBMIT_COUNT < MAX_RESUBMITS )); then
        sbatch --export=ALL,RUN_NAME="$RUN_NAME",MODE="$MODE",MAX_RESUBMITS="$MAX_RESUBMITS",RESUBMIT_COUNT=$((RESUBMIT_COUNT + 1)) "$SCRIPT"
    else
        echo "Resubmit limit reached; resume manually: RUN_NAME=$RUN_NAME sbatch $SCRIPT"
    fi
    "$PY" scripts/index_run.py "$OUT" --desk "$DESK" || echo "index_run.py failed (run results are unaffected)"
    exit 0
}
trap on_timeout USR1

echo "[$(date)] ${PY} ${ARGS[*]}"
# Run python directly in the background (no pipe) so the USR1 trap can signal it; its output
# goes to this job's SLURM log.
"$PY" "${ARGS[@]}" &
RUN_PID=$!
STATUS=0
wait "$RUN_PID" || STATUS=$?
echo "[$(date)] screening exited with status $STATUS"

# Readable per-run index (read-only; never a --kb-index input).
"$PY" scripts/index_run.py "$OUT" --desk "$DESK" || echo "index_run.py failed (run results are unaffected)"

"$PY" - "$OUT" <<'EOF'
import json, sys, collections, pathlib
out = pathlib.Path(sys.argv[1])
from agents.common import desk_layout
rows = [json.loads(p.read_text()) for p in desk_layout.entry_files(out)]
print(f"{len(rows)} entry files in {out}")
print("statuses:", dict(collections.Counter(r.get('status') for r in rows)))
EOF

# Tool-use audit of the finished run (read-only). The output mirrors RUN_NAME so runs that
# share a group name (e.g. <config>/opkc_mo) do not overwrite each other.
"$PY" -B eval/scripts/trajectory_audit.py "$OUT" --out "$REPO/eval/runs/$RUN_NAME/trajectory_audit" \
    || echo "trajectory_audit.py failed (run results are unaffected)"
exit $STATUS
