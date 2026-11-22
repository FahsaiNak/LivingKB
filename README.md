# LivingKB

LivingKB prepares scientific papers, screens their evidence against OPKC, and
recommends changes to a curated knowledge base. People review uncertain screening
decisions and proposed KB changes.

**Current branch: `opkc_rec`.** Retrieval and screening are connected through the
screening desk. The independent `action/` agent is invoked separately against the
screening output. All stages share one OPKC field contract. Source-backed extraction plans can
materialize complete CSV/TSV/XLSX tables into canonical rows. Independent
verification and human approval of an exact diff precede recruitment insertion or
source-backed revision. Monitor and release automation remain future work.

The active `KB/opkc/opkc.csv` was deliberately reset to **zero data rows**, keeping
all 41 headers. The original 89,721 rows are retained in
[`KB/backups/`](KB/backups/), outside the active index and decision inputs.

The [workflow audit](docs/unified-workflow-audit.md) documents confirmed integration
bugs, missing capabilities, and a prioritized implementation order. The diagram
below describes the current stage wiring and its manual boundaries, rather than
claiming an unattended end-to-end pipeline.

## Current unified workflow

```mermaid
flowchart TB
    Input["One paper: DOI or publisher URL"] --> Prepare

    subgraph Retrieval["retrieval/ — reusable capabilities"]
        Prepare["Resolve version, retrieve full text,<br/>convert and validate metadata + content hash"]
        Inbox[("Prepared inbox:<br/>papers.json, paper.md, metadata, source files")]
        Acquire["Discover paper-linked repositories and supplements;<br/>download bounded original files; retain hashes"]
        Artifacts[("Acquisition manifest + retained artifacts")]
        Prepare -->|delivered| Inbox
        Acquire --> Artifacts
    end

    Prepare -->|full text unavailable| PDF["Durable request for human-supplied PDF"]
    PDF -->|submit and validate| Prepare

    subgraph Screening["screening/ — desk + screening graph"]
        Plan["Router selects model tier; Planner assigns work"]
        Owners["Reader: scope, study design, fields<br/>Locator: data existence and access<br/>Librarian: coverage against configured KB index"]
        Inspect["Inspect selected tables or figures;<br/>resolve provenance and field evidence"]
        Sources["Reader + Critic: source/cohort contract,<br/>specimen, raw units/scale, time basis and lineage"]
        Check["Deterministic verification and label derivation;<br/>Critic challenge and owner defense when needed"]
        Gate{"Supported decision?"}
        Pending["Pending recovery or curator review;<br/>DE-NEA also queues a data-request task"]
        Record[("Desk NNN.json envelope + summary.json<br/>screening record, field mappings, acquisition report,<br/>portable hashed paper + selected artifact bundle")]
        Plan --> Owners --> Inspect --> Sources --> Check --> Gate
        Check -->|targeted recovery; bounded retries| Plan
        Gate -->|resolved| Record
        Gate -->|unresolved| Pending --> Record
    end

    Inbox --> Plan
    Owners -->|Locator calls lazily; cached per paper| Acquire
    Artifacts --> Inspect
    Index[("Explicit target-KB index snapshot")] --> Owners
    Record --> Invoke["Manual handoff: invoke action CLI"]

    subgraph Action["action/ — full recommendation graph"]
        Intake["Validate screened record and readiness;<br/>verify portable full-text/artifact hashes"]
        Explore["Use code-inspected KB/schema/source facts;<br/>optional tools for unresolved evidence"]
        Propose["Qwen: narrow semantic decision or manual recommendation;<br/>code assembles KBChangeProposal + extraction plan"]
        Extract["Read the complete selected CSV/TSV/XLSX table;<br/>canonical rows, IDs, conversions and cell provenance"]
        Validate["Validate headers, essentials, types and measurement identity;<br/>resolve per-row before/after diff against one KB hash"]
        Verify["Separate LLM verification call"]
        Review{"Human approves?"}
        Save["Save approved proposal"]
        Apply["Source-backed RECRUIT / REVISE:<br/>lock, recheck hashes, journal, replace CSV,<br/>refresh index and save receipt"]
        Manual["Unbound recommendations / RETIRE / SCHEMA_GAP:<br/>manual handling; no automatic write"]
        NoChange["Verified no_action without warnings:<br/>save no-change result"]
        Stop["Rejected or retry budget exhausted:<br/>stop without applying"]
        Status[("Action outcome in paper_status_index.json;<br/>SQLite checkpoint; saved proposal where applicable")]
        Work["Queue digitization / missing bytes;<br/>retain source mapping and recovery task"]
        Intake -->|figure-only or no retained table| Work --> Status
        Intake --> Explore --> Propose
        Intake -->|complete verified source + empty target| Propose
        Propose -->|source-backed extraction plan| Extract --> Validate
        Propose -->|manual recommendation or no_action| Validate
        Validate -->|valid| Verify
        Validate -->|field-specific repair; up to 3 attempts; stop repeats| Propose
        Validate -->|invalid; attempts exhausted| Stop
        Verify -->|specific repair; attempts remain; stop repeats| Propose
        Verify -->|clean no_action| NoChange --> Status
        Verify -->|change or warnings| Review
        Review -->|yes| Save
        Review -->|no| Stop --> Status
        Verify -->|attempts exhausted| Stop
        Save -->|exact approved row diff| Apply --> Status
        Save -->|unsupported automatic action| Manual --> Status
        Save -->|no_action with reviewed warnings| NoChange
    end

    Invoke --> Intake
    KB[("Configured OPKC CSV")] --> Explore
    Apply --> KB
    Shared[("KB/opkc/schema.json<br/>41 canonical columns + field vocabulary")] --> Inspect
    Shared --> Explore
    Shared --> Extract
    KB -->|refresh derived coverage after central writes| Index
    KB -. "Future publication" .-> Future["Reviewed release, changelog and rollback tooling"]
```

