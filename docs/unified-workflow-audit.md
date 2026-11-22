# Unified OPKC workflow audit

Reviewed on 2026-11-21 against the `opkc_rec` working tree, including the new
`action/` copy and shared field contract. The [root README](../README.md) contains
the current workflow diagram, entry points and a one-paper walkthrough.

## Scope and evidence

The trace follows preparation, acquisition, screening, action intake, recommendation,
verification, approval, CSV application and status write-back. It also examines
the separate literature and light-mode paths where they change the guarantees.

Example: Ke et al., DOI `10.1038/s41564-022-01105-z`. The committed
[historical input](../action/tests/fixtures/screening_outputs/000.json) is record
version `1.4`. The local ignored `desk/runs/opkc_v3/000.json` is version
`1.6`, label `DE`, creation-mode KB coverage, and nine established essential
fields. The original populated snapshot had 2,802 `Ke2022` rows for this DOI. The active
CSV was subsequently reset to zero rows at the curator's request; those historical
counts now describe the preserved backup, not the active target. This combination
shows why a screening inclusion label is not sufficient evidence for recruitment
against a particular KB.

Checks used source inspection, existing tests from the preceding shared-schema
implementation, and small offline runtime probes. No fresh live retrieval/model
run or real KB edit was performed. Historical model assessments are observations
about a retained run, not independent scientific confirmation.

## Central-storage follow-up

The approved centralization now puts the authoritative CSV, schema, derived paper
index and inspection summary under `KB/opkc/`. Default retrieval, screening and
action reads use that target, with content-hash freshness checks. Central revisions
refresh derived metadata. Screening creation mode is explicit (`--creation`), and
custom action CSVs do not inherit central or frozen-reference coverage. `IN_KB`
means rows exist, not complete source coverage. This addresses F08's default
storage/reference conflict and F15's missing index refresh for the central target.
The original findings below remain an audit record; portable handoffs, complete
coverage lineage, extraction, approval receipts and transaction/release work remain.

## F01–F03 remediation

Implemented on this branch after the original probes:

- **F01 fixed:** all input forms use the same readiness gate and published
  screening message validation for explicitly supported versions `1.0`–`1.6`.
  Modern pending/final-label/recovery fields and explicit handoff denial are
  honored. Stored metadata cannot approve a blocked source. Standalone JSON does
  not catch intake errors and retry them as paper text. Demo opt-in is preserved.
- **F02 fixed:** the four paper-dependent tools use `InjectedState`; graph state
  reaches the actual threaded ToolNode and concurrent papers stay isolated. The
  old `paper_context.py` module was removed. State is hidden from model tool schemas.
- **F03 fixed:** current envelopes are merged with same-record status overlays,
  then writes persist the complete canonical inventory. Partial indexes and new
  files are recovered; filename/ID aliases resolve to the same key. Re-screening
  resets obsolete action/checkpoint state and stale writes are refused. Conflicting
  legacy statuses are blocked. Index writes still assume sequential writers (F14).

The original observations below are retained as history, with regression tests in
[test_handoff_guards.py](../action/tests/test_handoff_guards.py),
[test_tool_state.py](../action/tests/test_tool_state.py), and the full graph tests.
These changes do not fix F04's evidence semantics, F07's full-text resolution,
F09's durable screening review, or the extraction/application work.

Verification: all **227 action tests passed**, including the screening mock-output
variants, compiled ToolNode execution and concurrent paper isolation. The other
stage checks passed: **286 screening, 194 retrieval and 5 central-store tests**.
At that F01–F03 checkpoint the authoritative CSV was byte-identical to the source
branch. It was later deliberately reset to a header-only target; the original
bytes remain in `KB/backups/`. Current CSV/schema/index hashes match inspection. These checks use mocked
model responses; they do not establish live-model extraction quality.

## Supported ingestion follow-up

The approved next sequence now implements one supported paper-to-application path:
portable source bytes → complete table extraction → canonical rows and provenance →
independent interpretation check → exact human-reviewed diff → journaled writer.
No additional recommender/screening agent was introduced. The active KB remains
empty during validation; all test applications use private targets.

