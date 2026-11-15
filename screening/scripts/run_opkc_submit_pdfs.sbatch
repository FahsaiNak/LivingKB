#!/bin/bash
# Submit human-supplied PDFs (submit-dir) between the prepare and screening jobs, so no other job
# writes the inbox at the same time. Chain it:
#   jid=$(sbatch --parsable screening/scripts/run_opkc_prepare.sbatch)
#   pid=$(sbatch --parsable --dependency=afterok:$jid screening/scripts/run_opkc_submit_pdfs.sbatch)
#   sbatch --dependency=afterok:$pid screening/scripts/run_opkc_screening.sbatch
#
# Overrides: PROVIDED_BY (default FN), VERSION (default published), RUN_NAME (default opkc_all),
# EXTRA_ARGS (extra submit-dir arguments, e.g. --version-override 072=author_manuscript).

#SBATCH --job-name=opkc-submit-pdfs
#SBATCH --account=ucb535_asc5
#SBATCH --partition=acpu
#SBATCH --qos=cpu-normal
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=02:00:00
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail
REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
RUN_NAME=${RUN_NAME:-opkc_all}
INBOX="$REPO/screening/outputs/inbox"
LOG="$REPO/outputs/submit-dir-$(date +%Y%m%dT%H%M%S).json"
cd "$REPO"
echo "[$(date)] job ${SLURM_JOB_ID:-local}: submit-dir -> $LOG"
# shellcheck disable=SC2086
.venv/bin/python retrieval/tool.py submit-dir --dir "$INBOX/full_text_requests/pdfs" \
    --run-dir "$REPO/screening/outputs/desk/$RUN_NAME" --provided-by "${PROVIDED_BY:-FN}" \
    --version "${VERSION:-published}" --inbox "$INBOX" ${EXTRA_ARGS:-} > "$LOG"
.venv/bin/python - "$LOG" <<'EOF'
import json, sys
r = json.load(open(sys.argv[1]))
if 'error' in r:
    sys.exit(f"submit-dir failed: {r}")
for x in r['results']:
    print(f"  {x['outcome']:9} {x['pdf']:12} {x.get('requested_doi', ''):40} {x.get('paper_id') or x.get('reason') or ''}")
    for i in x.get('validation_issues', []):
        if i['severity'] == 'error':
            print(f"            - {i['code']}: {i['message']}")
print('summary:', r['summary'], '| still pending:', r['still_pending'])
EOF