Screening eligibility and extraction readiness are separate. A DE paper can still
need cohort, identity or measurement mapping work. Record version 1.7 carries a
source-scoped interpretation contract defined in `KB/opkc/interpretation.py`:
current cohort and publication lineage, evidence ownership, specimen, assay, raw
units/scale, and time unit/reference event. Reader/Critic agreement is retained;
action reuses it and resolves missing information for one selected mapping.
The shared measurement CSV still has the same 41 columns.

Action rejects known scientific contradictions before materializing rows, including
copies labelled Ct, background evidence used for a current cohort, incompatible
specimen/assay claims and a peak-relative column assigned a first-positive origin.
Explicit log10, affine and ISO-date alignment operations retain raw-cell provenance;
unknown identities and cross-publication lineage require review. Figure-only inputs
queue digitization without model calls. Coverage tasks retain mapping IDs and can
be resumed with `run-screened --source-mapping-id`; they do not imply that the
entire study was extracted. Exact quotations and these checks improve traceability
but do not establish universal semantic correctness; human approval remains required.

The [source-aware evaluation](docs/evaluations/source-aware-action-2026-11-21/README.md)
separates deterministic reference alignment from autonomous Qwen reliability and
records the remaining planning failures.

The acquisition call is **inside screening when data tools are first needed**;
the desk also records its result afterward. `PaperDataTools.acquire()` caches the
result for that paper, so these calls do not inherently mean a second download.
An optional literature-discovery agent exists in `retrieval/run.py --mode
literature`; it is not an extra mandatory step for a known DOI.

## Follow one OPKC paper

The retained example is Ke et al., *Daily longitudinal sampling of SARS-CoV-2
infection reveals substantial heterogeneity in infectiousness*, DOI
`10.1038/s41564-022-01105-z`.

This walkthrough combines the current code with retained screening output and
read-only inspection of the original populated KB, before its deliberate reset. It is **not a newly executed live model
run**, a scientific revalidation of the paper, or a claim that its rows were
extracted by `action/`.