| Finding | Current status and scope |
| --- | --- |
| F07 | New desk runs export hashed relative paper/artifact bundles; an `export-handoff` command reuses historical ready decisions with their original inbox/artifacts. Full text is hash checked on every input path. Synthesized quotes cannot authorize writes. Missing originals remain explicit tasks. |
| F10 | Complete selected CSV/TSV/XLSX tables can be extracted in long or exhaustive wide layouts. Exact sheets/header rows, source mappings, missing counts, time/affine conversions and per-cell provenance are supported. Joins, figure/PDF extraction and qualitative quantities remain unsupported. |
| F05, F12 | Canonical measurement identity includes sample/biomarker/assay distinctions. Duplicate/ambiguous observations, nonunique revision targets and overlapping cells block application. Proposals can represent independent row revisions; source-backed operations carry their own before/after rows. |
| F06, F13 | Shared schema 2.1.0 records ingestion policy 1: explicit study namespace, preserved local IDs, derived global individual/sample IDs, infection counters, documented time anchors and true/false/blank new booleans. Historical value migration, cross-publication/cohort linking and identifier migrations remain manual. |
| F04 | Guidance calls and invented quote suffixes are rejected. Automatic values come from extracted cells or source-backed constants/derivations, with full provenance. Quote-only recommendations remain manual. Deterministic binding does not prove scientific interpretation; independent verification and human review remain required. |
| F11 | Approved source-backed recruitment now inserts into a canonical header-only target; source-backed revisions also execute. Unbound recommendations, retirement and schema changes remain manual. Missing-file initialization is not automated. |
| F14 | Application writers use an advisory lock, exact approved KB/source/record/schema hashes, immutable journal and before/after snapshots, receipts and idempotent recovery. Pending journals block subsequent writes. CSV, derived metadata and screening status are recovered through that lifecycle; external editors must coordinate. Unexpected external states still need reconciliation. |
| F16 | Light mode defaults to a pending recommendation and never applies mutations, even when a recommendation is approved. Actual changes use the full source-backed workflow. |
| F15, F17, F21 | Candidate/pending/approved/rejected/failed artifacts have per-attempt IDs; application receipts persist separately. Duplicate production entry points now wrap the same graph/CLI. Empty-target, evidence, concurrency and crash-boundary regressions were added. Release tooling, fixture simplification and held-out scientific evaluation remain open. |

Review found and regression tests now block three additional failure modes:
missing source-column metadata accepting identity/time constants; wide plans
omitting individuals; and malformed target headers dropping extracted columns.

The retained Ke2022 example was **not** newly ingested. Its historical source paths
are unavailable in this checkout, and its assay/column correspondence needs expert
checking. The end-to-end ingestion/revision checks use complete synthetic table
fixtures and scripted models; they do not establish real-model scientific accuracy.

Verification of this follow-up: **290 action, 287 screening, 194 retrieval and 5
shared-store tests passed (776 total)**. Action's populated-data tests used the
explicit preserved backup; tests that mutate data use private targets. With the
empty default, action reports **243 passed / 47 populated-data tests skipped**;
those 47 all pass in the populated run. The active CSV/index still contain zero
rows, inspection hashes match, and the original populated backup is unchanged.
The compatibility CLI works from a different directory; Python syntax, local
Markdown links and whitespace checks pass. Changes remain uncommitted.

## Live local-model check and planning fixes

The [Ollama report](ollama-action-smoke.md) retains the baseline failure and
follow-up results. Originally, actual qwen3:8b responses repeated an invalid plan
three times (14 calls / 106.44 s); deterministic checks prevented every write.
The fixes prefill verified facts, use a required narrow semantic decision, align
prompts/schema, supply precise field errors and previous context, stop repeated
rejections and make verification action-specific with actual target coverage.

Two local synthetic sources now each yield four valid row operations and verifier
approval in two calls, stopping at human review (35.55 s and 33.57 s). Hours/days
and weeks/days conversions and source quantities were independently checked.
The active and temporary KBs remain empty. This addresses the observed planning,
context and redundant-retry failures within F19–F21; it does not close real-paper
scientific evaluation, large-context management or vision extraction.

