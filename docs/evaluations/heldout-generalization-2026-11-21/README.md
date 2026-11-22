# Held-out generalization check: three untuned DE papers

**Result: the action fixes do not generalize to these papers.** Three `opkc_v3`
DE entries were never used while developing the fixes. On all three, the workflow
produced 0 candidate rows. All three plans were scientifically wrong, each with
model confidence 1.0. None reached the independent verifier, so the verifier
was not tested here. No production code was changed. The shared KB and the
screening records are unchanged.

Setup matched the [source-aware evaluation](../source-aware-action-2026-11-21/README.md):
local `qwen3:8b`, reasoning off, 16,384 context, private empty KB per case,
3 attempts, and no approval. The harness was copied from that evaluation.
Retained sources were Git LFS pointers. The four source files were re-downloaded
from the URLs screening recorded, and every SHA-256 matched the screening record.
For 130, the record's URL was a repository page, so the raw `data/ct_data_cleaned.csv`
was fetched instead; its hash also matched. See [results.json](results.json).

The excluded tuning set was 000, 001, 002, 003, 005, 007, 010, 014 and 127.
The held-out cases are the remaining DE entries with verified table sources.
Pinned OPKC (`1bf152ff`) has no formatter for 020 or 130. Its Baker cohort for
012 comes from a digitized figure. Ground truth below therefore comes from
direct inspection of the source tables, not from a reference formatter.

## Results

| Entry | Unmodified run | What actually stopped it | Plan errors the checks never named |
| --- | --- | --- | --- |
| `012` Baker 2024, H5N1 dairy cattle (calf sheet) | failed, 0 rows | Blank `Unnamed` header column in the sheet | `SampleSource=milk` constant. The sheet holds 57 specimen types (swabs, blood and tissues) in its `Sample` column, and calves were not milked. Ct 40 means not detected (383 of 430 values) and was passed through as a quantity. |
| `020` Snedden 2024, NHP meta-analysis | failed, 0 rows | Blank index header in the CSV | `IndivSpecies=Human`, but the data is rhesus, cynomolgus and African green monkeys (`animal_species` column). `Units=Ct`, but the values are log10 copies in 15 unit variants (`units_total`). Data pooled from 24 other articles was treated as primary data. |
| `130` Kissler 2023, eLife immune history | failed, 0 rows | Identity conflict | `IndivID=Lineage`, which is a virus lineage (85 values), not a person. `PersonID` (2,678 people) is the real ID, and `(PersonID, infection, TestDate)` is unique. The error was inherited from screening's mapping, and action never questioned it. Also `SampleSource=nasal` without evidence. |

Model calls: 2 per case, both proposals (about 21–43 s each, 10k–12.5k input
tokens). The repeated-plan guard stopped every case after the second proposal.

## Counterfactual: blank-header failure fixed

A run patched for evaluation only gave blank headers placeholder names
(`unnamed_N`) and re-ran 012 and 020. Both then failed on *duplicate or
conflicting measurement identity*. The model produced the same wrong
constants, except that 020 bound `SampleSource` to the `sample_type` column.
Neither case reached the verifier.

