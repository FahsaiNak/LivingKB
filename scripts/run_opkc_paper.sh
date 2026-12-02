#!/bin/bash
# Run the whole LivingKB workflow on ONE OPKC paper, locally:
#
#   1. retrieval  - prepare full text + metadata, acquire linked data   (inside run_desk.py)
#   2. screening  - Reader/Locator/Librarian/Critic desk -> desk/runs/<run>/<paper_id>/screening.json
#   3. action     - plan, extract, validate, verify, then ask YOU to approve the KB diff
#
# Default paper: Ke et al. 2022, Nat Microbiol, doi 10.1038/s41564-022-01105-z
#
# Usage (from anywhere):
#   scripts/run_opkc_paper.sh                       # Ke et al. 2022
#   scripts/run_opkc_paper.sh 10.xxxx/yyyy "Title"  # any other paper
#
# Environment overrides:
#   RUN_NAME     run dir under desk/runs              (default: config.json or UTC date-time)
#   MODE         ollama (local inference)   (default: ollama)
#   KB_MODE      snapshot = check coverage against KB/opkc/kb_index.csv;
#                creation = skip KB coverage checks                       (default: snapshot)
#   INTERACTIVE  1 = answer curator questions and approve/reject in this terminal;
#                0 = leave them pending (action prints a thread ID to approve later)  (default: config.json)
#   SKIP_ACTION  1 = stop after screening                                  (default: 0)
#   LIVINGKB_CONFIG optional custom configuration JSON (default: config.json)
#   KB_PROVIDER / KB_MODEL / KB_VERIFIER_PROVIDER / KB_VERIFIER_MODEL
#                action model selection, read by agents/action (defaults: config.json)
#
# Only this one paper is screened: a one-paper desk file is written into the run folder,
# so desk/opkc_papers.json (the full OPKC paper list) is not touched.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PY:-$REPO/.venv/bin/python}"
DOI="${1:-10.1038/s41564-022-01105-z}"
TITLE="${2:-Daily longitudinal sampling of SARS-CoV-2 infection reveals substantial heterogeneity in infectiousness}"
source "$REPO/scripts/workflow_defaults.sh"
MODE="${MODE:-$WORKFLOW_MODE}"
KB_MODE="${KB_MODE:-$WORKFLOW_KB_MODE}"
INTERACTIVE="${INTERACTIVE:-$WORKFLOW_INTERACTIVE}"
SKIP_ACTION="${SKIP_ACTION:-0}"
# paper_id rule from desk/README.md: lowercase DOI, each run of other characters -> "_"
PAPER_ID="$(printf '%s' "$DOI" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/_/g; s/^_+|_+$//g')"
RUN_NAME="${RUN_NAME:-${WORKFLOW_RUN_NAME:-$(date -u +%Y-%m-%d_%H-%M-%S_UTC)}}"
RUN_DIR="$REPO/desk/runs/$RUN_NAME"

say() { printf '\n[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 0. pre-flight
say "Pre-flight checks"
[[ -x "$PY" ]] || die "no Python at $PY (create the venv or set PY=/path/to/python)"
"$PY" -c "import dotenv, langgraph, langchain_ollama" 2>/dev/null || die "missing packages. Install with:
  $PY -m pip install -r agents/retrieval/requirements.lock -r agents/screening/requirements.txt -r agents/action/requirements-dev.txt"
case "$KB_MODE" in snapshot) KB_FLAG=(--kb-index "$REPO/KB/opkc/kb_index.csv") ;; creation) KB_FLAG=(--creation) ;; *) die "KB_MODE must be snapshot or creation" ;; esac

# Check the models and endpoints selected by the shared configuration.
(cd "$REPO" && "$PY" - <<'EOF'
import sys, json, urllib.request
from agents.common import runtime
from agents.action.agent import settings
config=runtime.load()
needed={runtime.ollama_host():{m for roles in config['screening']['models'].values() for m in roles.values() if m}}
for role in ('main','verifier'):
    if settings.provider(role)=='ollama':
        needed.setdefault(settings.base_url(role),set()).add(settings.model_name(role))
for host,models in needed.items():
    try:
        have={m['name'] for m in json.load(urllib.request.urlopen(host.rstrip('/')+'/api/tags'))['models']}
    except Exception as exc:
        sys.exit(f'Ollama is not reachable at {host}: {exc}')
    missing=sorted(m for m in models if m not in have and m+':latest' not in have)
    for model in missing:
        print(f'  WARNING: model not pulled: {model} (ollama pull {model})')
EOF
)

# In a subfolder: action treats any top-level run JSON with "schema_version" as a screening record.
mkdir -p "$RUN_DIR/input"
DESK_FILE="$RUN_DIR/input/desk.json"
"$PY" - "$DESK_FILE" "$DOI" "$TITLE" <<'EOF'
import json, sys
path, doi, title = sys.argv[1:]
json.dump({'papers': [{'doi': doi, 'title': title}]}, open(path, 'w'), indent=2)
EOF
echo "  paper:  $DOI ($PAPER_ID)"
echo "  run:    $RUN_DIR"
echo "  mode:   $MODE | KB: $KB_MODE | interactive: $INTERACTIVE"
echo "  config: $LIVINGKB_CONFIG"

cd "$REPO"

# ---------------------------------------------------- 1+2. retrieval + screening
say "Retrieval + screening (run_desk.py)"
DESK_ARGS=(--mode "$MODE" --desk "$DESK_FILE" --output "$RUN_DIR" "${KB_FLAG[@]+"${KB_FLAG[@]}"}")
if [[ "$INTERACTIVE" == 1 ]]; then DESK_ARGS+=(--interactive); else DESK_ARGS+=(--no-interactive); fi
(cd agents/screening && "$PY" run_desk.py "${DESK_ARGS[@]}")

"$PY" scripts/index_run.py "$RUN_DIR" --desk "$DESK_FILE" >/dev/null 2>&1 || true
"$PY" - "$RUN_DIR/reports/summary.json" <<'EOF'
import json, sys
for row in json.load(open(sys.argv[1])):
    rec = row.get('record') or {}
    print(f"  status: {row.get('status')}  label: {rec.get('final_label') or rec.get('derived_label') or rec.get('proposed_label')}"
          + (f"  error: {row['error']}" if row.get('error') else ''))
EOF

if [[ "$SKIP_ACTION" == 1 ]]; then
    say "SKIP_ACTION=1: stopping after screening. Results in $RUN_DIR"
    exit 0
fi

# ----------------------------------------------------------------- 3. action
say "Action: readiness check"
cd agents/action
mkdir -p "$RUN_DIR/reports"
"$PY" run_maintenance.py --screening-dir "$RUN_DIR" queue | tee "$RUN_DIR/reports/action_queue.txt"
if ! awk '/^READY:/{r=1;next} /^SKIPPED:/{r=0} r' "$RUN_DIR/reports/action_queue.txt" | grep -qi "$PAPER_ID\|$DOI"; then
    say "Paper is not ready for action (see SKIPPED reason above). Screening results: $RUN_DIR"
    exit 2
fi

say "Action: recommend KB change"
ACTION_ARGS=(--screening-dir "$RUN_DIR" run-screened "$DOI")
if [[ "$INTERACTIVE" == 1 ]]; then ACTION_ARGS+=(--interactive); else ACTION_ARGS+=(--no-interactive); fi
"$PY" run_maintenance.py "${ACTION_ARGS[@]}"

say "Done. Screening + action outputs: $RUN_DIR"
