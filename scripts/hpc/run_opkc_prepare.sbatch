#!/bin/bash
# Step 1 of 2: prepare full text for the OPKC desk (134 entries in desk/opkc_papers.json).
# CPU only, no model calls. Needs outbound internet (PMC / Europe PMC / publishers).
#
#   sbatch scripts/hpc/run_opkc_prepare.sbatch
#   # then: sbatch scripts/hpc/run_opkc_screening.sbatch
#   # or chain: jid=$(sbatch --parsable scripts/hpc/run_opkc_prepare.sbatch)
#   #           sbatch --dependency=afterok:$jid scripts/hpc/run_opkc_screening.sbatch
#
# Overrides (export before sbatch, or --export=ALL,VAR=value):
#   RUN_NAME  output dir under desk/runs                       (default: config.json; otherwise specify the prepared run)
#   MODE      ollama. MUST match the screening job: the run's saved
#             configuration (models, backend, KB mode) is checked on resume (default: ollama)
#
# Re-submitting retries failed preparations and keeps the rest.
# Papers with no retrievable full text become awaiting_full_text; supply PDFs with
#   .venv/bin/python agents/retrieval/tool.py requests --inbox desk/inbox

#SBATCH --job-name=opkc-prepare
#SBATCH --account=ucb535_asc5
#SBATCH --partition=acpu
#SBATCH --qos=cpu-normal
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=04:00:00
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail

REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
PY="$REPO/.venv/bin/python"
source "$REPO/scripts/workflow_defaults.sh"
RUN_NAME=${RUN_NAME:-${WORKFLOW_RUN_NAME:-$(date -u +%Y-%m-%d_%H-%M-%S_UTC)}}
MODE=${MODE:-$WORKFLOW_MODE}
OUT="$REPO/desk/runs/$RUN_NAME"
export PYTHONUNBUFFERED=1

cd "$REPO"
echo "[$(date)] job $SLURM_JOB_ID on $(hostname); prepare run=$RUN_NAME mode=$MODE"

# KB coverage mode comes from config.json.
DESK=${DESK:-$WORKFLOW_PAPERS}
ARGS=(agents/screening/run_desk.py --prepare-only --mode "$MODE" --output "$OUT" --desk "$DESK" --no-interactive)
[[ -f "$OUT/reports/run_configuration.json" ]] && ARGS+=(--resume)

echo "[$(date)] ${PY} ${ARGS[*]}"
STATUS=0
"$PY" "${ARGS[@]}" || STATUS=$?
echo "[$(date)] preparation exited with status $STATUS"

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
exit $STATUS