| Stage | What happens to this paper | Artifact or boundary |
| --- | --- | --- |
| Input and preparation | The desk receives the DOI. Retrieval resolves supported version relationships, reuses a validated cached paper or retrieves/converts a full-text source. Missing full text becomes a human PDF request. | The paper ID is `10_1038_s41564_022_01105_z`; prepared text and metadata live in the chosen inbox. |
| Data acquisition | Locator tools discover and download paper-linked data. A retained snapshot reports 78 data-candidate artifacts and 79 total source artifacts. Counts describe acquisition, not verified OPKC rows. | Hashed artifacts and the acquisition report. A selected worksheet is `data_samples`, with `Ind`, `Time`, and `Saliva_Ct` mapped as individual, time, and measurement columns. |
| Screening | Reader, Locator and Librarian establish facts; source inspection, provenance, reconciliation and source review feed deterministic rules and Critic review. | The retained local desk result is screening-record version `1.6`, label `DE`, with all nine essential fields present. Its KB coverage is **creation mode: not assessed**, because no target index was supplied. |
| Handoff | The desk writes the record, preparation and acquisition report to `NNN.json`; action is started separately. | New desk runs emit portable hashed evidence. Historical JSON needs an export using the original inbox/artifacts; JSON alone is insufficient. |
| Recommendation | Action must inspect the actual configured CSV rather than treating creation-mode `DE` as proof of novelty. | The original populated snapshot contained **2,802 `Ke2022` rows** for this DOI; the active target is now empty. Coverage is determined from the actual target, not that backup or the old creation-mode label. |
| Decision | Check whether the selected measurements are already represented and whether the paper establishes a correction or additional data. | `no_action` is appropriate if coverage and values are already correct; `revise` requires a supported old/new difference. Source-backed table extraction is supported; ambiguous mappings, unsupported joins and figure digitization remain explicit unresolved work. |
| KB update | A supported extraction plan produces exact row operations, with source-cell provenance, for independent verification and human review. | Approved recruitment/revision can execute through the journaled writer. This retained example was not re-extracted: its source paths are historical, and assay/column correspondence still needs checking. |

The committed historical screening input for this paper is
[action/tests/fixtures/screening_outputs/000.json](action/tests/fixtures/screening_outputs/000.json),
a historical screening-record `1.4` snapshot. A locally retained
`desk/runs/opkc_v3/000.json` contains the `1.6` result described above;
run outputs are ignored by Git and may be absent in another checkout. Historical
records retain their original vocabulary version; sharing a schema does not
retroactively re-screen them.

## Shared desk

Papers move through [`desk/`](desk/README.md) at the repository root: `queue/` holds one
JSON per paper to screen, `inbox/` the prepared papers, `upload/` curator PDFs and
`runs/` screening results. Every stage defaults to these folders. Git tracks the
queue and paper metadata only; PDFs, full text, data and runs stay on disk.

## Shared KB location

```text
KB/opkc/
├── README.md
├── schema.json
├── opkc.csv
├── kb_index.csv
├── inspection/summary.json
└── store.py
```

All three runtime agents default to this target. `opkc.csv` is authoritative;
`kb_index.csv` and `inspection/summary.json` are derived, with source/schema/index
hashes and generation time. Refresh explicitly from any directory with
`python /absolute/path/to/LivingKB/KB/opkc/store.py`. Default reads also check
freshness, and an approved central CSV revision refreshes derived files. The
inspection report surfaces missing values and type conflicts without silently
changing historical data. It is an inspection, not a scientific certification.

Explicit custom KB/index/schema overrides remain available. A custom action CSV
has no implicit central or frozen-reference coverage; supply an appropriate
`OPKC_CORPUS_DIR` if needed. Frozen retrieval/screening evaluation fixtures remain
separate. Scratch demos copy source data and the schema without writing to this KB.

## One shared OPKC field contract

[KB/opkc/schema.json](KB/opkc/schema.json) defines the **41 canonical KB
columns**, types, tiers, field meanings, and the essential fields' evidence and
derivation guidance. Screening and action load this file by default.

Screening checks these nine essential fields:
`Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`,
`DOI`, `IndivID`, and `IndivSpecies`. It establishes whether extraction is
supported; it does not materialize every measurement row.

`IndivID` retains a study-local source identifier. Recruitment-proposal code derives
`GlobalIndivID = StudyID + "_" + IndivID` when both components are supplied and
rejects a conflicting global ID. `StudyID` is encouraged at screening but needed
to namespace recruited individuals. `GlobalInfectionID` is a counter within an
individual, not a sufficient infection key on its own. Existing CSV headers and
values were preserved during schema alignment.