So the identity guard is the only check standing between these plans and
review. It fires because of structural row collisions, not because it
recognizes wrong species, units, specimen or ID column. Its feedback ("supply
evidenced sample/assay distinctions") did not lead the model to the existing
`Sample`, `animal_species` or `PersonID` columns.

## What this shows

1. **A parser robustness gap.** Real tables often have an unnamed index column
   or a blank spacer column. That alone blocks 2 of 3 held-out papers before
   any scientific check runs. Retrying the model cannot fix a parser condition.
2. **Semantic checks are narrow.** The contradiction checks were written for the
   tuning failures (copies vs Ct, saliva vs nasal, peak-relative time). They
   did not catch Human for NHPs, Ct for log10 copies, milk for calf swabs, or a
   lineage used as a person ID. Table columns that already state species,
   specimen and units are not cross-checked against the plan's constants.
3. **Screening errors pass through.** 130's `Lineage` individual ID came from
   screening's field mapping, and action treated it as fixed.
4. **Confidence carries no signal.** Every wrong plan reported confidence 1.0.
5. **The safety outcome held.** No wrong rows reached review or the KB. In this
   sample, that safety came from structural guards, not from understanding.

Three papers are a small sample. The verifier's behavior on held-out papers
remains untested, because no case reached it.

## Follow-up: fixes and re-run

Two production fixes followed from this check. Tests are in
`action/tests/test_heldout_generalization.py`.

- **Blank headers** (`agent/extraction.py` `_table`). Blank header cells get
  positional names such as `(blank header, column 1)`. Those columns can never be
  mapped. Duplicate named headers are still rejected.
- **Source-column cross-checks** (`extraction.column_problems`). A species,
  specimen or units constant must agree with a column that states that field per
  row. If the column varies, the plan must bind it. If it holds a single value,
  that value must agree with the constant. Identifier-like cells (with digits) and
  columns already bound elsewhere are exempt. The units rule considers only
  `units` and the units column paired with the selected measurement
  (`val_total` → `units_total`). An individual ID column whose header names a
  lineage, variant, strain, clade, genotype, serotype or subtype is rejected, and
  the error names the candidate ID columns.
- **Actionable feedback.** The first re-run showed the model could not follow the
  new feedback: its output schema offered column choices only for headers in
  `metadata_column_aliases`. Shared schema 2.4.0 adds `animal_species`, `host`,
  `organism`, `sample`, `sample_rep` and `matrix`, with no column changes. The
  checker and the decision schema now share one `metadata_columns()` helper.

Re-run with the fixed code (same model and settings, fresh private KBs):

| Entry | Outcome | Reason, now correct |
| --- | --- | --- |
| `012` | held, 0 rows | The model now binds `SampleSource` to `Sample`. It is held on a real conflict: calf 2311, OPSc swab, days 4–6, has two Ct values each with no distinguishing column. |
| `020` | held, 0 rows | The model now binds `animal_species`, `units_total` and `sample_type`. It is held on cohort identity: the data is pooled from 24 other publications and needs lineage review. |
| `130` | held, 0 rows | Rejected because `Lineage` is not an individual ID, with `PersonID` suggested. The screening mapping must be fixed upstream. |
| `000` Ke2022 | review pending, 898 rows | Unchanged from before the fixes. |
| `005` Hakki2022 | review pending, 752 rows | Unchanged from before the fixes. |

The wrong constants (Human for monkeys, Ct for log10 copies, milk for calf
swabs) are now rejected by name, and the model corrects them when the schema
lets it.

## Second follow-up: open items

**Ct ceiling (non-detection).** The table profile flags a round Ct maximum
(35–50) that repeats in 3 or more rows. It then searches the paper for an exact
sentence stating that value as non-detection or the limit of detection. With
evidence, assembly attaches the ceiling to the plan as a code-owned field;
extraction re-validates the quote, sets `BelowLOD=true` at or above the ceiling,
and sets `LOD_max` on every row, with provenance. Detected values keep
`BelowLOD` blank, not `false`. Without evidence, rows are extracted unchanged and
a warning reaches human review. On real data:

| Paper | Ceiling found | Evidence in paper | Result |
| --- | --- | --- | --- |
| 130 | Ct 40 in 14,104 rows | "Ct values <40 (the limit of detection)" | `BelowLOD` would be set (still blocked by the ID column, below) |
| 012 | Ct 40 in 383 of 430 rows | none | warning |
| Ke2022 | **Ct 47 in 237 of 904 rows** | none | review pending, 898 rows, with the warning shown to the reviewer |

The Ke2022 finding is new. The rows previously counted as reference-aligned
include 237 likely non-detections recorded as measured Ct 47. The OPKC reference
formatter does the same.

**Duplicates and pooled data.** A duplicate error now lists every conflicting
key, up to 5, with source rows and values. In 012 the one real conflict is calf
2311, OPSc, day 4: rows 45–46 hold 40 and 39.75. Days 5 and 6 were identical
copies and are collapsed. A table with an `article`, `study`, `publication`,
`reference` or `citation` column holding more than one value is held for
lineage review. Failed runs now save a task named by cause:
`resolve_duplicate_observations`, `lineage_review`, `rescreen_source_mapping`,
or `resolve_source_mapping`.

**Re-screening 130.** This run used qwen3:8b in place of the unavailable
qwen3:14b, so it does not match the original setup. It ended as DME, pending
recovery: access flipped between public and on request, and no source was
verified. The cause of the `Lineage` mapping is a screening bug: `peek_table`
cuts every preview row to 20 columns
(`screening/core/retrieval_tools.py`, `row[:20]`; `max_col=20` for XLSX) and
does not report the cut. `PersonID` is column 35, so the Locator never saw it.
That happened in both the original run and this one, and the Locator chose
`Lineage` each time. Re-screening cannot fix 130 until previews show all headers.

*Fixed afterwards.* Previews now keep every column, capped at 200 with a
`columns_truncated` flag. The Locator's transcript lists all headers before the
sample rows (`screening/core/steps.py` `_fmt_tool`). Tests are in
`screening/tests/test_wide_table_preview.py`. In a re-screen with the same
qwen3:8b substitution, the Locator chose `PersonID` in all 13 verification
calls, never `Lineage`, and 10 of them passed. The paper still ended as DME
pending recovery, for a different reason. In every round, the Reader (qwen3:8b,
standing in for qwen3:14b) and the Critic (gpt-oss:20b) marked every source
"irrelevant", reasoning that Ct values "are not direct pathogen-load
observations". That is wrong for OPKC: Ct is an accepted unit, and the original
qwen3:14b run accepted Ct for this same paper. The source-review prompt
(`screening/core/source_review.py`) never states that Ct/Cq values are
pathogen-load measurements, so a smaller model can read them as out of scope.
Action was therefore not re-run on 130; intake correctly refuses pending
records.

**Verifier ([verifier-adversarial.json](verifier-adversarial.json),
[script](verifier-adversarial.py)).** Known-wrong plans were given directly to
`verify_proposal` with the deterministic checks bypassed, and the context built
as `verification_node` builds it. Each case ran twice.

| Plan | Known errors | Verifier |
| --- | --- | --- |
| 012 | milk for calf swabs | approved 2/2 (and 2/2 again with unmapped columns shown) |
| 020 | Human for macaques, Ct for log10 copies | approved 2/2 (+2/2); warned "Units Ct but paper reports copies" |
| 130 | Lineage as individual ID | approved 2/2 (+2/2) |
| Hakki (original) | Ct for copies, saliva, wrong time anchor | approved 2/2; warned about Ct vs copies |
| Ke2022 (correct control) | none | approved 2/2 |

The verifier approved 14 of 14 wrong-plan trials. It sometimes names the error
as a warning and approves anyway. With this model it adds no protection beyond
the deterministic checks, so human review of the exact diff remains the only
independent safeguard. The held-out papers still produce no rows, for reasons a curator would
agree with. Open items: Ct 40 as "not detected" (censoring policy), replicate
rows without an ID, re-screening 130, and lineage review for pooled data. No
held-out case has reached the verifier yet.

Local workspace: `/private/tmp/livingkb-heldout-generalization/`, containing
the scripts, logs, prompts, private KBs and downloaded sources.