Current action regressions: **307 passed** against the explicit populated backup
with isolated write targets; empty-default run: **260 passed / 47 populated-data
checks skipped**, all covered by the populated run. Shared data/schema/index and
other agent implementations were not changed by this planning follow-up.

## Confirmed runtime findings

| ID | Priority | Observation reproduced in an isolated check | Consequence and smallest useful correction |
| --- | --- | --- | --- |
| F01 (fixed) | P1 | A record changed to envelope `pending_review`, label `NA`, and unresolved curator review is rejected by `list_ready`, but accepted by `load_intake(folder, "blocked.json")`. | All input forms must pass the same readiness predicate after loading. Gate on resolved final label, pending recovery/review, acquisition readiness where relevant, and schema validation. Filename convenience must not bypass policy. |
| F02 (fixed) | P1 | `get_field_evidence` returns Units evidence when called directly after `set_paper`. Through a compiled graph containing the actual `ToolNode`, it returns `no necessary_evidence`; `search_paper` returns `no paper loaded`. | `threading.local()` context is not present in tool executor threads. Inject paper/record through graph state or runtime-bound tool arguments. Test tools through the graph, not only direct `.invoke()`. |
| F03 (fixed) | P1 | With two screening envelopes and no status index, `load_index` returns two papers. After the first `mark_status`, it returns only one. | Seed the complete index or merge scans with status overlays. The first action write currently creates a one-entry authoritative index and hides other work. Preserve all readiness metadata and stable DOI keys. |
| F04 | P1 | `valid_tool_ids` accepts an error-free `schema_vocabulary` call as evidence. `quote_in_paper` accepts a real long prefix followed by an invented suffix. | Field vocabulary is guidance, not source observation. Reuse screening's evidence eligibility rules, bind evidence to source/field/value, and make prefix matching an explicit degraded mode rather than treating it as exact quotation. |
| F05 | P1 | 13,827 rows in the copied 89,721-row KB share the tuple `StudyID`, `GlobalIndivID`, `TimeDays`, `InfectionID`, `SampleSource`. This is a collision count, not a count of proven duplicate observations. | The current tool-generated target fields do not uniquely identify every measurement. Add sample/biomarker/assay distinctions or an immutable row ID, and require exact row cardinality for cell-level revisions. |
| F06 | P2 | Existing `BelowLOD` values are `Unspecified` (77,891) and `Detected` (11,830), while the shared contract declares boolean and action's boolean validator rejects `Detected`. | Field-name alignment did not normalize historical values. Define a documented censoring vocabulary and an explicit migration; `Unspecified` must not silently become false. Keep the original source value/provenance. |

The source of these observations is linked in the findings below. The first three
probes used temporary copies; the ToolNode probe used actual tools and compiled
LangGraph execution with no LLM. The row/value counts read the existing CSV without
modifying it.

## Handoff and state integrity

### F01 — Intake policy depends on how the same record is named (P1; fixed)