Action's `get_opkc_schema()` returns a compact overview;
`get_opkc_schema(fields=["IndivID", "TimeDays"])` returns the full shared guidance
for those fields. Legacy human-readable proposal names are accepted as inputs;
canonical names are emitted. Vocabulary aliases are search hints, not observed
data. Explicit `OPKC_SCHEMA_PATH` / demo `--schema` overrides can select a custom
contract for action and should be recorded as a deliberate configuration change.

Paper metadata, screening records and change proposals still have separate
message contracts: they describe different stage outputs. They do **not** all
use one generic envelope or share one schema-version number.

## Inputs, outputs and ownership

| Component | Reads | Writes | Implementation |
| --- | --- | --- | --- |
| Retrieval preparation/acquisition | DOI/URL, inbox, public sources and HTTP cache | Validated paper text/metadata/source files, data artifacts and acquisition reports | [retrieval/tool.py](retrieval/tool.py), [preparation.py](retrieval/core/preparation.py), [data_graph.py](retrieval/data_graph.py) |
| Screening desk and graph | Prepared inbox, acquired previews, shared contract, optional declared KB index | `NNN.json`, `summary.json`, `run_configuration.json`, task/report files; embedded screening record | [run_desk.py](screening/run_desk.py), [desk_graph.py](screening/desk_graph.py), [screener_graph.py](screening/screener_graph.py) |
| Action, full mode | Screening envelope, available paper text or reconstructed evidence, shared target CSV, shared contract and derived target-KB index | Extraction reports, candidate row diffs, checkpoints, approved source-backed insertions/revisions and receipts | [run_maintenance.py](action/run_maintenance.py), [maintain_graph.py](action/maintain_graph.py), [database.py](action/agent/database.py) |
| Human | Full-text requests, screening questions and proposed KB diffs | Supplied PDFs, curator decisions and action approvals/rejections | Retrieval submission tools; screening `--interactive`; action approval/resume commands |
| Monitor/release | Future source watches and approved changes | Future refreshed indexes, release artifacts, changelog and provenance bundle | Not implemented |

The screening index uses paper-level keys such as `study_id` and `doi`; the KB
uses measurement-level `StudyID` and `DOI`. A derived index is a different data
product from the 41-column measurement schema. The shared [refresh utility](KB/opkc/store.py) builds that index and the
inspection report from the authoritative CSV, recording content hashes. Default
runtime consumers refresh stale derived files, and central CSV revisions refresh
them after application.

## Running one paper through the available entry points

Install the dependencies for the stages used; screening invokes retrieval with
its own Python interpreter, so that environment needs both stages' dependencies.
Full action requires [action/requirements-dev.txt](action/requirements-dev.txt).
Configure the required model backends as described in the stage READMEs.

From the repository root, create a label-free desk:

```sh
python - <<'PY'
import json
from pathlib import Path
Path("outputs").mkdir(exist_ok=True)
Path("outputs/one-opkc-paper.json").write_text(json.dumps({"papers": [
    {"doi": "10.1038/s41564-022-01105-z"}
]}, indent=2))
PY

python screening/run_desk.py \
  --desk outputs/one-opkc-paper.json \
  --inbox outputs/one-opkc/inbox \
  --output outputs/one-opkc/screening
```

By default, screening uses `KB/opkc/kb_index.csv`. Use `--creation` for
deliberate creation mode: screening then skips KB coverage checks and cannot
produce `DAI`. `--creation` and `--kb-index` are mutually exclusive. `--prepare-only` prepares the paper
without running screening models. `--interactive` answers screening questions;
without it unresolved decisions remain pending. `--resume` preserves pending
results too; it is not currently a durable curator-resume command.

Inspect screening results and resolve pending tasks before invoking action.
Action validates supported screening-record versions `1.0`–`1.7` against the
published message schema. DOI, paper/record ID, filename, absolute path and
standalone JSON inputs share the same readiness checks. Pending review/recovery,
unresolved final labels and explicit negative handoff readiness are rejected.
Processed records cannot be reopened by switching to a filename. Demo review
labels still require explicit `--allow-demo` on `run-screened`.
Run from `action/`, using the full graph:

