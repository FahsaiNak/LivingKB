# Revised access-policy screening of 29 OPKC papers — 2026-11-01

The run completed all **29 targets** and produced **25 schema-valid screening
records with no model-stage failures**. Four papers still await validated full
text. Predictions were **21 DME, 3 MO and 1 NA**: **no DE or DE-NEA**.
All 21 DME decisions require human review. No curator answers or author messages
were supplied. Technical completion and valid JSON do not establish useful
scientific screening performance.

| Measure | Result |
| --- | ---: |
| Prepared / selected targets | 25/29 (86.2%) |
| Records / prepared papers | 25/25 (100%) |
| Schema-valid / emitted records | 25/25 (100%) |
| Screening failures | 0 |
| Pending human reviews | 21 |
| Contact-author tasks | 0 |
| Exact mapped DE agreement / predictions | 0/25 (0%) |
| Exact mapped DE agreement / targets | 0/29 (0%) |

## What the verifier actually accomplished

The agents called verify_data_access **7 times across 5 papers**. One call
verified a relevant spreadsheet preview; six remained unverified. Twenty of the
25 screened papers never called this tool. Thus the guard prevented unsupported
public-access decisions but the agents did not reliably complete the verification
work. It is not enough to add the tool and ask the model to remember to use it.

The verified case was **Savela, 10.1128/jcm.01785-21**: SI_Fig_4A_data.xlsx,
Sheet1, with mapped Participant, Days Post-Enrollment and Viral Load N1
(copies/mL). Its 11-row preview demonstrates repeated mapped measurements and the
retained file hash was independently rechecked. Access is correctly recorded as
verified/public; the recommended method is read_spreadsheet, preview_verified.
The paper still received DME because the Reader marked time reference, units,
assay, study identifier and individual IDs/species missing. Some of those claims
need reconciliation with the spreadsheet header and paper. This is a cross-agent
information gap, not a failure to download or preview that particular dataset.

The other six verification attempts failed because of a nonexistent worksheet,
invented/non-acquired filenames, a preview without repeated individual
measurements, a missing named table/figure, or an unsupported supplementary PDF
preview. The pooled mosquito preview appropriately did not demonstrate repeated
individual kinetics. There were **no figure-caption verification successes** and
no visually verified digitization methods in this run.

Ten records retain an issue stating that a public claim lacked a cited relevant
preview; two retain an issue about a public-data declaration requiring inspection
before a contact conclusion. These issue counts include records whose scientific
exclusion rule takes priority; they are not twelve independent download failures.
No downloaded-file count was treated as proof of empirical dataset completeness.

## Comparison with the previous run

The previous tier-only run emitted 24 records, including four DE, with one
screening failure. The revised run emits 25 records with zero screening failures,
but no DE decisions. On the **24 paired papers with predictions in both runs**,
exact DE agreement changed from **4/24 to 0/24**. The one recovered model-stage
case is DME, not a confirmed DE recovery.

All targets were selected because their human reference was DE or DIGESTED. The
existing mapping DIGESTED to DE was applied only post-hoc. Neither human labels
nor curator answers entered the screening process. Exact agreement measures
workflow-status agreement, not independent scientific correctness. This positive
29-paper cohort cannot establish specificity or whole-134-paper accuracy. The
three MO and one NA predictions should not be assumed correct just because they
completed without a review request.

## Validation, usage and acquisition

All 25 records passed schema 1.1 with format checking, preserved their validated
Markdown hashes, and used tier-only routing and the full path with no Router
labels/confidence. Every DME has review.required=true; no new DME* was emitted.
One extraction-source file hash was rechecked. The 21 generated curator-review
checkboxes match the JSON task counts. There are no contact tasks because no
paper ended with DE-NEA.

Verified version relationships were retained: eLife input
10.7554/elife.92606.3 resolved to 10.7554/elife.92606, and preprint
10.1101/2020.03.06.20031856 resolved to 10.1016/j.micinf.2020.05.008. These are
recorded source changes, not DOI identity failures.

Elapsed time: **35.7 minutes**. There were 748 logical model invocations and
748 tallied responses, 1,348,795 prompt tokens and 99,236 output tokens, with
zero failed invocations. Router calls: 25, all successful. All emitted records
used the small tier. There were 377 screening-tool calls and 82 error results;
error results include unsuccessful searches, section lookups and file/worksheet
selection mistakes, not 82 distinct failed papers.

Twenty-one acquisition results reported 3 acquired, 16 partial and 2
resource_limited; 601 source artifacts and 597 data candidates were reported
downloaded. Those are artifact counts, not unique, eligible or fully extracted
datasets. Acquisition outcomes remain separate from screening decisions.

## Human work and next implementation findings

Use the generated checkable tasks in:
`screening/outputs/opkc-access-policy-screening-20261101/run/human_tasks.md`.
They contain each paper's saved question and reasons. PDF collection remains in
`screening/outputs/opkc-human-fulltext-20261031/request.md`; no competing PDF
collection checklist was created.

The following are findings for follow-up, not changes made during this run:

- [ ] Make relevant-source inspection an explicit workflow obligation, rather than relying on the Locator to elect to call the verifier.
- [ ] Expose actual acquired filenames, sheet names and headers before asking for column mappings; avoid invented filenames and default Sheet1 assumptions.
- [ ] Reconcile Reader required-field claims with verified Locator previews, starting with Savela.
- [ ] Review the 21 DME tasks and the three MO/one NA exclusions against source evidence and intended inclusion criteria.
- [ ] Resolve the four outstanding preparation cases through the existing PDF/conversion/identity work.

## Provenance and preservation

Code c53d42b, branch feature/retrieval-langgraph. Models, prompts, rules and
thresholds remained unchanged while running. The copied inbox held 26 retained
loader-verified source artifacts corresponding to 25 previously prepared targets;
the extra artifact reflects earlier publication-version resolution. Four other
targets retried preparation. A setup artifact-count assertion was corrected in
provenance without restarting or duplicating the benchmark.

Raw per-paper outputs, events, acquisition results and provenance are in
`screening/outputs/opkc-access-policy-screening-20261101/`. Compact per-paper
outcomes, access/method evidence, reviews and prior predictions are in
`2026-11-01-access-policy-screening.summary.json`.
The original 134-paper summary remains SHA-256
ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a.
Earlier benchmark outputs and uploaded PDFs were not rewritten. No production
code was changed for this report. Report files are committed locally; no push.
