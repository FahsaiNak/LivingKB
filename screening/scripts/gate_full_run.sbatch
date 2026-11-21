#!/bin/bash
# Gate: after the figure-inspection trial, launch the full desk run only if the trial shows the
# figure inspector working. Pass criteria: results file exists, >= 5 figures inspected, no errors,
# at least one figure 'verified', and at most half 'unclear'.
#   sbatch --dependency=afterok:<trial job> --export=ALL,TRIAL_JOB=<id> screening/scripts/gate_full_run.sbatch
#SBATCH --job-name=gate-full-run
#SBATCH --account=ucb535_asc5
#SBATCH --partition=acpu
#SBATCH --qos=cpu-normal
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=00:10:00
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out
set -euo pipefail
REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
cd "$REPO"
RESULTS="outputs/figure_trial-${TRIAL_JOB}.json"
if .venv/bin/python - "$RESULTS" <<'PY'
import json, sys, collections
try:
    rows = json.load(open(sys.argv[1]))
except Exception as exc:
    sys.exit(f'FAIL: no trial results ({exc})')
c = collections.Counter(r['status'] for r in rows)
print('trial statuses:', dict(c), '| mean seconds:', round(sum(r['seconds'] for r in rows) / max(1, len(rows))))
for r in rows:
    print(f"  {r['entry']} {r['figure']}: {r['status']} {r.get('reasons')}")
ok = len(rows) >= 5 and not c['error'] and c['verified'] >= 1 and c['unclear'] <= len(rows) / 2
print('PASS' if ok else 'FAIL: criteria not met')
sys.exit(0 if ok else 1)
PY
then
    RUN=${FULL_RUN_NAME:-opkc_v2}
    pid=$(sbatch --parsable --export=ALL,RUN_NAME="$RUN" screening/scripts/run_opkc_prepare.sbatch)
    jid=$(sbatch --parsable --dependency=afterok:$pid --export=ALL,RUN_NAME="$RUN" screening/scripts/run_opkc_screening.sbatch)
    echo "submitted full desk run $RUN: prepare job $pid, then screening job $jid"
else
    echo "full run NOT submitted; review the trial output"
fi
