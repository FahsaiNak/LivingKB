# Action agent

Independent copy of `maintenance/` from `origin/recommender_inputs` at commit
`3f933056667b7ee7cfd655d6c613d9163548ab05`, created on `opkc_rec` as a baseline
for extraction and recommendation work. The source agent is unchanged. This copy now uses the shared OPKC field contract
at [`../KB/opkc/schema.json`](../KB/opkc/schema.json).

The entry point remains `python run_maintenance.py`; `maintain_graph.py` defines
the full agentic workflow. Run from `action/` to use its proposal/checkpoint directories and the central
`../KB/opkc/opkc.csv` target. `OPKC_KB_PATH` can select another KB. Screened runs write status
back to the selected screening directory.

(run these commands from the `action/` directory)  
### Install requirements:
* (latest testing) 
`python -m pip install -r requirements-dev.txt`

### Testing
* `python -m pytest -q`                       (*runs syntax and screening compatability testing everything*)
* `python -m pytest -q tests/test_real_kb.py` (*the real-KB data layer only*)
* `python -m pytest -q -k real` (*all real-KB tests*)
* `python -m pytest -q tests/test_real_opkc_v3.py` (*the whole agent on the real screener's opkc_v3 desk output, scripted model*)

The opkc_v3 tests read `../desk/runs/opkc_v3` (override with
`OPKC_V3_DIR`) and the real KB/schema; they run on private copies and skip
when any of those are missing.
---
* `python run_demo.py` --check (*preflight: files, mapping, screener output*)
* `python run_demo.py --mode mock` (*scripted model, whole flow, no model run*)
* `python run_demo.py --mode ollama --paper p1 --interactive` (*the real model - **takes a long time and very strenuous so haven't fully tested yet***)

### Run the demo against the real opkc_v3 screener output
Instead of the screener's built-in mock demo, point `--screening-dir` at an existing
screener output folder. The opkc_v3 desk run is keyed by DOI (real DE papers); `--paper`
takes a DOI key or `all`. The folder is copied first, so the real output is never modified.
* `python run_demo.py --screening-dir ../desk/runs/opkc_v3 --check` (*list READY papers*)
* `python run_demo.py --screening-dir ../desk/runs/opkc_v3 --mode mock` (*scripted recruit on every READY paper*)
* `python run_demo.py --screening-dir ../desk/runs/opkc_v3 --mode mock --paper 10.7554/elife.81849` (*one paper*)
* `python run_demo.py --screening-dir ../desk/runs/opkc_v3 --mode full --provider openai --interactive` (*the real model*)

### Shared OPKC contract

Screening and action read one versioned schema and vocabulary. All 41 existing
KB column names are canonical. The active CSV is header-only by deliberate curator reset; the original populated data is backed up outside the active store.
The nine screening essential fields use the same definitions, evidence rules,
allowed derivations, and counterexamples. Action's `get_opkc_schema(fields=[...])`
tool returns that full guidance; its default response is a compact overview.

`IndivID` remains the study-local source ID. For recruitment proposals containing
both `StudyID` and `IndivID`, code derives `GlobalIndivID = StudyID + "_" + IndivID`
and carries the inputs' evidence references. A conflicting supplied global ID
is rejected. Missing components are never fabricated. Existing KB IDs are not
regenerated. Source-backed table recruitment now produces concrete insert operations; unbound recommendations remain manual.

The default shared-schema path resolves relative to the source files, regardless
of the current directory. `OPKC_SCHEMA_PATH` / demo `--schema` remain explicit
custom-schema overrides. Legacy human-readable field names are accepted as
proposal inputs for compatibility; tools and targets emit canonical column names.


### Central KB access

The default working CSV is `../KB/opkc/opkc.csv`; schema, paper index and inspection
metadata are in the same shared folder. Paths resolve from the source files, so
changing the process working directory does not select a different KB. Approved
central revisions regenerate the derived index and inspection report. Custom
`OPKC_KB_PATH` targets do not inherit central/frozen-reference coverage; explicitly
set `OPKC_CORPUS_DIR` for their own index when required. Scratch demos copy the
central target before testing edits. The former unused duplicate demo CSV was removed.


### Screening intake and per-run tools

All screened input forms use one schema/readiness gate, including filenames and
standalone JSON. Supported screening message versions are `1.0`–`1.7`; future
versions require explicit support. Pending review/recovery, absent final labels,
ineligible labels, explicit negative handoff readiness and completed action states
are rejected. JSON intake failures are never reinterpreted as standalone paper text.

The status index overlays current screening records by canonical DOI (or paper ID
when no DOI exists). First writes preserve the full queue; partial indexes and
new records are discovered on later reads. Old action outcomes/checkpoint references
are discarded when the screening record ID changes; stale status writes are refused.
Conflicting legacy alias statuses require resolution rather than reopening work.

Paper-reading tools use LangGraph `InjectedState`, which supplies paper/record
context to threaded tool execution without exposing it as model-controlled input.
There is no mutable per-thread paper context. Direct developer tool invocations
supply `state` explicitly; the full graph injects it automatically. Concurrent
read-only source-tool executions are tested. Application writes use one advisory lock and reject stale approved KB hashes; deliberate external editors must coordinate with that writer.

### Source-backed table ingestion

New screening desk envelopes contain `handoff`: a copied full paper and selected
verified artifacts under `evidence/`, addressed by relative paths and SHA-256.
Copy the envelope **with its evidence folder**. Action verifies the full paper
against the screening hash and reads the selected artifact by hash. Synthesized
screening quotes remain a limited recommendation view and cannot authorize writes.

Export a retained screening decision without rerunning agents:

```sh
python run_maintenance.py --screening-dir /path/to/screening/run \
  export-handoff DOI_OR_PAPER_ID --inbox /path/to/prepared/inbox \
  --artifact-root /path/to/acquisition/root --output /path/to/new/bundle
```

The artifact root contains the acquisition manifest's `file` paths. Missing bytes
become unresolved tasks; previews never substitute for a dataset. Export requires
verified full text, preserves record identity, and refuses existing destinations.
Ready/demo policy still applies.

Run the full workflow against that bundle:

```sh
python run_maintenance.py --screening-dir /path/to/new/bundle \
  run-screened DOI_OR_PAPER_ID --interactive
```

For verified table sources, Qwen returns a narrow `TableDecision`: selected
source index, study namespace, five semantic field interpretations, raw time unit
and event, with source quotes. Code supplies the artifact hash and verified
ID/time/measurement mappings, assembles `extraction_plan`, then materializes all
rows and before/after operations. The public saved proposal format is unchanged. For a long table with
`id,hours,load`, the resulting assembled plan has this shape. Substitute the actual hash and exact
quotes from the actual handoff; these values describe only an illustrative study.

```json
{
  "artifact_sha256": "<selected artifact SHA-256>",
  "study_id": "Test2026",
  "time_unit": "hours",
  "time_anchor": "infection",
  "time_quote": "Viral load in copies/mL was sampled in hours since infection.",
  "fields": {
    "IndivID": {"column": "id"},
    "TimeDays": {"column": "hours"},
    "BiomarkerQuantity": {"column": "load"},
    "Pathogen": {"value": "Influenza", "quote": "Study Test2026 measured Influenza in Ferret nasal swabs using RT-PCR."},
    "IndivSpecies": {"value": "Ferret", "quote": "Study Test2026 measured Influenza in Ferret nasal swabs using RT-PCR."},
    "SampleSource": {"value": "nasal", "quote": "Study Test2026 measured Influenza in Ferret nasal swabs using RT-PCR."},
    "AssayType": {"value": "RT-PCR", "quote": "Study Test2026 measured Influenza in Ferret nasal swabs using RT-PCR."},
    "Biomarker": {"value": "Viral load", "quote": "Viral load in copies/mL was sampled in hours since infection."},
    "Units": {"value": "copies/mL", "quote": "Viral load in copies/mL was sampled in hours since infection."}
  }
}
```

Supported: complete UTF-8 CSV/TSV tables and exact named XLSX sheets; long layouts
or wide layouts with **every individual column mapped**; declared header rows;
source-backed day/hour/minute/second/week conversion; documented affine numeric
conversions; and explicit boolean category mappings. DOI comes from screening.
StudyID is an explicit namespace. Global individual/sample IDs are derived;
source infection IDs and established counters are retained.

The shared `ingestion_policy` defines measurement identity and new-value rules.
New booleans are `true`, `false` or blank (unknown). Historical `Detected` and
`Unspecified` are not coerced. Missing measurement tokens are counted in the
report. Malformed rows, formula cells, ambiguous/duplicate measurements, missing
essentials and unsupported values block automatic application. Every populated
cell retains a source row/column/raw value or an explicit derivation.

Independent verification checks source meaning, mappings, transformations and
bounded provenance samples. Deterministic checks cover every selected cell. The
human reviews the **complete saved diff**, exact KB hash and extraction report.
Automatic revision resolves each extracted observation to exactly one existing
measurement. Quote-only or row-scoped model edits remain manual. Light mode is
recommendation-only, even when its recommendation is approved.

Unsupported: implicit joins, figures/PDF table extraction, qualitative nonnumeric
quantities, ambiguous source interpretations, automatic identity migrations,
retirement and schema changes. These remain manual tasks. Model agreement is not
scientific validation; assay/column correspondence needs informed human review.

### Application receipts and recovery

Before writing, action rechecks the approved target, source, screening-record and
schema hashes under an advisory lock. The immutable journal is stored alongside
the target at `.<csv-name>.applications/APP_ID/`: `manifest.json`, `before.csv`,
`after.csv`, and final `receipt.json`. Central index/inspection refreshes before
receipt completion. Replays do not insert observations twice. A pending journal
blocks another writer until resolved.

```sh
python run_maintenance.py recover-application APP_ID
```

Recovery uses the prior approved journal and requires the KB to match its before
or after snapshot. Unexpected external edits require reconciliation. Successful
writes remain recorded if screening status write-back fails; recovery also retries
that status update. This is local application recovery, not distributed locking
or automated dataset publication.

### Empty and populated regression targets

The active CSV stays empty until an actual approved application. Empty-target
tests use private targets. Populated-data regressions require a populated
`OPKC_KB_PATH`; with the empty default they skip rather than assume rows exist.
To exercise them against the preserved backup, from `action/`:

```sh
OPKC_KB_PATH="$(pwd)/../KB/backups/opkc-before-empty-20261121T192727773950Z.csv" \
  python -m pytest -q
```

Those tests read the backup and edit isolated copies. No live model, retrieval
request or active-KB insertion is part of the regression suite.


### Qwen planning and repair

The five essential model decisions use the shared vocabulary: `Pathogen`,
`IndivSpecies`, `AssayType`, `Biomarker`, `Units`. When source-backed vocabulary
options exist, the structured schema requires evidence indices and Python copies
the original quotes and canonical values. A specimen decision is also required
when specimen evidence exists. Categorical metadata columns are constrained by
the shared header vocabulary; numeric measurement cells cannot supply metadata.
Unsupported interpretations remain manual recommendations or unresolved tasks.

Each source interpretation has a stable `source_mapping_id` covering its hash,
sheet, header and column roles. Different measurements in one file stay distinct;
duplicate URLs retain their provenance without creating ambiguous selections.
Code reuses the actual target's namespace for an existing DOI, or supplies a
collision-checked `opkc_<DOI digest>` namespace for a new paper. DOI and global IDs
remain code-owned. A complete verified source with an empty target goes directly
to the semantic decision; exploratory tools remain available for other inputs.
The output schema distinguishes recruitment/revision decisions from manual actions,
so recruitment cannot succeed by returning an empty or null plan.

The proposer receives the previous decision/plan, exact field errors and the latest
explorer answer marked as unverified notes. Independent mapping errors are reported
together, including available headers and metadata ownership. Validation and
verification repairs reuse existing evidence directly; repeated invalid or already
rejected semantic plans stop instead of requesting the same decision again.
Long papers use bounded exact excerpts and explicit time-axis evidence options;
the complete hashed paper is retained for search and validation. Participant-ID
annotation cleanup requires an original source explanation, preserves raw IDs in
cell provenance and blocks identifier collisions. Missing new evidence remains an
unresolved task. Tool budgets count model-request
rounds, including parallel tool batches, and avoid an unused extra exploration call.

The verifier receives the actual target count, DOI/study coverage samples, canonical
field definitions, candidate row operations and provenance. Recruitment does not
require existing rows/old values; revisions do. Coverage is a bounded actual-target
inspection, not a claim that every source measurement is already represented.

Extraction reports identify the selected mapping, unselected mappings, unmapped
columns and coverage follow-up tasks. They never claim whole-study completeness.
Missing quantities are skipped and counted. Identical projected canonical rows
are collapsed under the shared ingestion policy with all contributing source-row
references retained; conflicting measurements and duplicates against the existing
KB still block admission. Censoring remains unknown unless explicitly evidenced.

See the [local Ollama report](../docs/ollama-action-smoke.md) for the original failure
and the corrected live runs, including the
[Ke2022 real-paper evaluation](../docs/evaluations/opkc-v3-ke2022-2026-11-21/README.md).
All evaluations stop before approval. Figure extraction remains unsupported.

### Source interpretation and recovery

Current screened decisions reuse the shared source contract in
`../KB/opkc/interpretation.py`, including cohort/publication lineage, scoped
semantic evidence, specimen, raw units/scale and time basis. The table profile
includes quantity ranges and identity conflicts. Vocabulary matches are candidates;
supported new constants remain possible. Evidence choices cannot cross source
mappings, and optional metadata cannot replace code-owned bindings.
Automatic optional enrichment is limited to recognized source columns and bindings
already supported by a ready screening contract. Unknown paper-level enrichment
is outside the core measurement decision; it remains review work. This prevents
invented sample identities, detection limits and assay metadata from blocking
otherwise supported measurements.

One invocation handles one measurement mapping. Resume a retained coverage task
with `run-screened --source-mapping-id MAPPING_ID` alongside the usual screening
directory/key arguments. Failed interpretations save structured recovery tasks.
Figure-only or unavailable-table handoffs save pending work without model calls.

Long tables support explicitly evidenced log10/affine conversion and ISO-date
alignment; date fallback must be declared. Raw cells, transforms and source hashes
remain in provenance. Unresolved infection/sample identity, mixed specimens,
cross-publication lineage and unsupported wide transforms block automatic rows.
Legacy SDK plans remain compatible and are marked `legacy_unscoped` in reports;
current bound model decisions compile the source contract before extraction.
