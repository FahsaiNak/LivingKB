#!/bin/bash
# Step 3: run action (KB maintenance) on a completed screening run, on one H200 MIG slice
# (3g.71gb) with a private Ollama server. Batch jobs cannot prompt, so every proposal pauses at human review.
# Submit from anywhere:
#
#   RUN_NAME=my-study sbatch scripts/hpc/run_opkc_action.sbatch
#
# Then review each printed proposal and decide from a login node (no GPU or model needed),
# in the action folder so the same checkpoint database is used:
#
#   cd agents/action
#   ../../.venv/bin/python run_maintenance.py approve THREAD_ID   # or: reject THREAD_ID
#
# Overrides (export before sbatch, or pass with --export=ALL,VAR=value):
#   RUN_NAME   screening run under desk/runs (default: config.json execution.run_name)
#   KEYS       space-separated DOIs or paper_ids to run (default: every paper `queue` lists
#              as ready). Papers already actioned or awaiting review are not ready, so
#              re-submitting does not repeat them.
#
# Models come from config.json (action.model / action.verifier_model).

#SBATCH --job-name=opkc-action
#SBATCH --account=ucb535_asc4
#SBATCH --partition=ah200
#SBATCH --qos=gpu-normal
#SBATCH --gres=gpu:h200_3g.71gb:1
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=12:00:00
#SBATCH --signal=B:USR1@600
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail

REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
PY="$REPO/.venv/bin/python"
source "$REPO/scripts/workflow_defaults.sh"
RUN_NAME=${RUN_NAME:-$WORKFLOW_RUN_NAME}
: "${RUN_NAME:?set RUN_NAME or execution.run_name to the screening run name}"
SCREENING_DIR="$REPO/desk/runs/$RUN_NAME"
KEYS=${KEYS:-}

[[ -f "$SCREENING_DIR/reports/run_configuration.json" ]] || {
    echo "No screening run at $SCREENING_DIR; run run_opkc_screening.sbatch first."; exit 1; }
echo "[$(date)] job $SLURM_JOB_ID on $(hostname); run=$RUN_NAME"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# ---- Private Ollama server (same setup as run_opkc_screening.sbatch) --------------------
export OLLAMA_MODELS=/scratch/alpine/fana6609/ollama/models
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

# The checkpoint database and proposals are relative to this folder (data/); approve/reject
# must later run from the same folder.
cd "$REPO/agents/action"

# Fail early if a configured Ollama model is missing locally (no pulls on compute nodes).
MODELS=$("$PY" -c "
from agent import settings
print(' '.join(sorted({settings.model_name(r) for r in ('main', 'verifier')
                       if settings.provider(r) == 'ollama'})))")
for m in $MODELS; do
    ollama show "$m" >/dev/null 2>&1 || { echo "Missing Ollama model: $m (run 'ollama pull $m')"; exit 1; }
done
echo "Local models OK: $MODELS"

export PYTHONUNBUFFERED=1
ACTION=("$PY" run_maintenance.py --screening-dir "$SCREENING_DIR")

echo "[$(date)] queue before action:"
"${ACTION[@]}" queue

if [[ -n "$KEYS" ]]; then
    read -r -a TARGETS <<< "$KEYS"
else
    mapfile -t TARGETS < <("${ACTION[@]}" queue | awk '/^READY:/{r=1; next} /^SKIPPED:/{r=0} r && NF {print $1}')
fi
(( ${#TARGETS[@]} )) || { echo "No papers ready for action."; exit 0; }
echo "Papers to run (${#TARGETS[@]}): ${TARGETS[*]}"

# Before walltime ends: stop the current paper; re-submit to continue with the rest.
RUN_PID=
on_timeout() {
    echo "[$(date)] walltime nearly reached; stopping. Re-submit with RUN_NAME=$RUN_NAME to continue."
    [[ -n "$RUN_PID" ]] && kill -TERM "$RUN_PID" 2>/dev/null || true
    exit 0
}
trap on_timeout USR1

FAILED=0
for key in "${TARGETS[@]}"; do
    echo "[$(date)] ===== run-screened $key"
    # One paper per process, in the background so the USR1 trap can interrupt it.
    "${ACTION[@]}" run-screened "$key" --no-interactive &
    RUN_PID=$!
    if ! wait "$RUN_PID"; then
        echo "[$(date)] $key: action exited with an error"
        FAILED=$((FAILED + 1))
    fi
    RUN_PID=
done

echo "[$(date)] queue after action:"
"${ACTION[@]}" queue
echo "Review paused proposals above (search this log for 'Paused for review'); $FAILED paper(s) errored."
exit $(( FAILED > 0 ))
