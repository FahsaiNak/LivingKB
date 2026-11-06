# Current screening-agent workflow

As of November 6, 2026. Includes required-field evidence selection, integrated Critic/verifier recovery and pending-work routing. This is the implemented workflow, rather than a proposed future pipeline.

The system prepares each paper, gathers scientific and data-access evidence, checks individual longitudinal measurements, and derives a screening decision with deterministic rules. It records unsupported decisions as pending. Screening produces an evidence-backed assessment and follow-up tasks; full data extraction and ingestion are later stages.

## Workflow

```mermaid
flowchart TD
    A[Label-free desk: DOI or URL] --> B[Prepare full text and metadata]
    B -->|Unavailable| P[Awaiting full text or preparation failure]
    B -->|Verified paper artifact| C[Router selects model tier]
    C --> D[Planner assigns evidence work]
    D --> E[Reader and Data Locator; KB Librarian when enabled]
    E --> F[Acquire sources and inspect bounded previews]
    F --> G[Resolve source-data provenance and KB coverage]
    G --> H[Reconcile essential fields using evidence IDs]
    H --> I[Reader and Critic assess source relevance]
    I --> J[Refresh provenance and coverage]
    J --> K[Deterministic evidence verifier and label rules]
    K -->|Targeted recovery within budget| D
    K -->|Post-Critic inspection needed| F
    K -->|Deciding facts need challenge| L[Critic challenges; owners defend]
    L --> G
    K -->|Checks complete or budget exhausted| M[Decision gate]
    M -->|Supported decision| N[Persist final label]
    M -->|Technical-only gaps| O[Persist pending recovery and queued tasks]
    M -->|Judgment, conflict or KB-review obligation| Q[Curator interrupt or pending human review]
    Q --> R[Persist response or unresolved record]
```

The diagram groups graph nodes for readability. Every paper takes the full evidence path; the Router does not assign a scientific label or bypass screening. Replanning reruns the existing owners associated with failed facts, missing fields and unresolved Critic disputes. Each request carries the target, specific reason, responsible owner and relevant tool choices. Critic review is scoped to the current cycle; defended facts pass back through provenance, field reconciliation, source review and verification. Old disputes remain pending until a fresh review resolves them.

## Preparation and operating mode

The desk contains identifiers and optional titles. Reference labels and curator answers are not supplied to evidence agents. Preparation retrieves or imports full text, builds `paper.md` and metadata, and verifies the loader-visible content hash and identity. Supported publication/preprint DOI replacements require a verified resolution chain rather than literal DOI equality.

A paper that cannot be prepared receives `awaiting_full_text` or `preparation_failed`; it does not receive a fabricated scientific screening decision. Human PDF collection remains a separate workflow.

| Mode | Selection | KB behavior |
|---|---|---|
| Creation | Omit `--kb-index` | Skip Librarian inference and KB lookup. Coverage is explicitly `not_assessed`; DAI is unavailable. |
| Snapshot | Provide `--kb-index` | Validate the supplied snapshot before acquisition/model work, then assess relevant-data coverage. An unreadable index is an error. |

Creation mode intentionally defers duplicate checking. It does not assert that observations are globally new. Source-data provenance remains descriptive evidence work; uncertainty about ancestry alone does not block creation-mode inclusion. Snapshot mode requires evidence about actual coverage and additions; matching a paper DOI alone is insufficient for DAI. The current project has not generated a production LivingKB snapshot.

## Agent responsibilities

