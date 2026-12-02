#!/bin/bash
# Resume the OPKC desk after dropping human-supplied PDFs into the inbox PDF folder.
#
#   1. submit-dir: match every PDF to its pending full-text request and validate it (runs here;
#      needs network only to look up a first author for PDFs that do not print their DOI)
#   2. sbatch run_opkc_prepare.sbatch   (resumes the run; reuses accepted PDFs)
#   3. sbatch run_opkc_screening.sbatch (after step 2 succeeds; skip with SCREEN=0)
#
# Usage (from anywhere):
#   PROVIDED_BY='Your Name' scripts/hpc/resume_opkc.sh [--version-override KEY=VERSION ...]
#
# Example: one paper is an accepted manuscript, everything else is the published version
# (KEY is a paper_id stem or a DOI):
#   PROVIDED_BY='Your Name' scripts/hpc/resume_opkc.sh --version-override 10_1016_xxx=author_manuscript
#
# Environment overrides:
#   PROVIDED_BY  name recorded as the PDF provider                        (required)
#   VERSION      default declared version for every PDF                   (default: published)
#   PDF_DIR      folder of PDFs named <paper_id>.pdf (default: desk/uploads)
#   RUN_NAME     run dir under desk/runs                     (default: config.json; otherwise specify the prepared run)
#   MODE         ollama; must match the original run             (default: ollama)
#   SCREEN       1 = also queue screening after preparation               (default: 1)
#   SUBMIT_ONLY  1 = only run submit-dir, do not queue any Slurm jobs     (default: 0)
# Any arguments are passed through to `agents/retrieval/tool.py submit-dir`.

set -euo pipefail

REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
PY="$REPO/.venv/bin/python"
source "$REPO/scripts/workflow_defaults.sh"
INBOX="$REPO/desk/inbox"
export RUN_NAME=${RUN_NAME:-$WORKFLOW_RUN_NAME}
: "${RUN_NAME:?set RUN_NAME or execution.run_name to the prepared run name}"
export MODE=${MODE:-$WORKFLOW_MODE}
VERSION=${VERSION:-published}
PDF_DIR=${PDF_DIR:-$REPO/desk/uploads}
SCREEN=${SCREEN:-1}
SUBMIT_ONLY=${SUBMIT_ONLY:-0}
RUN_DIR="$REPO/desk/runs/$RUN_NAME"

: "${PROVIDED_BY:?set PROVIDED_BY='Your Name'}"
[[ -d "$PDF_DIR" ]] || { echo "PDF folder not found: $PDF_DIR" >&2; exit 1; }
[[ -f "$RUN_DIR/reports/run_configuration.json" ]] || { echo "no existing run to resume: $RUN_DIR" >&2; exit 1; }

cd "$REPO"
mkdir -p outputs
LOG="outputs/submit-dir-$(date +%Y%m%dT%H%M%S).json"

echo "[$(date)] submitting PDFs from $PDF_DIR (run=$RUN_NAME, default version=$VERSION)"
STATUS=0
"$PY" agents/retrieval/tool.py submit-dir --dir "$PDF_DIR" \
    --provided-by "$PROVIDED_BY" --version "$VERSION" --inbox "$INBOX" "$@" \
    > "$LOG" || STATUS=$?

"$PY" - "$LOG" <<'EOF'
import json, sys
result = json.load(open(sys.argv[1]))
if 'error' in result:
    sys.exit(f"submit-dir failed: {result['error']}: {result.get('message')}")
for r in result['results']:
    detail = r.get('paper_id') or r.get('reason') or ''
    print(f"  {r['outcome']:9} {r['pdf']:12} {r.get('requested_doi', ''):40} {detail}")
    for issue in r.get('validation_issues', []):
        print(f"            - {issue}")
print('summary:', result['summary'], '| still pending:', result['still_pending'])
print('full log (including how each PDF was matched):', sys.argv[1])
EOF
[[ $STATUS -eq 0 ]] || { echo "submit-dir exited with status $STATUS; not queueing jobs" >&2; exit $STATUS; }

if [[ "$SUBMIT_ONLY" == 1 ]]; then
    echo "SUBMIT_ONLY=1: skipping Slurm jobs"
    exit 0
fi

jid=$(sbatch --parsable scripts/hpc/run_opkc_prepare.sbatch)
echo "queued preparation job $jid (RUN_NAME=$RUN_NAME MODE=$MODE)"
if [[ "$SCREEN" == 1 ]]; then
    sid=$(sbatch --parsable --dependency=afterok:$jid scripts/hpc/run_opkc_screening.sbatch)
    echo "queued screening job $sid (starts after $jid succeeds)"
fi
echo "logs: $REPO/outputs/slurm-opkc-*-<jobid>.out"
