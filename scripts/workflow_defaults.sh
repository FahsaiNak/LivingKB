# Shared launcher settings. Source after setting REPO and PY; no model calls.
# Existing environment overrides are applied by the calling launcher.
_WORKFLOW_DEFAULTS="$(cd "$REPO" && "$PY" - <<'PY'
from agents.common import runtime
config=runtime.load()
execution=config['execution']
print(runtime.config_path())
print(execution['run_name'] or '')
print(runtime.resolve_path(execution['papers']))
print(int(execution['interactive']))
print('creation' if execution['creation'] else 'snapshot')
print(config['screening']['backend'])
PY
)"
{
    IFS= read -r LIVINGKB_CONFIG
    IFS= read -r WORKFLOW_RUN_NAME
    IFS= read -r WORKFLOW_PAPERS
    IFS= read -r WORKFLOW_INTERACTIVE
    IFS= read -r WORKFLOW_KB_MODE
    IFS= read -r WORKFLOW_MODE
} <<< "$_WORKFLOW_DEFAULTS"
export LIVINGKB_CONFIG
unset _WORKFLOW_DEFAULTS
