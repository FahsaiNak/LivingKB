#!/bin/bash
# Step 2 of 2: screen the OPKC desk prepared by run_opkc_prepare.sbatch, on one A100 with a
# private Ollama server. Requires the prepared run (same RUN_NAME and MODE). Submit from anywhere:
#
#   sbatch screening/scripts/run_opkc_screening.sbatch
#
# Papers still missing full text are retried for preparation, then screened if that succeeds.
#
# Overrides (export before sbatch, or pass with --export=ALL,VAR=value):
#   RUN_NAME      output dir name under screening/outputs/desk   (default: opkc_all)
#   MODE          ollama | hybrid; must match the prepare job (hybrid needs NVIDIA_API_KEY in .env)
#                 (default: ollama)
#   MAX_RESUBMITS times the job requeues itself when walltime runs out     (default: 4)
#   EVALUATE      1 = score against human labels after the run finishes    (default: 1)
#   DESK          desk JSON for a subset run (default: screening/fixtures/opkc/desk.json)
#   REUSE_PREPARATION  earlier run dir; a new RUN_NAME takes its preparation results instead
#                 of needing run_opkc_prepare.sbatch (e.g. screening/outputs/desk/opkc_all)
#
# KB mode: CREATION (no --kb-index). KB lookup and the Librarian are skipped, DAI is disabled,
# coverage is saved as not_assessed. Never pass retrieval/fixtures/opkc/kb_index.csv here: it
# contains these same papers plus human statuses.
#
# Re-submitting with the same RUN_NAME resumes: completed papers are kept, unresolved ones retried.
# After any config change use a new RUN_NAME: prepare it first, then screen.

#SBATCH --job-name=opkc-screen
#SBATCH --account=ucb535_asc4
#SBATCH --partition=aa100
#SBATCH --qos=gpu-normal
#SBATCH --gres=gpu:1
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=24:00:00
#SBATCH --signal=B:USR1@900
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail

REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
SCRIPT="$REPO/screening/scripts/run_opkc_screening.sbatch"
RUN_NAME=${RUN_NAME:-opkc_all}
MODE=${MODE:-ollama}
MAX_RESUBMITS=${MAX_RESUBMITS:-4}
RESUBMIT_COUNT=${RESUBMIT_COUNT:-0}
EVALUATE=${EVALUATE:-1}
OUT="$REPO/screening/outputs/desk/$RUN_NAME"
PY="$REPO/.venv/bin/python"

cd "$REPO"
REUSE_PREPARATION=${REUSE_PREPARATION:-}   # earlier run dir whose preparation is reused as is
DESK=${DESK:-}                             # desk JSON (default: the OPKC desk in run_desk.py)
DESK_ARGS=(); [[ -n "$DESK" ]] && DESK_ARGS=(--desk "$DESK")
if [[ -n "$REUSE_PREPARATION" && ! -f "$REUSE_PREPARATION/summary.json" ]]; then
    echo "REUSE_PREPARATION=$REUSE_PREPARATION has no summary.json"; exit 1
fi
if [[ ! -f "$OUT/run_configuration.json" && -z "$REUSE_PREPARATION" ]]; then
    echo "No prepared run at $OUT; submit screening/scripts/run_opkc_prepare.sbatch first."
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
export OLLAMA_FLASH_ATTENTION=1        # smaller KV cache for the 65k-context Critic
export OLLAMA_HOST=127.0.0.1:$((20000 + SLURM_JOB_ID % 20000))
mkdir -p "$OLLAMA_TMPDIR" "$OUT"
OLLAMA_LOG="$REPO/screening/outputs/ollama-$SLURM_JOB_ID.log"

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
import sys; sys.path.insert(0, 'screening')
from config import Config
c = Config(backend='$MODE')
print(' '.join(sorted({m for t in c.models.values() for m in t.values() if m and '/' not in m})))")
for m in $MODELS; do
    ollama show "$m" >/dev/null 2>&1 || { echo "Missing Ollama model: $m (run 'ollama pull $m')"; exit 1; }
done
echo "Local models OK: $MODELS"

# ---- Screening ---------------------------------------------------------------------------
# Creation mode: deliberately no --kb-index. The run must exist (prepared by
# run_opkc_prepare.sbatch with the same RUN_NAME and MODE); --resume requires the saved run
# config to match (same MODE and config.py).
ARGS=(screening/run_desk.py --mode "$MODE" --output "$OUT" "${DESK_ARGS[@]}")
[[ -f "$OUT/run_configuration.json" ]] && ARGS+=(--resume)
[[ -n "$REUSE_PREPARATION" ]] && ARGS+=(--reuse-preparation "$REUSE_PREPARATION")
export PYTHONUNBUFFERED=1

# Before walltime ends: stop cleanly-ish and requeue this script with --resume.
on_timeout() {
    echo "[$(date)] walltime nearly reached; stopping screening"
    kill -TERM "$RUN_PID" 2>/dev/null || true
    wait "$RUN_PID" 2>/dev/null || true
    if (( RESUBMIT_COUNT < MAX_RESUBMITS )); then
        sbatch --export=ALL,RUN_NAME="$RUN_NAME",MODE="$MODE",EVALUATE="$EVALUATE",MAX_RESUBMITS="$MAX_RESUBMITS",RESUBMIT_COUNT=$((RESUBMIT_COUNT + 1)) "$SCRIPT"
    else
        echo "Resubmit limit reached; resume manually: RUN_NAME=$RUN_NAME sbatch $SCRIPT"
    fi
    "$PY" scripts/index_run.py "$OUT" || echo "index_run.py failed (run results are unaffected)"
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

# ---- Post-hoc evaluation (labels never reach the agents) -------------------------------
if [[ $STATUS -eq 0 && "$EVALUATE" == "1" ]]; then
    "$PY" screening/run_desk.py --mode "$MODE" --output "$OUT" --resume "${DESK_ARGS[@]}" \
        ${REUSE_PREPARATION:+--reuse-preparation "$REUSE_PREPARATION"} \
        --reference-labels screening/fixtures/opkc/human_labels.json || true
fi

# Readable per-run index (read-only; never a --kb-index input).
"$PY" scripts/index_run.py "$OUT" || echo "index_run.py failed (run results are unaffected)"

"$PY" - "$OUT" <<'EOF'
import json, sys, collections, pathlib
out = pathlib.Path(sys.argv[1])
rows = [json.loads(p.read_text()) for p in sorted(out.glob('[0-9][0-9][0-9].json'))]
print(f"{len(rows)} entry files in {out}")
print("statuses:", dict(collections.Counter(r.get('status') for r in rows)))
EOF
exit $STATUS