| Role | Work and evidence |
|---|---|
| Router | Select small or large model tier. Produces no screening label or label confidence. |
| Planner | Establish study type and evidence tasks. On a retry, name failed facts/fields and select the affected owners. |
| Reader | Establish domain, empirical origin and individual longitudinal granularity; assess essential fields and identity-assignment plans. Read sections, search paper text, retrieve field/provenance context and consult vocabulary. |
| Data Locator | Find supplements/repositories, list available files, preview tables and propose actual source/worksheet/column mappings. Establish data existence and access with tool evidence. |
| KB Librarian | In snapshot mode, inspect KB matches and relationships. Creation mode records a deliberate skip without running this model. |
| Source-review Reader and Critic | Evaluate the selected source and measurement, including biomarker identity, units, assay and individual/time linkage. Choose supplied evidence IDs with original text attached by the harness. |
| General Critic | Challenge unsupported deciding facts. Owners can gather evidence and defend or revise; unexplained changes remain unresolved. |
| Deterministic harness | Validate evidence references, inspect sources, enforce budgets, calculate separate checks, derive labels, route unresolved work and persist results. |
| Curator | Resolve explicit human-review cases. Noninteractive operation preserves pending questions without inventing approval. |

The graph can fan out evidence owners, but local Ollama inference calls are serialized for memory safety. Reader and Critic use different model families within a tier.

## What is verified

Four assessments remain separate:

1. **Scientific screening eligibility:** empirical pathogen measurements for identifiable individuals over time, within scope.
2. **OPKC field compatibility:** evidence supports the essential fields or a permitted derivation/identity assignment.
3. **Database coverage:** relevant observations are already included, partly included, absent from the checked snapshot, or deliberately not assessed in creation mode.
4. **Access policy:** eligible data are public, require contact, or remain insufficiently established.

