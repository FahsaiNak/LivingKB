# Current screening-agent workflow

As of November 16, 2026. This describes the implemented workflow in this repository, not a proposed pipeline. Changes since the November 6 version: visual figure inspection for papers with a retained PDF, pooled vector surveillance in scope, batch human-PDF submission (including book chapters), tolerant full-text validation, a ranked evidence search for the required fields, stricter evidence for exclusions, per-paper task checklists, reuse of an earlier run's preparation, run review files, and the Slurm job chain used on CURC Alpine.

The system prepares each paper, gathers scientific and data-access evidence, checks individual longitudinal measurements and derives a screening decision with deterministic rules. Decisions that the evidence does not support stay pending. Screening produces an evidence-backed assessment and follow-up tasks; full data extraction and ingestion are later stages.

November 21 integration: emitted records are version 1.7. Reader/Critic source
reviews now retain shared cohort/measurement contracts and separate extraction
readiness from eligibility. Missing semantic mappings and figure digitization
become targeted tasks; action reuses verified interpretations and retained bytes.
The [unified workflow](../README.md#current-unified-workflow) describes the complete
screening-to-action boundary and current limitations.

## Workflow

```mermaid
flowchart TD
    A[Label-free desk: DOI or URL] --> B[Prepare full text and metadata]
    B -->|No full text| P[awaiting_full_text: human PDF request]
    P -.->|submit-pdf / submit-dir| B
    B -->|Preparation error| P2[preparation_failed]
    B -->|Verified paper artifact| C[Router selects model tier]
    C --> D[Planner assigns evidence work]
    D --> E[Reader and Data Locator; KB Librarian when enabled]
    E --> F[Acquire sources and inspect bounded previews]
    F --> F2[Figure sources: render image, vision checklist]
    F2 --> G[Resolve source-data provenance and KB coverage]
    G --> H[Reconcile essential fields using evidence IDs]
    H --> I[Reader and Critic assess source relevance]
    I --> J[Refresh provenance and coverage]
    J --> K[Deterministic evidence verifier and label rules]
    K -->|Targeted recovery within budget| D
    K -->|Inspection not yet run| F
    K -->|Deciding facts need challenge| L[Critic challenges; owners defend]
    L --> G
    K -->|Checks complete or budget exhausted| M[Decision gate]
    M -->|Supported decision| N[Persist final label]
    M -->|Technical-only gaps| O[pending_recovery + recovery_tasks.md]
    M -->|Judgment, conflict or KB-review obligation| Q[Curator interrupt or pending_review + human_tasks.md]
    Q --> R[Persist response or unresolved record]
```

The diagram groups graph nodes for readability; the per-paper graph is `router → planner → owners → inspect_data → resolve_provenance → reconcile_fields → review_sources → refresh_provenance → verifier`, then `critic`, `gate`, optional `curator` and `finalize`. Figure inspection is not a separate graph node: it runs inside the Locator's tools when a figure source is verified. Every paper takes the full evidence path; the Router does not assign a scientific label or bypass screening. Replanning reruns the owners associated with failed facts, missing fields and unresolved Critic disputes; each request carries the target, the specific reason, the responsible owner and relevant tool choices. Critic review is scoped to the current cycle; defended facts pass back through provenance, field reconciliation, source review and verification. Old disputes stay pending until a fresh review resolves them.

## Preparation and full text

The desk contains identifiers and optional titles. Reference labels and curator answers are never supplied to evidence agents. Preparation retrieves full text (PMC/Europe PMC JATS, preprint XML, eLife, open publisher PDFs), builds `paper.md` and metadata, and verifies the loader-visible content hash and identity. Publication/preprint DOI replacements require a verified resolution chain rather than literal DOI equality.

Every converted text must pass validation before screening sees it:

| Check | Rule |
|---|---|
| Structure (R1) | Title line, at least two standard `##` sections, at least 2,000 characters. Short-format papers without standard section names (reports, perspectives, old journals, book chapters) may use the converter's other headings instead (`R1_UNSTRUCTURED` warning). |
| Abstract fidelity | At least 90% of the independent reference abstract's sentences survive, verbatim or as a near match (similarity ≥ 0.9; `FIDELITY_APPROXIMATE` warning). Line-break hyphenation damage and text already matched by another sentence never count as near matches. |
| Captions, links, hyphenation (R3–R5) | Figure/table captions retained, URLs as plain text, broken hyphenation reported. |
| Version | Journal requests reject preprint banners; author-manuscript banners cannot be declared as the published version. |

Scanned PDFs whose OCR text layer the Markdown converter skips fall back to plain text extraction.

A paper that cannot be prepared becomes `awaiting_full_text` (with a request under `<inbox>/full_text_requests/`) or `preparation_failed`; it never receives a fabricated scientific decision.

### Human-supplied PDFs

`retrieval/tool.py submit-pdf` imports one PDF for a pending request; `submit-dir` imports a folder. Filenames are only hints (desk entry number `NNN.pdf` with `--run-dir`, or a paper-id filename); a PDF is matched to the pending request whose identity it carries:

- **Identity:** the requested title on the first two pages, plus the DOI anywhere in the PDF. When the PDF prints no DOI (older papers, scans), the first author's surname (from the request or OpenAlex) is required instead (`identity: title_and_first_author`, `IDENTITY_NO_DOI` warning). Title matching tolerates scan confusables (l/I/1, O/0).
- **Book chapters:** a whole-book PDF named for a chapter request has the chapter cut out using its printed page range (OpenAlex) mapped through the printed page numbers, or `--chapter-pages KEY=START-END`. The chapter title must open the first extracted page.
- **Versions:** `--version` sets the default (`published`, `author_manuscript` or a preprint revision `vN`); `--version-override KEY=VERSION` marks exceptions.
- **Provenance:** the original PDF bytes, SHA-256, provider, time, declared version, identity method and (for chapters) the source book and page range are kept. The validated submission becomes `retrieval.route: human_pdf` and is reused offline by later preparation.

Rejected submissions keep their validation issues and stay pending.

### Operating modes

| Mode | Selection | KB behavior |
|---|---|---|
| Creation | Pass `--creation` | Skip Librarian inference and KB lookup. Coverage is explicitly `not_assessed`; DAI is unavailable. |
| Snapshot | Default `KB/opkc/kb_index.csv`, or provide `--kb-index` | Validate the supplied snapshot before acquisition/model work, then assess relevant-data coverage. An unreadable index is an error. |

Creation mode deliberately defers duplicate checking; it does not assert that observations are globally new. Snapshot mode requires evidence about actual coverage and additions; matching a paper DOI alone is not enough for DAI. The central index is derived from `KB/opkc/opkc.csv`; DOI presence establishes representation, not complete source coverage.

## Agents and models

| Role | Work and evidence |
|---|---|
| Router | Selects the small or large model tier. Produces no screening label. |
| Planner | Establishes study type and evidence tasks. On a retry, names failed facts/fields and selects the affected owners. |
| Reader | Establishes domain, empirical origin and individual longitudinal granularity; assesses essential fields and identity-assignment plans. Reads sections, searches paper text, retrieves field/provenance context and consults the vocabulary. |
| Data Locator | Finds supplements, repositories, in-paper tables and figures; lists and previews files; proposes source/worksheet/column mappings; establishes data existence and access with tool evidence. Can inspect figure images (below). |
| Figure inspector | Vision model called by the Locator's tools, not an agent of its own: answers a fixed checklist about one figure image. |
| KB Librarian | In snapshot mode, inspects KB matches and relationships. Creation mode records a deliberate skip. |
| Source-review Reader and Critic | Evaluate the selected source and measurement, including biomarker identity, units, assay and individual/time linkage, choosing supplied evidence IDs. |
| General Critic | Challenges unsupported deciding facts. Owners can gather evidence and defend or revise; unexplained changes remain unresolved. |
| Deterministic harness | Validates evidence references, inspects sources, enforces budgets, computes the separate checks, derives labels, routes unresolved work and persists results. |
| Curator | Resolves explicit human-review cases. Non-interactive runs keep questions pending without inventing approval. |

Current model configuration (`screening/config.py`, Ollama backend):

| Role | Small tier | Large tier |
|---|---|---|
| Router, Librarian | `qwen3:8b` | `qwen3:8b` |
| Planner | `qwen3:14b` | `qwen3:14b` |
| Reader | `qwen3:14b` | `qwen3.6:27b` |
| Locator | `qwen3:8b` | `qwen3:14b` |
| Critic | `gpt-oss:20b` | `gpt-oss:20b` |
| Figure inspector | `qwen3.8:latest` | `qwen3.8:latest` |

`--mode hybrid` sends the Reader to NVIDIA-hosted `z-ai/glm-5.3-flash`; all other roles, including the figure inspector, stay local. Setting the figure inspector to `None` disables visual checks. The graph can fan out evidence owners, but local Ollama calls are serialized and each model is unloaded after its call, so one model is resident at a time. Reader and Critic use different model families within a tier.

## What is verified

Four assessments remain separate:

1. **Scientific screening eligibility:** empirical pathogen measurements for identifiable individuals over time, within scope. Pooled vector surveillance also qualifies (`granularity: pooled_vector`): mosquito, tick, sandfly or other arthropod pools with a quantitative pathogen value per pool, each linked to its trap/site and date, with the same traps/sites sampled over time; the trap/site serves as `IndivID`. Presence/absence data, infection rates (MIR/MLE) and pooled host samples remain aggregate.
2. **OPKC field compatibility:** evidence supports the essential fields or a permitted derivation/identity assignment.
3. **Database coverage:** relevant observations are already included, partly included, absent from the checked snapshot, or deliberately not assessed in creation mode.
4. **Access policy:** eligible data are public, require contact, or remain insufficiently established.

The nine essential screening fields are `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `DOI`, `IndivID` and `IndivSpecies`. `StudyID` is encouraged rather than essential. The publication DOI is distinct from a source column where “DOI” means day of illness. An assignable `IndivID` needs an evidenced plan that preserves individual linkage; row order, pooled samples and study names cannot substitute for individuals.

Candidate evidence for the required fields comes from a ranked search (`core/field_search.py`, run as the `read_required_context` tool). Each field has its own patterns (pathogen and species names, assay names, units, day-0 anchors, identifier wording, values with units); sentences score higher in Methods, Results, the Abstract (and the title for `Pathogen`) and lower in background sections, and numbers or per-individual wording add specificity. Retries targeting a missing field move down its ranking. No model calls are involved, and every candidate is an exact sentence with its section.

Reconciliation then presents at most four choices per field: data-source evidence first (a verified table's mapped columns and units headers; a visually verified figure's axis labels and units), then the top-ranked sentences. A verified table's ID column (including a trap/site column or the columns of a wide table) establishes `IndivID` as present without an assignment plan. The model selects field-specific IDs and the harness attaches the exact quote and original tool reference. Unknown IDs, cross-field selections and invalid evidence are rejected, and each rejection records its reason (for example "assignable without a validated identifier-assignment plan"); identity-assignment plans have their own validation. Quotes must occur verbatim in the paper after whitespace/quote normalization, so paraphrased quotes leave a fact unsupported.

Values that exclude a paper or deny data (`in_domain = no`, `empirical = model_only`, `granularity = aggregate / individual_single_timepoint`, `data_exists = no`) need evidence about this study:

- Quotes found only under Introduction, Background, References or peer-review/eLife-assessment headings (any heading level) are not enough.
- A granularity exclusion conflicts with any verified individual-level source (table preview or figure image; source review is not required because it never runs once a paper is excluded), and its quote must describe sampling or study design (single, once, cross-sectional, pooled, mean/median, meta-analysis, review, diagnostic accuracy and similar).
- `data_exists = no` needs an explicit statement in the paper ("data are not available", "no new samples were collected"); failed searches or rejected figures only show where the data are not. It is also not accepted while inspection is `budget_limited`/`blocked` or previewed workbooks have unseen sheets.

Such facts become unsupported, so the label is pending (DME) and a targeted retry follows instead of a final NA. The `in_domain` quote is checked for its section but not yet for relevance.

Downloaded CSV/XLSX/repository files are candidate sources. Mandatory inspection maps real source IDs, sheets and columns before structural access verification. Workbook sheets are ranked by their names and first rows (pathogen terms such as viral, RT-qPCR, Ct, titre up; antibody and clinical terms down) before the preview budget is spent. Title rows above a table header are skipped. Tables can be long (individual, time and value columns) or wide (a time column plus one column per individual, mapped with `individual_id = "(each column is an individual)"`). Wide headers must name individuals (`Cow #4`, `Case 2`, `P01`); headers that look like variables (age, sex, serotype, viremia…) or sentence fragments are refused, so a long table is never verified as wide. A valid preview is `structure_only` and still needs scientific source review. Clinical scores, calibration tables, aggregates and simulations cannot substitute for individual pathogen measurements.

### Figures

A figure source is verified in two stages:

1. **Caption:** the named caption must exist in the validated paper with an exact relevance quote. On its own this gives `caption_only` scope and a suggested `digitize_figure` method.
2. **Image:** when the paper has a retained PDF (human submission, hash-checked, or a publisher PDF at `<paper_id>/source.pdf`), the harness finds the caption block, crops the graphics above it (bounded by any earlier caption on the page; full page as fallback), and asks the figure inspector whether the axes are readable, the points are measurements, individuals can be followed over time, and the plot is digitizable. It must also report axis labels/units and the approximate number of individual series.

| Image result | Effect |
|---|---|
| Every check "yes", individual series reported, axis text found in the paper | `verified`, `method_status: visually_verified`, `verification_scope: figure_image`; the page and image hash are recorded. Counts as verified public access. |
| Any clear "no" (or a schematic / table image) | `unverified` with the visual reason; the Locator keeps looking. |
| Any "unclear", figure not identified, ungrounded axis text, or no image | Unchanged caption-only result; the figure stays a recovery task. |

Results are cached per paper and figure within a run. The Locator can also call `inspect_figure(section, figure)` to look before deciding. JATS papers keep no PDF, so their figures are not inspected yet.

## Label policy and pending decisions

Agents supply facts; rules (`core/rules.py`) derive labels. Scientific rules run first: out of domain or aggregate/single-timepoint data → NA (`individual_longitudinal` and `pooled_vector` are the eligible granularities); modeling only → MO; uncertain eligibility → DME. Then coverage (snapshot mode), data existence, required fields and access.

| Outcome | Required basis |
|---|---|
| DE | Eligible individual longitudinal data, supported essential fields, acceptable coverage and verified public access. Extraction work alone does not downgrade DE. |
| DE-NEA | Relevant data definitely exist and required information is supported, but no public route is established; records whether contact rests on an explicit author statement or a completed access search. |
| NA | Supported exclusion: out of domain, aggregate/single-timepoint data, or confirmed absence of usable data. An uncertain fact is not sufficient. |
| MO | Supported modeling-only exclusion. |
| DAI | Snapshot mode only: all relevant data already included, no additional data, Critic confirmation. Always curator-reviewed. |
| Pending | Evidence cannot support a final decision, or a review obligation remains. `final_label` is null. |

`label.derived` always holds the rule outcome; DME is its uncertainty value and is never a finalized decision. `proposed_label` holds a supported provisional decision or null (DME is recorded as null). `final_label` holds the finalized decision. `review_status` is `pending`, `resolved` or `not_required`. DME* is retired and rejected.

## Recovery versus human review

`verification_resolution` routes every record:

| Route | Behavior |
|---|---|
| `resolved` | No unresolved obligation; persist the supported final decision. |
| `recovery_needed` | Technical-only work (missing fields, unsupported deciding facts, uninspected figures); final label null, no curator interrupt, desk row `pending_recovery`. |
| `human_review` | Critic conflicts, unsupported changes, KB-review obligations or unresolved cases without a specific technical task; desk row `pending_review`. |

Queued task types are `recover_field_evidence`, `recover_deciding_evidence` and `inspect_figure`. A DE-NEA contact task is separate from curator adjudication; the workflow does not email authors.

Recovery runs inside the screening loop, without a separate recovery agent or budget. Verifier gaps return to the Planner and the relevant owners; inspection, field reconciliation, source review and verification run again. A signature of successful tool content detects progress; retries stop when no new content appears or the shared replan budget is exhausted (stop reasons `no_new_evidence`, `replan_budget_exhausted`, `no_remaining_targeted_gap`). The last allowed attempt still gets a fresh Critic review when it recovered evidence for a disputed fact. Queued tasks are not executed after the run; resume does not re-screen them.

### Task files

Each run writes two Markdown checklists, regenerated after every paper:

- `human_tasks.md`: papers needing a person (curator review, author contact). Per paper: heading `## NNN · title`, DOI and entry links, the agent's label, rule and confidence, **Why it needs you**, **What the agent found** (deciding facts with owner and quote, missing fields, data sources), and **Actions** as checkboxes, including a one-of label decision.
- `recovery_tasks.md`: papers with queued verification work. Per paper: the same header and findings, then per task a checklist (for figures: axes/units, measured points, individuals over time, digitizable) and an **Outcome** checklist.

Ticked boxes survive regeneration (matched by entry number and checkbox text). Ticking a label does not record a decision in the run; decisions are recorded with `--interactive`. Regenerate for an existing run with `python screening/core/task_report.py desk/runs/<run>`.

## Bounds, failures and persistence

Defaults: six initial inspection previews, at most four follow-up previews, two mapping attempts per inspection cycle, twelve source-review attempts, two replans, eight ReAct tool steps per evidence owner and three defense steps; 16,384-token context (65,536 for the Critic) and 2,048 generated tokens per call, doubled once after a truncated response. These limits bound work; exhausting them does not establish data absence.

The Ollama backend serializes calls and unloads models between them. A terminal `LLMBackendError` preserves partial output and stops desk processing. Other screening failures are recorded per entry (`screening_failed`). Resume requires the saved configuration and KB snapshot to match exactly; any configuration change, including adding a model role, requires a new output directory. Resume keeps `screened`, `pending_review` and `pending_recovery` rows and retries the rest.

`--reuse-preparation RUN_DIR` starts a new run from an earlier run's preparation instead of preparing again. Entries are matched by DOI (or URL), so a subset desk (`--desk`) can reuse a full run. Prepared papers are re-verified against the inbox (content hash and DOI) before screening; papers awaiting full text or failed are carried over without an online retry. The reused run is recorded as `preparation.reused_from`.

Desk output directory:

| Artifact | Contents |
|---|---|
| `run_configuration.json` | Models, budgets, KB mode and optional snapshot identity. |
| `000.json`, … | Per entry: preparation outcome, screening record, acquisition outcome, error. |
| `summary.json` | All desk rows. |
| `human_tasks.md`, `recovery_tasks.md` | Per-paper checklists (above). |
| `index.csv` | Readable per-entry index written by `scripts/index_run.py`; deliberately contains no reference labels. |
| `index_with_human.csv` | Optional review copy (`index_run.py --human-labels`) adding `human_label` and `derived_matches_human`. Never an input to a run. |
| `label_disagreements.md` | Optional curator review (`scripts/label_disagreements.py`): each final label that differs from the human label, with the rule, deciding evidence, data sources and a curator decision/comment section. |
| `data/` | Paper-scoped acquired source files and manifests. |
| Optional `evaluation.json` | Post-hoc reference-label comparison. |

The prepared inbox holds `papers.json`, each `paper.md` with metadata and content identity, retained PDFs, human submissions and full-text requests. Screening records keep field evidence, source previews/reviews (including any visual inspection), provenance/coverage checks, source locations, extraction suggestions, tool logs, model usage, routing and debate traces.

## Running on CURC Alpine

| Script | Purpose |
|---|---|
| `screening/scripts/run_opkc_prepare.sbatch` | Preparation only (CPU, no models). Adds `--resume` when the run exists. |
| `screening/scripts/run_opkc_submit_pdfs.sbatch` | `submit-dir` between preparation and screening, so no other job writes the inbox at the same time. |
| `screening/scripts/run_opkc_screening.sbatch` | Screening on one A100 with a private Ollama server; checks all configured models are installed, requeues itself before walltime, and evaluates against `fixtures/opkc/human_labels.json`. Resumes an existing run; a new `RUN_NAME` needs a prepared run, or `REUSE_PREPARATION=<run dir>` to reuse one. `DESK=<json>` screens a subset desk. |
| `screening/scripts/resume_opkc.sh` | Runs `submit-dir` locally, then queues preparation and screening. |
| `screening/scripts/run_figure_inspection_trial.sbatch` | Read-only check of the figure inspector on a run's figure recovery tasks. |
| `screening/scripts/gate_full_run.sbatch` | After the figure trial, submits a full run only if the trial passes explicit criteria. |

Typical chain: `prepare → submit-pdfs → screening`, each with `--dependency=afterok:` on the previous job. `RUN_NAME` selects the output directory and `MODE` (`ollama` or `hybrid`) must match the saved run. After a configuration or prompt change, screen into a new `RUN_NAME` with `REUSE_PREPARATION` pointing at the last prepared run. When the `gpu-normal` 40 GB pool is full (`QOSGrpGRES`), `--gres=gpu:a100_80gb:1` (or `scontrol update JobId=<id> Gres=gpu:a100_80gb:1`) uses the 80 GB pool.

## Evaluation

Reference labels are compared only after screening (`--reference-labels`). The comparison uses `label.derived`, maps human `DIGESTED` to `DE`, and counts labels outside DE/DE-NEA/DME/DAI/NA/MO (for example `IDED`, `MA`) as unmapped. It reports prediction accuracy (over entries with a record) and end-to-end accuracy (over eligible entries). Schema validity, label agreement, preparation coverage, scientific-source support and finalized human decisions should be reported separately.

Recent full OPKC runs (134 entries, creation mode):

| Run | Matches | Prediction accuracy | DIGESTED → DE (of 18) | Useful papers wrongly NA/MO | Final labels | Pending |
|---|---|---|---|---|---|---|
| `opkc_all` | 40 | 38% | 6 | 10 | 49 | 63 |
| `opkc_v2` (figure inspection, first guards) | 35 | 34% | 8 | 14 | 61 | 50 |
| `opkc_v3` (field search, revised guards) | 39 | 38% | 9 | 4 | 33 | 79 |

`opkc_v3` makes the fewest wrong exclusions of useful papers and has the best DIGESTED recall, but it finalizes fewer papers and correctly excludes fewer human-NA papers (5 versus 10). Scored against `label.derived`, DME-for-DME agreement counts as a match even though it records uncertainty.

## Known limitations

- Figure images are available only for papers with a retained PDF; JATS figures stay curator tasks.
- Data-availability statements printed inline in publisher PDFs may not become their own section, so the Locator can miss supplementary data files named there.
- Supplementary files behind publisher pages that return HTTP 403 are not fetched.
- Facts with paraphrased or uninformative quotes remain unsupported and drive most `recover_deciding_evidence` tasks; the stricter exclusion rules also leave some correct exclusions pending when the quote does not state the reason.
- Queued recovery tasks are not executed; in `opkc_v3` 79 papers are pending (43 recovery, 36 review).
- Scope questions raised by curator labels are open: host antibody kinetics (e.g. Guo 2020) and model fitting to existing individual data (e.g. Li et al 2025) are currently out of scope (NA / MO), and digitizable figures count as public access (DE) where curators chose DE-NEA.
- Workbook ranking scans at most 40 sheets per file; very large workbooks may still hide data.
- `scripts/index_run.py` assumes the full OPKC desk, so the index of a subset run lists the other entries as `not_started`.

## Implementation entry points

Repository root: `/scratch/alpine/fana6609/ai-agents/LivingKB`.

- Desk CLI and mode selection: `screening/run_desk.py`; desk loading and evaluation: `screening/desk.py`.
- Preparation, desk persistence and task files: `screening/desk_graph.py`, `screening/core/task_report.py`.
- Per-paper LangGraph: `screening/screener_graph.py`.
- Owners, verifier, Critic, gate and finalization: `screening/core/steps.py`.
- Inspection and field evidence choices: `screening/core/inspection.py`.
- Tools and per-role tool lists: `screening/core/tools.py`.
- Access verification and table previews: `screening/core/data_access.py`; visual figure inspection: `screening/core/figures.py`; ranked required-field search: `screening/core/field_search.py`.
- Targeted requests and progress checks: `screening/core/recovery.py`.
- Scientific source review: `screening/core/source_review.py`.
- Source-data provenance and coverage: `screening/core/provenance.py`.
- Deterministic label rules: `screening/core/rules.py`.
- Models and budgets: `screening/config.py`; LLM backends: `screening/core/llm.py`.
- Vocabulary and record schema: `KB/opkc/schema.json`, `screening/schemas/screening_record.schema.json`.
- Full-text preparation, human PDFs and validation: `retrieval/core/preparation.py`, `retrieval/core/human_fulltext.py`, `retrieval/core/validate.py`, `retrieval/core/convert.py`; CLI `retrieval/tool.py`.
- Run index and review files: `scripts/index_run.py` (`--human-labels`), `scripts/label_disagreements.py`.