```sh
cd action
python run_maintenance.py \
  --screening-dir ../outputs/one-opkc/screening queue

python run_maintenance.py \
  --screening-dir ../outputs/one-opkc/screening \
  run-screened 10.1038/s41564-022-01105-z --interactive
```

Without `--interactive`, a full action run pauses at human review and prints a
checkpoint thread ID. Resume from the same action directory, with the same KB,
model and checkpoint configuration, using `python run_maintenance.py approve
THREAD_ID` or `reject THREAD_ID`. The SQLite state survives process restarts.

`run_demo.py --mode mock` uses scripted models and scratch copies. Light mode
skips tool exploration and independent verification. It now produces recommendations
only: approval defaults to pending, and no light-mode mutation is applied. Use the
full source-backed workflow for actual KB changes.

## Current action outcomes

| Proposed action / outcome | Human gate in full mode | Current result |
| --- | --- | --- |
| `revise` | Required after validation and verifier approval | A source-backed extraction plan resolves independent row changes; the writer checks the approved KB/source/schema hashes. Quote-only edits remain manual. |
| `recruit` | Required | Inserts complete extracted canonical rows after validation and exact diff approval. Incomplete or unbound recommendations remain manual. |
| `retire` | Required | Saves a manual proposal; retirement policy/application missing. |
| `schema_gap` | Required | Saves a manual proposal; schema change is not applied. |
| `no_action`, no deterministic warnings | No additional human approval after verifier approval | Saves a no-change result. |
| `no_action` with warnings | Required | Saves a reviewed no-change result. |
| Rejected / exhausted retries | No application | Saves the decision/failure and ends without applying. |

Index outcomes include `kb_review_pending`, `kb_updated`, `kb_proposal_approved`,
`kb_proposal_rejected`, `kb_no_change`, and `kb_agent_failed`. These describe the
action run; a saved approved manual proposal is not an applied KB update.

## Gaps and next work

The [detailed audit](docs/unified-workflow-audit.md) prioritizes the findings and
links them to code. **F01–F03 are fixed:** intake checks are shared across input
forms, paper tools receive injected graph state, and status writes preserve the
complete canonical queue. Source re-screening invalidates old action overlays,
and partial indexes are reconstructed from current envelopes. Conflicting status
aliases are blocked rather than silently reopening processed work.

Portable handoffs, complete selected-table extraction, source-cell provenance,
per-row diffs and approved recruitment now work for CSV/TSV/named XLSX sheets.
The writer records before/after snapshots and immutable receipts; interrupted
applications can be replayed without duplicate rows.

Remaining work includes durable screening review/recovery, joins and figure
digitization, qualitative/censored-value interpretation, cross-publication lineage,
identifier/schema migrations, retirement, release/rollback automation and held-out
scientific evaluation. Default KB/index/reference storage is centralized.
See the [ingestion instructions](action/README.md#source-backed-table-ingestion)
for supported scope, export and recovery commands.


Keep the distinct responsibilities: retrieval acquires artifacts; screening
establishes eligibility, source meaning and extraction feasibility; action maps
supported observations to row-level changes; a person approves a concrete diff.
Reuse evidence and artifacts between stages rather than asking every agent to
rediscover the same paper or dataset. Preserve independent checks of scientific
interpretation and KB mutations.

## Repository and scope

- [retrieval/README.md](retrieval/README.md): preparation, data acquisition and optional literature discovery.
- [screening/README.md](screening/README.md): screening desk, model roles, evidence and labels.
- [action/README.md](action/README.md): independent copy of `maintenance/` from `origin/recommender_inputs`, adapted on `opkc_rec`.
- [KB/opkc/README.md](KB/opkc/README.md): authoritative KB, schema, derived index and inspection results.
- [docs/unified-workflow-audit.md](docs/unified-workflow-audit.md): findings, evidence and implementation order.

The original `maintenance/` agent on its source branch is unchanged. Raw downloads,
run outputs, caches and local credentials remain outside Git. Unit-test success
and scripted graph execution do not establish scientific agreement with expert
OPKC judgments. Grow, refresh, deepen and verify remain the longer-term
maintenance goals; this branch implements parts of that lifecycle.

## License

MIT. See [LICENSE](LICENSE).