[load_intake](../action/agent/intake.py#L299) applies
[list_ready](../action/agent/intake.py#L251) only in its index/DOI branch; direct
file branches skip it. It checks a permissive version string afterward but does
not validate the complete screening-record JSON Schema. Current `final_label`,
`review_status`, `verification_resolution` and acquisition constraints are not
uniformly checked. The queue instead reconstructs review state from legacy
`review.required` / `review.curator` fields.

Use one post-load eligibility check for DOI, filename, directory and standalone
JSON input. Support known message versions through explicit adapters. The current
`1.<digits>` acceptance is forward compatibility without demonstrated semantics,
not validation of every future minor version. The full CLI's standalone JSON
fallback also catches intake exceptions and can treat the JSON as source text;
keep standalone experimentation distinct from the screened production path.

### F02 — Source-reading tools lose the paper at the executor boundary (P1; fixed)

[agent_node](../action/maintain_graph.py#L76) sets
thread-local paper context (removed; replaced by [injected tool state](../action/agent/tools.py)), then a separate
[ToolNode](../action/maintain_graph.py#L105) executes the tools. Sync tool execution
can occur on worker threads. Direct paper-tool tests do not establish that this
context reaches graph tool calls. Pass state explicitly; a process-global mutable
replacement would introduce cross-paper interference when concurrency is added.

### F03 — Status writing can shrink the queue and disconnect records (P1; fixed)

[load_index](../action/agent/intake.py#L205) scans envelopes only while no index
exists. [mark_status](../action/agent/intake.py#L384) creates an empty index and
adds only the current record when there is no existing one. Its minimal new entry
omits label, record path and review status. Filename and alias keys can differ
from the canonical DOI; `load_intake` also returns the requested alias rather
than always the resolved index key.

Use a full manifest initialized from the desk, plus a status overlay keyed by
stable record/DOI identity. Keep screening evidence immutable. A failed status
write must not make a successful CSV update disappear from the audit trail.

### F07 — Action cannot reliably resolve the prepared paper or artifacts (P1)

The desk puts text under the configured inbox and data under the run's `data/`
folder. [Action intake](../action/agent/intake.py#L351) looks for
`fixtures/papers.json` or adjacent `.md`/`.txt` files; it does not follow the desk's
prepared inbox or acquisition manifest. It falls back to synthesized screening
quotes (2,569 characters for the committed example). Adjacent text does not receive
the content-hash check used in the fixtures branch.

Use a portable handoff manifest with explicit text/artifact roots, relative paths,
source hashes, schema/vocabulary versions and retrieval identity. Verify those
hashes at action intake. Mark synthesized evidence as a limited view, rather than
presenting it to the verifier as the complete source paper. The desk also retains
its screening status when the final acquisition call reports failure; action's
index reconstruction prioritizes that envelope status. Define action-specific
artifact readiness instead of equating `screened` with usable source data.
`get_verified_data_source` falls back to all sources when none are marked verified;
callers need to preserve that distinction rather than trust the tool's name.
Retained absolute
scratch-machine paths in the example illustrate why copying only JSON is insufficient.

### F08 — There is more than one authority for KB coverage (P1; default storage conflict addressed)

Screening uses only its explicitly configured
[KB index snapshot](../screening/core/kb.py), with its snapshot hash. Action reads
its configured measurement CSV but also defaults to
[retrieval's frozen corpus fixtures](../action/agent/settings.py#L52).
[corpus.recommendation_note](../action/agent/corpus.py#L114) can instruct the model
`Do NOT recruit` based on `DIGESTED` reference status. This conflicts with empty-KB
creation and with any target different from that frozen reference. The example
happens to be in both the reference and copied CSV; that agreement is not guaranteed.

Declare one target KB and version for the run. Build its paper/source coverage
index deterministically. Keep evaluation/reference labels out of live decisions;
use the actual target and explicit lineage for novelty. When the target changes,
refresh the index before subsequent screening. Lower-case paper-index columns and
capitalized measurement columns are distinct contracts, not a reason to duplicate
OPKC field definitions.

### F09 — Screening review/recovery cannot be resumed durably as a task (P1)

[screen_paper](../screening/screener_graph.py#L128) creates a new in-memory graph
and finalizes a pending record when no curator callback is provided. The desk's
[resume path](../screening/desk_graph.py#L91) deliberately skips `pending_review`
and `pending_recovery` entries. Starting the desk later with `--interactive
--resume` therefore does not reopen those questions. PDF submission has a durable
request path; screening judgment and post-budget recovery do not have the same
complete lifecycle.

Persist review/recovery identity, expose a resume command that updates the same
record lineage, and distinguish a queued task from completed recovery. Rerun only
the affected checks when new evidence arrives.

## Extraction, recommendations and application

### F10 — Downloaded/verified previews are not a recruited dataset (P1)

[Acquisition](../retrieval/data_graph.py) downloads bounded artifacts and explicitly
reports that empirical eligibility is not verified by retrieval. Screening
[data-access checks](../screening/core/data_access.py) establish preview structure,
repeated individual linkage, source meaning, or figure feasibility. Action's
[get_verified_data_source](../action/agent/tools.py#L130) returns mappings and a
small preview. There is no complete long/wide table parser, source-specific row
mapping, join, unit/time conversion pipeline, or figure-point extraction stage
that creates all OPKC observations. `field_mappings` are not executed by action.

Add one extraction stage that consumes the selected, hashed artifact plus accepted
field mappings. Use deterministic parsers/conversions, with an LLM only to propose
ambiguous mappings. Emit row/cell provenance, unresolved fields and an extraction
report. Treat figure digitization as its own supported method or an explicit task.
Do not ask screening to extract every row and then repeat that work in action.

### F11 — Recruitment, retirement and schema migration do not execute (P1)

[apply_proposal](../action/agent/database.py#L195) refuses `recruit`, `retire` and
`schema_gap`. An approved proposal is saved with an `approved_manual` outcome.
Missing recruitment essentials are warnings, so approval can still mean an
incomplete manual suggestion. A missing KB file also raises an error; there is no
schema-driven initializer. A header-only KB can support inspection, but still
cannot be populated by the current automatic action path.

Implement recruitment after extraction: initialize columns from the shared
contract, require all admission/row constraints, deduplicate against the target,
review a concrete row diff, then insert transactionally. Define retirement as a
reversible policy with reasons and replacement lineage before implementing it.
Keep schema changes as reviewed migrations, not arbitrary model-written columns.

### F12 — Proposal shape cannot express independent row changes (P1)

[KBChangeProposal](../action/agent/models.py#L57) has a global `target_rows` list
and a global `changes` list. [Application](../action/agent/database.py#L220) applies
every change to every target. It cannot naturally describe different new values
for different individuals or measurements. Overlapping targets and duplicate cell
changes have no explicit collision policy.

Use row operations containing their own target/new row, field changes and evidence.
Bind approval to the resolved affected row IDs and before/after values. Require
exact cardinality for a cell revision; expose intentional batch changes separately.
This addresses F05 without assuming that same-day rows are duplicates.

### F04 — Evidence existence is weaker than evidence of the proposed value (P1)

[valid_tool_ids](../action/agent/checks.py#L71) accepts any non-error upstream call,
including guidance that screening excludes as data evidence.
[quote_in_paper](../action/agent/checks.py#L49) normalizes text and tolerates long
matching prefixes; an altered suffix can pass. Neither proves that a proposed
number belongs to the selected individual/time/assay. The independent verifier
is therefore carrying scientific checks the deterministic layer does not enforce.

Use typed evidence references with artifact hash, worksheet/table/figure, row/cell
or source span, OPKC field, transformation and observed value. Retain exact raw
text separately from any normalized matching representation. Do not remove the
independent interpretation check; make the deterministic evidence contract stronger.

### F13 — Shared schema names do not yet imply shared row policies (P2)

The shared contract correctly distinguishes `IndivID` and `GlobalIndivID`, but
[ID derivation](../action/agent/columns.py#L124) operates only on recruitment
proposals containing both explicit field changes. It does not allocate a stable
StudyID, validate uniqueness across repeated/cohort-linked studies, or keep derived
IDs synchronized when identifiers are revised. Global sample/infection derivations
are described by the contract but not implemented as a complete ingestion step.
Time anchors/conversion provenance are not dedicated columns in the 41-column CSV.

Implement one deterministic ingestion policy for study namespaces, local/global
IDs, sample/measurement identity, time anchors, units and censoring. Preserve source
IDs and cross-study lineage instead of inferring that shared IDs mean the same
person. Use an associated provenance table where the OPKC CSV lacks the necessary
columns. Resolve F06 through a documented policy/migration, not silent coercion.

### F14 — CSV replacement is atomic, but the update lifecycle is not (P1)

[save_kb](../action/agent/database.py#L40) uses file replacement and application
rechecks old values, which protects against partial writes and changes observed
before the read. There is no cross-process lock/compare-and-swap over the complete
read/modify/write interval; concurrent writers can overwrite each other's updates.
The proposal is [saved as approved before application](../action/maintain_graph.py#L331),
then the CSV and index are written separately. A crash can leave those disagreeing.

Keep a single writer initially. Bind approvals to a KB version/hash and exact diff;
write an immutable application receipt with before/after hashes, affected rows,
decision, outcome and timestamp. Add recovery for an interrupted transaction and
an idempotency key. Do not add a distributed queue before this simpler lifecycle works.

### F15 — Proposal history and publication are incomplete (P2)

Saved proposal paths are based on screening-record ID, so retries/reruns can
overwrite the same file. Rejections and exhausted attempts do not get equivalent
saved proposal/decision artifacts, although graph checkpoints contain state.
Second-resolution action thread IDs can collide for repeated starts of one record.
There is no automated changelog, KB snapshot/rollback bundle, release approval
or publication. Central index regeneration after a CSV revision was added in the
central-storage follow-up; custom-target release/index policy remains explicit.

Separate screening-record, proposal, decision and application IDs. Keep append-only
history and application receipts. Add an explicit release step after staged KB
updates; a human-approved proposal is not itself a published dataset version.

## Efficiency, duplicated logic and confidence limits

### F16 — Full and light modes have different approval guarantees (P1)

[run_light](../action/agent/light.py#L256) defaults to `approve=True`, skips the
independent verifier, and applies approved revisions without a human prompt when
non-interactive. The demo normally works on scratch copies, which limits its
default impact, but the callable is not inherently confined to scratch data.
Label light mode as an experiment; require explicit opt-in before any real write,
or share the full graph's approval/application boundary.

### F17 — Duplicate implementations already diverge (P2)

`action/maintain_graph.py` and `action/agent/maintain_graph.py`, and the two
`run_maintenance.py` files, are separate implementations rather than wrappers.
The active root graph has repair, normalization and paper-context handling absent
from its nested counterpart. Test helpers also duplicate parts of intake and
construct legacy screening snapshots. Keeping these copies will reintroduce drift.

Choose one implementation inside `action/`; keep compatibility entry points as
thin wrappers if needed. This cleanup should not modify the original maintenance
branch. Generate/version representative test fixtures from the current contracts
and retain legacy fixtures specifically for compatibility tests.

### F18 — Independent checks need bounded, evidence-sensitive reuse (P2)

Screening performs structural inspection, field reconciliation, selected-source
Reader/Critic assessment, deterministic verification, and deciding-fact Critic
review. These have different obligations; their existence is not automatically
redundancy. Current code already caches acquisition per paper and groups source
reviews by location/mapping signature. Critic's source assessment also sees the
Reader's answer, so a separate call is not a blinded assessment.

Preserve independent checks of source meaning and proposed KB mutations. Cache by
artifact hash + selected source/measurement + schema/prompt/model versions; include
new context and review evidence in invalidation. Deduplicate equivalent supplement
and repository artifacts before expensive interpretation. Prefer a blinded first
assessment when independence matters. Do not rerun retrieval or whole-paper reading
just because one mapping or proposed value failed.

### F19 — Evidence gets dropped at action prompt boundaries (P2)

[proposal_node](../action/maintain_graph.py#L124) truncates each tool result to
3,000 characters. Full shared field guidance can exceed this; later requested
fields can disappear. [screening_context](../action/agent/intake.py#L451) truncates
upstream results again and omits the newer `field_mappings`, coverage and full
provenance structures from its explicit summaries. Acquisition state is carried,
but no artifact-reading extraction tool consumes it. The action verifier's default
provider/model is also the same as the main model unless configured otherwise.

Pass compact structured evidence handles and only selected row/value contexts to
the proposer/verifier. Fetch full material on demand. Set a different verifier
model family when claiming model independence. Validate required tool obligations
in code: prompts currently request schema/database inspection, but nothing proves
those calls happened before an accepted proposal.

### F20 — Cost accounting and recovery stop short of a unified run (P2)

Screening has capped targeted replans; action caps proposal attempts. Action's
`MAX_TOOL_STEPS` counts tool messages rather than true model/tool rounds and can
overshoot within a multi-tool batch. There is no run-wide model/token/time budget,
shared retry ledger or authoritative parent run ID. Model/network exceptions in
action can escape without the normal terminal status write. `queue` imports model
and graph setup even though it is a read-only inspection operation.

Add a thin run coordinator with a common ID, budgets, clear stage terminal states
and resumable commands. Reuse each existing graph rather than embedding it again.
Keep queue inspection free of model initialization. Retry transient failures at
the failing boundary and persist their outcomes.

### F21 — Integration tests miss the actual boundaries found here (P1)

The preceding shared-schema verification passed 285 screening and 138 action
tests, excluding 47 live-screening variants. Passing those tests did not catch
F01-F03 or F02's threaded ToolNode behavior. OPKC integration fixtures explicitly
seed a complete status index, masking the first-write queue failure. Scripted
proposers verify graph plumbing, not scientific extraction or real model judgment.
The retained example also pairs a `Saliva_Ct` measurement with a quoted heading
for nasal-swab RT-qPCR; this needs source-specific expert checking rather than
assuming Reader/Critic agreement establishes the right assay for that column.

Add boundary tests for current `1.6` envelopes, direct-file readiness, real ToolNode
execution of paper tools, a multi-paper desk without a prebuilt index, empty-target
creation without corpus-reference leakage, and replay after approval/application
failure. Keep held-out OPKC scientific evaluation separate from regression tests
and from prompts. Measure erroneous changes, extraction coverage and human effort,
not merely successful graph termination.

### F22 — Requests and maintenance loops are recorded, not dispatched (P2)

Screening queues data-contact and recovery tasks; retrieval supports PDF submission.
There is no general task dispatcher for author contact, new-data arrival,
retraction/version monitoring, schema-deepening runs or published-KB audits.
Do not imply those loops exist in the current diagram. Begin with a visible task
list and explicit resume commands; automate watches only after the basic paper-to-
application lifecycle is reliable.

## Remaining sequence without redundant agents

The [additional eight-entry DE benchmark](evaluations/opkc-v3-other-de-2026-11-21/README.md)
exposes remaining scientific and compatibility failures despite the Ke2022 result.
In that historical run, Hakki's 752 proposed rows passed both automatic checks with
wrong units, specimen and time-anchor metadata; none were approved or applied.
The source-aware implementation now retains scoped cohort contracts, filters
contradictory vocabulary candidates and checks known unit/specimen/host/time
contradictions before row generation. Regression cases include the Hakki failure,
episode loss, mixed specimens and unsupported sample identity. Screening 1.7 also
accepts retained verified figure inspections and action queues digitization without
model calls. Identity resolution, full cohort coverage and figure digitization
remain work items; automated review approval alone does not establish accuracy.
The [source-aware evaluation](evaluations/source-aware-action-2026-11-21/README.md)
distinguishes reviewed-plan replay accuracy from autonomous planning. Diagnostic
optional-metadata failures led to explicit output shapes, field-specific header
choices and a core planning task that excludes unsupported enrichment. The final
Qwen run recovers 898 Ke and 752 Hakki candidates with reference checks; Eales,
Kissler and Jones retain scientific holds. Three figure entries queue digitization
without model calls. These holds and queued tasks are not counted as extraction.

1. **Review a real-paper candidate diff, then deliberately approve an application.**
   The [Ke2022 evaluation](evaluations/opkc-v3-ke2022-2026-11-21/FIXES.md) now exports
   the existing ready decision and yields 898 validated saliva candidates, matching
   the reference's unique core observations. Stable source identity, namespace,
   evidence selection and semantic-role failures are repaired. Missing quantities,
   identical repeats and identifier annotations are accounted for. No real-paper
   application has been approved; other streams and metadata remain explicit tasks.
2. **Finish unsupported extraction/ingestion cases:** joins, figures and qualitative
   or censored quantities; explicit cross-publication lineage and reviewed identifier
   migrations. Preserve original values instead of silently coercing them (F06/F10/F13).
3. **Complete durable screening review/recovery and task resumption** (F09/F22).
   Do not rerun acquisition or whole-paper reading when one mapping needs correction.
4. **Close publication and unsupported actions:** retirement/schema migration,
   release/changelog/rollback tooling and complete coverage lineage (F08/F11/F15).
5. **Reduce repeated cost and measure quality:** evidence-sensitive caches, compact
   context access, verifier independence, common run budgets/retry states and held-out
   scientific evaluation (F18–F21). Monitoring/dispatch follows a reliable lifecycle.

The architecture remains: **reusable retrieval tools, one screening workflow,
one deterministic row-extraction stage, one action validator/applicator, and
explicit human decisions**. A thin coordinator can connect those stages later;
an extra agent repeating screening or artifact discovery is unnecessary.
