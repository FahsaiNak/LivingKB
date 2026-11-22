# Source-aware action evaluation — November 21, 2026

This evaluates the implementation following the
[eight-entry failure analysis](../opkc-v3-other-de-2026-11-21/README.md).
Scientific correctness and autonomous planning reliability are separate outcomes.
Every run uses a private empty KB and stops before human approval. The shared
`KB/opkc/opkc.csv` remains header-only.

## Implemented changes

- Shared source/cohort contract and extraction-readiness computation; screening
  1.7 retains Reader/Critic interpretations and targeted unresolved tasks.
- Source-specific vocabulary/evidence indices and active measurement selection;
  new supported constants remain available. Actual table ranges and identity
  conflicts are exposed to planning.
- Deterministic contradiction checks for copies/Ct, specimen/assay, host and time
  origin; explicit log10/affine transforms and ISO-date alignment with provenance.
- Episode preservation, mixed-specimen checks and evidence requirements for
  sample identity. A unique row counter is not a physical sample identifier.
- Figure-only handoffs queue digitization without model calls; known figure
  inspection metadata is accepted without pretending numerical extraction exists.
- Bounded parser-error recovery, saved mapping-specific recovery tasks, and a
  verifier response containing errors cannot simultaneously approve a change.
- Optional metadata uses sparse canonical keys and mutually exclusive
  `kind: column` / `kind: constant` shapes. This mirrors the existing validator's
  one-input rule in the actual model output schema instead of exposing two nullable
  inputs and rejecting their combination only after generation.
- Optional automatic enrichment is limited to recognized source headers or a
  ready screening contract. Unsupported optional facts are outside the core
  measurement-planning response. This follows diagnostic failures in which Qwen
  assigned nasal measurements to detection-limit and assay-metadata fields.

## Deterministic extraction replay

`deterministic-replay.json` records engine results separately from model results.
The plans come from the exploratory source-aware runs. Ke's old wrong nasal-assay
label is explicitly replaced by an operator-selected exact saliva RT-qPCR passage.
This is a reviewed-plan replay, **not an autonomous model success**.

| Source | Candidate rows | Comparison |
| --- | ---: | --- |
| Ke2022 saliva | 898 | All 898 unique `(IndivID, TimeDays, BiomarkerQuantity, Units, SampleSource)` observations overlap the pinned OPKC formatter output. |
| Hakki2022 | 752 | All raw quantities match `copy`; log10 of each matches the OPKC formatter. All specimen values match nose+throat. All times preserve `days_since_peak`. |

Hakki's action representation is linear copies/mL on a peak-relative axis. The
OPKC formatter uses log10 quantities and the source `day` axis. Matching requires
the declared representation change; equality of raw CSV strings is not the test.
Automatic rebasing to first-positive time is not inferred from a peak-relative
column. Reference scripts/data were pinned to OPKC revision
`1bf152ff24919fa46ece7b9bbaf1978ad8a34484` and were not shown to the model.

## Autonomous Qwen protocol

The final narrowed contract produces **898 Ke2022 saliva candidates** in two calls
(41.49 seconds) and **752 Hakki2022 candidates** in two calls (36.13 seconds).
Both pass row validation and the separate model verification, then pause for human
approval. Unlike the earlier replay, these are autonomous model-produced plans.
`comparison.json` records all 898 reference overlaps and all 752 raw/log10,
specimen and peak-axis matches. Ke uses saliva, RT-qPCR and Ct; Hakki uses
nose+throat, RT-PCR and linear copies/mL. Approval and application were not performed.

| Entry | Result | Candidates | Model calls |
| --- | --- | ---: | ---: |
| Ke2022 (`000`) | Human review pending; reference alignment above | 898 | 2 |
| Hakki2022 (`005`) | Human review pending; corrected units, specimen and time basis | 752 | 2 |
| Eales2025 (`127`) | Held: Ct interpretation conflicts with values above 100 | 0 | 2 |
| Kissler2023 (`001`) | Held: conflicting measurement identity despite episode mapping | 0 | 3 |
| Jones2021 (`010`) | Held: conflicting measurement identity in selected culture dataset | 0 | 2 |
| Wagstaffe2024 (`003`) | Digitization task retained | 0 | 0 |
| Waickman2022 (`007`) | Digitization task retained | 0 | 0 |
| Vuong2024 (`014`) | Digitization task retained | 0 | 0 |
| Russell2024 (`002`) | Intake blocked: screening review pending | 0 | 0 |

These holds are not successful extractions. Eales still needs actual unit/scale
and underlying-cohort evidence; Ct range checks are a guard, not unit inference.
Kissler needs evidenced assay/sample distinctions. Jones additionally needs cohort
lineage review because its selected culture dataset differs from the reference
formatter's cohort. No row counter was promoted to a physical sample ID to evade
identity validation. All nine original records and the shared KB were unchanged.

Local Ollama `qwen3:8b`, reasoning off, 16,384 context, 2,304 output tokens,
temperature zero, at most three planning attempts. Existing `opkc_v3` screening
records and full retained sources are reused; no re-screening or reference-answer
injection. Code fingerprints, record fingerprints, calls, status, candidate counts
and failures are recorded in the accompanying JSON summaries. Large PDFs, raw
datasets, checkpoints and prompts stay in the private evaluation directory.

The model and verifier use the same Qwen model in this test. They are separate
calls, not independent model families. Configuration supports a different verifier.

`autonomous-results.json` retains statuses, evidence-backed proposals, extraction
reports, failures, timings, usage and recovery tasks. `code-manifest.json` pins the
runtime files. The private run directory is
`/private/tmp/livingkb-source-aware-final-eval-v2`; it contains the runners,
comparison script, prompts, artifacts, diffs and checkpoints. Reproduction needs
a fresh output directory: retained bundles are intentionally not overwritten.

## Verification

- Action: 353 tests passed, with the read-only historical KB supplied through
  `OPKC_KB_PATH`; live-KB integration tests were not skipped for an empty target.
- Screening: 287 tests passed.
- Retrieval: 194 tests passed.
- Shared KB: 10 tests passed.
- `git diff --check` passed. Runtime fingerprints stayed fixed throughout the
  final nine-entry run. The shared CSV retained zero rows and SHA-256
  `92d9ff46e64464957c18f8aee28b1d2a620ecead5a60d815b2864d05163a4481`.

## Interpretation and remaining work

Contracts and deterministic guards improve traceability and reject known
contradictions; exact quotes alone do not prove scientific entailment. Legacy SDK
plans without a contract remain readable and are reported as `legacy_unscoped`.

Qwen's optional metadata remains a planning reliability risk: it can duplicate
semantic fields, choose both a column and a constant, or invent sample/infection
identities. These proposals must fail rather than be silently repaired into
scientific facts. The engine's replay accuracy must not be described as autonomous
extraction accuracy. The final output-shape correction follows diagnostic runs
that failed on duplicate keys and column/value combinations. The final contract
also separates core measurement planning from unsupported optional enrichment.

Reused-cohort lineage, unresolved identifiers, unsupported joins, qualitative or
censored quantities and figure digitization retain explicit review tasks. Additional
streams are coverage tasks, not implied whole-paper completeness. Source README or
data-dictionary acquisition is not automated here. No new dispatcher or redundant
scientific agent was added.
