# Real-paper action evaluation: Ke2022

Follow-up: the [repaired workflow](FIXES.md) now reaches human review with 898
validated saliva observations matching the reference's unique core observations.
The initial failures and evidence below are retained for comparison.

Evaluated on 2026-11-21 using `qwen3:8b` on local Ollama, with reasoning off,
16,384 context tokens and a 2,304-token output limit. This evaluates one paper
from `screening/outputs/desk/opkc_v3/000.json`, DOI
`10.1038/s41564-022-01105-z`; it is not an evaluation of the whole batch.

**Initial result: the inputs agree with OPKC, but the action workflow did not produce
validated extracted rows. Scientific output alignment is therefore unestablished.**

## Inputs and reference

The original complete paper matches its screening content hash. The retained
XLSX was a Git LFS pointer, so the publisher workbook was reacquired from the
URL already recorded by screening. Its SHA-256 matches the screening record:
`a1a19d906f4f65b9a6fa8a1bed4a4e4ce93029008cad59abdd51607fe59a17b3`.
The export contained all four original verified source entries and no unresolved
handoff tasks. No screening decisions, source mappings or paper text were rewritten.

Comparison files were fetched and verified against OPKC commit
`1bf152ff24919fa46ece7b9bbaf1978ad8a34484`:

- [Ke2022 formatter](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/ke2022.py)
- [Raw study table](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/data/ke2022.csv)
- [Reference schema](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/schema.py)

The workbook's `data_samples` sheet and OPKC's raw CSV both have 934 rows and
nine columns. Comparing all 8,406 cells in row order, normalizing numeric text
and missing values, found **zero differences**. The shared schema and reference
schema also contain the same 41 field names. These checks establish input/schema
agreement, not successful action-agent extraction.

The inspected upstream formatter was executed against a private local input copy:

| Measurement column | Reference specimen | Rows | Nonmissing measurements | Units | Assay |
| --- | --- | ---: | ---: | --- | --- |
| `Nasal_CN` | nasal | 934 | 795 | Ct | RT-qPCR |
| `Saliva_Ct` | saliva | 934 | 904 | Ct | RT-qPCR |
| `Antigen` | nasal antigen | 934 | 790 | binary | Antigen |

Reference output contains 2,802 rows, including 313 rows with missing quantities;
there are 2,489 nonmissing measurements. Antigen values remain `Pos`/`Neg`.
Treat the executable formatter as the comparison contract: its introductory
comment describes RNA copies/mL, whereas its executable mapping preserves Ct/CN
values and supplies conversion coefficients separately.

## Actual workflow runs

Both runs used private header-only KB copies, private checkpoints and proposals.
Neither run resumed human approval or invoked application. The shared KB and
both private KBs still contain zero data rows.

| Run | Input selection | Planning calls | Elapsed | Result | Candidate operations |
| --- | --- | ---: | ---: | --- | ---: |
| Original export | All four original verified entries | 2 | 45.62 s | Source selection ambiguous | 0 |
| Diagnostic | First original verified saliva mapping only | 2 | 50.65 s | Invalid study namespace | 0 |

The diagnostic changed only the private handoff artifact selection; its complete
screening record remained identical. It is not a successful unmodified run.
Both runs stopped on repeated identical invalid plans. Neither reached the
independent verifier or human review.

The original export has three saliva mappings and one `Virus_pos_days` mapping
for the same workbook/sheet. Planning distinguishes the two measurement mappings,
but assembly retains only the file hash/sheet, so prefill cannot recover which
mapping was selected. Extraction additionally considers different source locations
ambiguous even when they describe the same saliva cells.

With a single source, Qwen still proposed the DOI as `study_id`, violating the
namespace rule. It mapped numerical `Saliva_Ct` cells to `AssayType` and
`Biomarker`; its `Human` and `Ct` quotes did not support those constants, and its
time quote supported neither the time unit nor reference event. A separate call
to the existing mapping validator confirmed those evidence failures without
overriding the invalid plan or materializing rows. Confidence remained 0.95.

## Issues and suggested fixes

1. **Carry a stable mapping identity through planning, prefill and extraction.**
   Include the selected mapping/sheet/header/column roles, not just the content
   hash. Deduplicate equivalent URL/evidence entries while preserving provenance.
2. **Constrain the study namespace before inference or during structured parsing.**
   The present unconstrained string lets Qwen emit a DOI; extraction rejects it
   before collecting the remaining mapping errors. Return all repairable errors
   together so retries have useful feedback.
3. **Validate semantic roles as well as column existence.** Numerical Ct cells
   must not become assay labels, biomarker names or units. Supply supported
   canonical values with evidence, and reject incompatible source-column types.
   Shared column names alone do not establish a shared value vocabulary.
4. **Use targeted evidence and approved normalization.** Provide assay-specific
   methods, table legends and time-axis context within a measured token budget.
   The complete converted paper is 106,055 characters; this run did not capture
   actual input-token usage, so context truncation is a concern, not a proven
   cause. Exact literal checking also rejects canonical `RT-qPCR` against the
   paper's Unicode `RT–qPCR`, and `pathogen load` is absent as a literal phrase.
   Use evidence-backed normalization rather than fabricated quotations.
5. **Resolve measurement scope explicitly.** Screening maps saliva and
   `Virus_pos_days`, but not the nasal/antigen streams used by the reference
   formatter. Do not interpret the latter mapping as equivalent to antigen or
   viral load. A full-study extraction needs independently verified mappings
   and semantics for each stream; the current single-source plan is insufficient.
6. **Specify identifier cleanup and missing/censoring policy.** The reference
   strips asterisk markers from individual IDs; 269 input rows carry those
   markers. Current raw-ID passthrough would differ for those observations.
   Record any supported cleanup in provenance. Separately decide how to represent
   the 313 missing quantities, assay detection limits and qualitative antigen
   readouts; do not count missing values as measured observations.

Source ambiguity and invalid namespaces are the immediate blockers. Semantic
role checks and evidence-backed normalization are necessary before treating
any subsequently generated candidates as scientifically aligned. Do not weaken
approval, source-hash or evidence checks to make this example pass.

## Evidence and reproduction

Saved evaluation artifacts:
[manifest](manifest.json), [reference comparison](comparison.json),
[original result](baseline-result.json), [single-source diagnostic](saliva-only-result.json)
and [additional mapping checks](mapping-diagnostic.json).

Local source bytes, complete run scripts/logs, portable bundles, reference
formatted CSV and checkpoints are under
`/private/tmp/livingkb-opkc-v3-evaluation/`. `run.py` executes the original export;
`saliva-only/run.py` executes the explicitly narrowed diagnostic; `compare.py`
repeats the cell comparison and inspected upstream formatting. These scripts
require the existing `/private/tmp/livingkb-action-verify/` environment, local
Ollama and the retained inputs. Export destinations must be fresh before rerunning.
No production code was changed for this evaluation.