The nine essential screening fields are `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `DOI`, `IndivID` and `IndivSpecies`. `StudyID` is encouraged rather than essential. The publication DOI is distinct from a source column where “DOI” means day of illness. An assignable `IndivID` needs an evidenced plan that preserves individual linkage; row order, pooled samples and study names cannot substitute for individuals.

Required-field reconciliation presents at most four candidate evidence choices per field. The model selects field-specific IDs, and the harness attaches the exact quote and original tool reference. Unknown IDs, cross-field selections and invalid evidence are rejected. Identity-assignment plans have their own evidence validation. This reduces quotation/reference errors; it does not make a scientifically insufficient quotation sufficient.

Downloaded CSV/XLSX/repository files are candidate sources. Mandatory inspection maps real source IDs, sheets and columns before structural access verification. A valid ID/time/value preview is marked `structure_only`; it still needs scientific source review. Clinical scores, calibration tables, aggregates and simulations cannot substitute for individual pathogen measurements. A figure caption gives `caption_only` scope and a suggested extraction method; visual confirmation is still outstanding.

## Label policy and pending decisions

Agents supply facts; rules derive labels. The implemented scientific-rule order first checks out-of-domain and aggregate/single-timepoint exclusions, then modeling-only evidence, then uncertain or eligible empirical data.

| Outcome | Required basis |
|---|---|
| DE | Eligible individual longitudinal data, supported essential fields, acceptable coverage condition and verified public access. Extraction work alone does not downgrade DE. |
| DE-NEA | Relevant data definitely exist and required information is supported, but no public access route is established. Record whether contact is based on an explicit author statement or fallback contact need. |
| NA | Supported exclusion, such as out-of-domain research, aggregate/single-timepoint data, or confirmed absence of usable data. An uncertain fact is not sufficient. |
| MO | Supported modeling-only exclusion, subject to the rule precedence above. |
| DAI | Snapshot-mode evidence confirms all relevant data are already included, with no additional data and Critic confirmation. Requires curator review. |
| Pending | Evidence cannot support a final decision, or a review obligation remains. `final_label` is null. |

`proposed_label` may contain a supported provisional decision or be null. `final_label` represents the finalized decision. `review_status` distinguishes pending, resolved and not-required decisions. Legacy `label.status`/`derived` and internal rules still use DME as an uncertainty compatibility value; DME must not be presented as a finalized scientific decision. DME* is retired for new decisions.

## Recovery versus human review

The latest implementation adds `verification_resolution`:

| Route | Behavior |
|---|---|
| `resolved` | No unresolved obligation remains; persist the supported final decision. |
| `recovery_needed` | Queue technical-only field/evidence/figure work, keep the final label null, bypass the curator interrupt and mark the desk row `pending_recovery`. |
| `human_review` | Retain Critic conflicts, unsupported changes, KB-review obligations or unresolved cases without a specific technical task. Mark pending desk rows `pending_review`. |

Mixed cases can have recovery tasks while retaining human routing. Technical tasks name missing fields or unsupported deciding facts; figure tasks request axes, units, empirical-data and individual/time-linkage checks. A DE-NEA contact task is separate from curator adjudication. The workflow does not email authors.

**Recovery executes inside the existing screening loop, without a separate recovery agent or budget.** Critic/verifier gaps return to the Planner and relevant owners; existing inspection, field reconciliation, source review and verification run again. A signature of successful tool content detects progress: new call IDs, failed calls and repeated results do not count. Retries stop when no new tool content appears or the shared replan budget is exhausted. New content is a progress signal, not proof of scientific sufficiency. The last allowed attempt still gets a fresh Critic review when it recovers evidence for a disputed fact.

The post-screening `recovery_tasks.md` remains a handoff for unresolved work; it does not execute another loop or silently resume old runs. Automated figure viewing is not implemented. Records retain recovery requests, cycle numbers, starting evidence signatures and the stop reason. Heuristic confidence remains explicitly uncalibrated and does not determine review routing.

## Bounds, failures and persistence

Current defaults: six initial inspection previews, at most four follow-up previews, two mapping attempts per inspection cycle, twelve source-review attempts, two replans, eight ReAct tool steps per evidence owner and three defense tool steps. These limits bound work; exhausted limits do not establish data absence. Context windows and generated responses are also bounded by configuration.

The Ollama backend uses serialized calls and model unload safeguards. A terminal `LLMBackendError` preserves partial output and stops desk processing rather than silently continuing or restarting. Other screening failures remain explicitly recorded. Resume requires the saved configuration and KB snapshot to match, and preserves screened, pending-review and pending-recovery records; it does not silently execute queued recovery.

For a desk output directory, the main artifacts are:

| Artifact | Contents |
|---|---|
| `run_configuration.json` | Model/rule-budget configuration, KB mode and optional snapshot identity. |
| `000.json`, subsequent numbered rows | Preparation outcome, nested screening record, acquisition outcome and error. |
| `summary.json` | Desk rows accumulated across the run. |
| `human_tasks.md` | Checkable curator/contact tasks. |
| `recovery_tasks.md` | Checkable queued verification work, separate from human tasks. |
| `data/` | Paper-scoped acquired source files and retrieval manifests. |
| Optional `evaluation.json` | Post-hoc reference-label comparison, only when requested. |

The prepared inbox keeps the loader index, each `paper.md`, and its metadata/content identity. Screening records retain field evidence, source previews/reviews, provenance/coverage checks, source locations, extraction suggestions, tool logs, model usage, routing and debate traces. Some experiment wrappers additionally write events, console logs and stage manifests; those are not guaranteed artifacts of the base desk CLI.

Reference labels are evaluated only after screening. Historical DIGESTED-to-DE mapping is an evaluation convention, not an agent input. Schema validity, label agreement, preparation coverage, scientific-source support and finalized human decisions must be reported separately.

## Implementation entry points

Repository root: `/Users/fana6609/Cowork/agentic-workflow/LivingKB-langchain`.

- Desk CLI and mode selection: `screening/run_desk.py`.
- Preparation, desk persistence and task queues: `screening/desk_graph.py`.
- Per-paper LangGraph: `screening/screener_graph.py`.
- Owners, verifier, Critic, gate and finalization: `screening/core/steps.py`.
- Inspection and field evidence choices: `screening/core/inspection.py`.
- Targeted requests and tool-content progress checks: `screening/core/recovery.py`.
- Scientific source review: `screening/core/source_review.py`.
- Source-data provenance and coverage: `screening/core/provenance.py`.
- Access verification: `screening/core/data_access.py`.
- Deterministic label rules: `screening/core/rules.py`.
- Vocabulary, record schema and model budgets: `screening/vocabulary/opkc_fields.json`, `screening/schemas/screening_record.schema.json`, and `screening/config.py`.
