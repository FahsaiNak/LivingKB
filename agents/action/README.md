# Action

Turns a screened paper into concrete OPKC changes. The model only interprets: it picks
the source, field bindings, units and time basis. Code materializes every row, checks
it, and computes the exact before/after diff. A separate model call reviews the result,
and a person approves the diff before anything is written to `KB/opkc/opkc.csv`.

## Workflow

`maintain_graph.py` is a LangGraph with a SQLite checkpoint, so a paused review
survives restarts:

```text
intake (agent/intake.py): screened record + hashed paper/data bundle; refuses pending review,
  │                       pending recovery, unresolved labels and hash mismatches
  ▼
agent ─► tools (optional KB/paper lookups, max 8 rounds)
  │  └─ figure-only source or missing bytes ─► source_work (queue digitization / byte recovery) ─► end
  ▼
proposal   model returns a narrow table decision; code assembles the extraction plan
  ▼
validate   extraction.py reads the whole selected CSV/TSV/XLSX table, builds canonical rows with
  │        cell provenance, and runs mapping, identity, unit, specimen, species and time checks
  │        (invalid → specific feedback → proposal, up to 3 attempts; a repeated plan stops)
  ▼
verify     separate model call reviews sampled rows, bindings and deterministic warnings
  ▼
human_review (interrupt) ─► apply: lock, recheck KB/schema/source hashes, journal, replace CSV,
                                   refresh the KB index, write a receipt
```

Outcomes: `recruit`/`revise` with a source-backed plan are applied after approval.
`retire` and `schema_gap` are saved for manual handling. A clean `no_action` is recorded
without a person. Failures and holds save a recovery task named by cause
(`resolve_source_mapping`, `resolve_duplicate_observations`, `lineage_review`,
`rescreen_source_mapping`).

Checks that hold a plan rather than write wrong rows include:
- conflicting or duplicate measurement identities, listed with their source rows;
- a constant species, specimen or units that disagrees with a column stating it per row;
- an ID column that names a virus lineage or variant;
- a table pooling several publications.

A Ct column whose no-detection value (e.g. 40) is stated in the paper gets
`BelowLOD=true` and `LOD_max`. Without that statement, the review shows a warning.

## Run

From `agents/action/`, against a screening run:

```sh
python run_maintenance.py --screening-dir ../../desk/runs/<run> queue                  # ready / skipped
python run_maintenance.py --screening-dir ../../desk/runs/<run> run-screened <DOI> --interactive
python run_maintenance.py approve <THREAD_ID>        # or: reject <THREAD_ID>
python run_maintenance.py recover-application <ID>   # replay an interrupted write
python run_maintenance.py --screening-dir ../../desk/runs/<run> export-handoff <DOI> \
       --inbox ../../desk/inbox --output <folder>    # rebuild a portable bundle for an older record
```

`run-screened --source-mapping-id <ID>` resumes one specific measurement from a saved
recovery task.

| Setting | Default |
| --- | --- |
| `KB_PROVIDER`, `KB_MODEL` | `ollama`, `qwen3:4b` (also `openai`, `anthropic`) |
| `KB_VERIFIER_PROVIDER`, `KB_VERIFIER_MODEL` | same as the main model |
| `OPKC_KB_PATH`, `OPKC_SCHEMA_PATH` | `KB/opkc/opkc.csv`, `KB/opkc/schema.json` |
| `KB_PROPOSALS_DIR`, `KB_CHECKPOINT_DB` | `data/proposals`, `data/checkpoints.sqlite` (relative to the working directory) |

Applied changes keep `before.csv`, `after.csv`, the approved plan and a receipt under
`KB/opkc/.opkc.csv.applications/<id>/`. Status is written back to the run's
`reports/paper_status_index.json` (older runs: `outputs/` or the run root). Run entries are
`<paper_id>/screening.json`, with adjacent `acquisition.json` and `evidence/`;
run-level files live in `reports/`. Historical flat `<paper_id>.json` entries
remain readable. Reusable source files live in `desk/inbox/<paper_id>/data/`.

## Code

| File | Role |
| --- | --- |
| `run_maintenance.py` | Command line: queue, run, approve/reject, recover, export |
| `maintain_graph.py` | The action graph |
| `agent/intake.py` | Screening handoff validation and paper text |
| `agent/planning.py`, `agent/ingestion_models.py`, `agent/prompts.py`, `agent/llm.py` | Planning context, model-facing schemas, prompts, model setup |
| `agent/extraction.py`, `agent/checks.py`, `agent/evidence.py`, `agent/columns.py` | Row materialization and deterministic checks |
| `agent/verifier.py` | Independent review |
| `agent/application.py`, `agent/database.py` | Hash-bound diffs and the journalled KB writer |
| `agent/tools.py`, `agent/corpus.py`, `agent/state.py`, `agent/models.py`, `agent/settings.py` | Graph tools, KB reference data, state and settings |

## Tests

```sh
cd agents/action && python -m pytest -q
```

Graph tests use scripted models (`tests/scripted.py`). The whole-workflow tests
run screening's real graph on its synthetic papers and feed the output into
action, in a scratch copy of the repository layout. Tests that need a populated KB
are skipped while `KB/opkc/opkc.csv` is empty; point `OPKC_KB_PATH` at a populated
copy to run them.

Screening intake accepts shared-release `2.4.0` records and historical formats
`1.0`–`1.7`. The supported set comes from
`../schemas/screening_record.schema.json`. For new records that contract also
requires the report version, KB vocabulary version and field-mapping versions to
agree; it preserves the existing eligibility, review and recovery checks.
