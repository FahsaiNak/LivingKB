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
#   RUN_NAME     run dir under desk/runs              (default: <paper_id>-<UTC timestamp>)
#   MODE         ollama | hybrid (hybrid needs NVIDIA_API_KEY in .env)   (default: ollama)
#   KB_MODE      snapshot = check coverage against KB/opkc/kb_index.csv;
#                creation = skip KB coverage checks                       (default: snapshot)
#   INTERACTIVE  1 = answer curator questions and approve/reject in this terminal;
#                0 = leave them pending (action prints a thread ID to approve later)  (default: 1)
#   SKIP_ACTION  1 = stop after screening                                  (default: 0)
#   LOCAL_MODELS 1 = screen with SCREEN_MODELS below instead of agents/screening/config.py
#                (both Router tiers use the same set; config.py is not edited)  (default: 1)
#   SCREEN_MODELS  JSON role -> Ollama model used when LOCAL_MODELS=1
#   KB_PROVIDER / KB_MODEL / KB_VERIFIER_PROVIDER / KB_VERIFIER_MODEL
#                action model selection, read by agents/action (default: ollama qwen3:4b)
#
# Only this one paper is screened: a one-paper desk file is written into the run folder,
# so desk/opkc_papers.json (the full OPKC paper list) is not touched.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PY:-$REPO/.venv/bin/python}"
DOI="${1:-10.1038/s41564-022-01105-z}"
TITLE="${2:-Daily longitudinal sampling of SARS-CoV-2 infection reveals substantial heterogeneity in infectiousness}"
MODE="${MODE:-ollama}"
KB_MODE="${KB_MODE:-snapshot}"
INTERACTIVE="${INTERACTIVE:-1}"
SKIP_ACTION="${SKIP_ACTION:-0}"
LOCAL_MODELS="${LOCAL_MODELS:-1}"
# Models pulled on this machine. Critic stays a different family from the Reader;
# gemma4:12b has vision, so it also serves as figure inspector.
DEFAULT_SCREEN_MODELS='{"router": "qwen3:8b", "planner": "gemma4:12b", "librarian": "qwen3:8b", "reader": "gemma4:12b", "locator": "qwen3:8b", "critic": "gpt-oss:20b", "figure_inspector": "gemma4:12b"}'
SCREEN_MODELS="${SCREEN_MODELS:-$DEFAULT_SCREEN_MODELS}"
export LOCAL_MODELS SCREEN_MODELS

# paper_id rule from desk/README.md: lowercase DOI, each run of other characters -> "_"
PAPER_ID="$(printf '%s' "$DOI" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/_/g; s/^_+|_+$//g')"
RUN_NAME="${RUN_NAME:-$PAPER_ID-$(date -u +%Y%m%dT%H%M%SZ)}"
RUN_DIR="$REPO/desk/runs/$RUN_NAME"

say() { printf '\n[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 0. pre-flight
say "Pre-flight checks"
[[ -x "$PY" ]] || die "no Python at $PY (create the venv or set PY=/path/to/python)"
"$PY" -c "import dotenv, langgraph, langchain_ollama" 2>/dev/null || die "missing packages. Install with:
  $PY -m pip install -r agents/retrieval/requirements.lock -r agents/screening/requirements.txt -r agents/action/requirements-dev.txt"
case "$KB_MODE" in snapshot) KB_FLAG=() ;; creation) KB_FLAG=(--creation) ;; *) die "KB_MODE must be snapshot or creation" ;; esac

if [[ "$MODE" == ollama || "${KB_PROVIDER:-ollama}" == ollama ]]; then
    OLLAMA_HOST="${OLLAMA_HOST:-http://localhost:11434}"
    curl -sf "$OLLAMA_HOST/api/tags" >/dev/null || die "Ollama is not reachable at $OLLAMA_HOST (start it with: ollama serve)"
    # Warn (not fail) about models the configs name that are not pulled; the Router may not need every tier.
    (cd "$REPO/agents/screening" && "$PY" - "$OLLAMA_HOST" "$MODE" "${KB_PROVIDER:-ollama}" "${KB_MODEL:-qwen3:4b}" "${KB_VERIFIER_MODEL:-}" <<'EOF'
import json, os, sys, urllib.request
host, mode, kb_provider, kb_model, verifier = sys.argv[1:]
have = {m['name'] for m in json.load(urllib.request.urlopen(host + '/api/tags'))['models']}
need = set()
if mode == 'ollama':
    if os.environ['LOCAL_MODELS'] == '1':
        need |= set(json.loads(os.environ['SCREEN_MODELS']).values())
    else:
        from config import Config
        for roles in Config(backend=mode).models.values():
            need |= {m for m in roles.values() if isinstance(m, str)}
if kb_provider == 'ollama':
    need |= {kb_model} | ({verifier} if verifier else set())
missing = sorted(m for m in need if m not in have and m + ':latest' not in have)
for m in missing:
    print(f'  WARNING: model not pulled: {m}   (ollama pull {m})')
print('  models OK' if not missing else '  (missing models fail only if a role actually uses them)')
EOF
    )
fi

# In a subfolder: action treats any top-level run JSON with "schema_version" as a screening record.
mkdir -p "$RUN_DIR/input"
DESK_FILE="$RUN_DIR/input/desk.json"
"$PY" - "$DESK_FILE" "$DOI" "$TITLE" <<'EOF'
import json, sys
path, doi, title = sys.argv[1:]
json.dump({'schema_version': '1.0', 'papers': [{'doi': doi, 'title': title}]}, open(path, 'w'), indent=2)
EOF
echo "  paper:  $DOI ($PAPER_ID)"
echo "  run:    $RUN_DIR"
echo "  mode:   $MODE | KB: $KB_MODE | interactive: $INTERACTIVE"
[[ "$LOCAL_MODELS" == 1 ]] && echo "  screening models: $SCREEN_MODELS"

cd "$REPO"

# ---------------------------------------------------- 1+2. retrieval + screening
say "Retrieval + screening (run_desk.py)"
DESK_ARGS=(--mode "$MODE" --desk "$DESK_FILE" --output "$RUN_DIR" "${KB_FLAG[@]+"${KB_FLAG[@]}"}")
[[ "$INTERACTIVE" == 1 ]] && DESK_ARGS+=(--interactive)
if [[ "$LOCAL_MODELS" == 1 ]]; then
    # Override the model table at construction time, then run run_desk.py unchanged.
    # run_configuration.json records the models actually used.
    (cd agents/screening && "$PY" - "${DESK_ARGS[@]}" <<'EOF'
import json, os, runpy, sys
import config
local = json.loads(os.environ['SCREEN_MODELS'])
_post_init = config.Config.__post_init__
def post_init(self):
    self.models = {'small': dict(local), 'large': dict(local)}
    _post_init(self)   # hybrid still swaps in the hosted Reader
config.Config.__post_init__ = post_init
sys.argv = ['run_desk.py', *sys.argv[1:]]
runpy.run_path('run_desk.py', run_name='__main__')
EOF
    )
else
    (cd agents/screening && "$PY" run_desk.py "${DESK_ARGS[@]}")
fi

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
[[ "$INTERACTIVE" == 1 ]] && ACTION_ARGS+=(--interactive)
"$PY" run_maintenance.py "${ACTION_ARGS[@]}"

say "Done. Screening + action outputs: $RUN_DIR"
