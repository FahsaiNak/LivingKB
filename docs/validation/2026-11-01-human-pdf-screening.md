# Screening of 23 human-supplied full texts — 2026-11-01

The run completed all **23 preparation attempts**, producing **21 screening JSON
records, all schema-valid**, with **11 pending human reviews** and **2 screening
failures**. Ten records completed without a pending review. Valid JSON does not
establish that the scientific screening decision is correct.

| Measure | Result |
| --- | ---: |
| Prepared full texts / selected cohort | 23/23 |
| Screening records / selected cohort | 21/23 (91.3%) |
| Schema-valid records / emitted records | 21/21 (100%) |
| Records awaiting human review | 11 |
| Screening failures | 2 |
| Mapped-label matches / comparable predictions | 1/18 (5.6%) |
| Mapped-label matches / eligible cohort entries | 1/20 (5.0%) |
| Reference labels outside existing mapping | 3 |

## Interpretation

The existing mapping changes DIGESTED to DE and recognizes DE, DE-NEA, DME, NA,
MO and DAI. It leaves IDED and MA unmapped. Reference labels were loaded only
for this post-hoc analysis, after the run completed; agents and curator received
none. The 18 comparable predictions include provisional decisions awaiting
review. Agreement is poor: many reference DME entries were assigned NA. The
record distribution is NA: 16, MO: 3, DE-NEA: 2. These are proposed results,
not human-approved exclusions. This selected cohort is not a representative
accuracy estimate or a consolidated rerun of all 134 OPKC papers.

## Validation and resource use

Completion was confirmed by run_completed and 23 saved summary entries. All 21
records passed the JSON schema with format checking; their DOIs matched their
rows and curator fields remained null. Preparation had no failures. No prompts,
models, thresholds, reference mapping or production code were changed.

The run took 43.9 minutes. Observed usage: 594 logical model invocations,
596 tallied model responses (including malformed-response retries), 1,035,777
prompt tokens and 87,470 output tokens. Two logical invocations failed. There
were 326 screening-tool calls and 78 error results: 47 searches with no match,
26 absent-section requests, 3 table previews missing a file argument, and 2
repository/table requests whose sources were not linked to the paper. These
counts are tool results, not 78 distinct paper failures. Preparation was called
23 times; the separate acquisition step ran for 2 papers.

## Data acquisition

Both acquisition results were partial. DOI 10.1038/s41564-024-01668-z yielded six
supplementary source artifacts: three PDFs, two XLSX files and one DOCX. Their
contents and empirical eligibility remain unverified; downloads alone do not
prove recovery of the required data. One other candidate host was unsupported
and the article-PDF URL returned HTML. DOI 10.1093/cid/ciac510 yielded no files
because its source page returned HTTP 403. Acquisition was not run for the other
21 papers under the unchanged workflow's label-based gate; this run therefore
does not test data retrieval for every accessible paper.

## Human review tasks

Each checkbox refers to the saved question and evidence in that paper's JSON
record. No curator answer has been supplied. The PDF collection checklist stays
at screening/outputs/opkc-human-fulltext-20261031/request.md.

- [ ] Review `10.7326/m20-1495` — proposed NA; unsupported after re-plans: granularity; rejection label NA without Critic agreement.
- [ ] Review `10.1093/cid/ciaa344` — proposed NA; unsupported after re-plans: kb_relation; rejection label NA without Critic agreement.
- [ ] Review `10.1093/cid/ciaa424` — proposed NA; unsupported after re-plans: kb_relation; rejection label NA without Critic agreement.
- [ ] Review `10.1016/j.antiviral.2004.04.005` — proposed NA; rejection label NA without Critic agreement.
- [ ] Review `10.1056/nejmoa2116154` — proposed NA; changed without new evidence: data_exists; rejection label NA without Critic agreement.
- [ ] Review `10.1093/cid/civ909` — proposed NA; rejection label NA without Critic agreement.
- [ ] Review `10.1111/j.1469-0691.2010.03399.x` — proposed NA; rejection label NA without Critic agreement.
- [ ] Review `10.1093/cid/ciaa638` — proposed NA; rejection label NA without Critic agreement.
- [ ] Review `10.1093/cid/ciq028` — proposed NA; rejection label NA without Critic agreement.
- [ ] Review `10.1093/infdis/jiab337` — proposed NA; rejection label NA without Critic agreement.
- [ ] Review `10.1016/s0140-6736(09)62126-7` — proposed NA; unsupported after re-plans: kb_relation; rejection label NA without Critic agreement.

## Screening failures to investigate

- [ ] Investigate `10.1016/j.antiviral.2020.104763` — LLMError: critic: model gpt-oss:20b returned invalid JSON twice: Expecting value: line 1 column 1 (char 0); done_reason=stop, output_tokens=141, content_chars=0, num_predict=2048
- [ ] Investigate `10.1016/j.epidem.2025.100843` — LLMError: router: model granite4.1:3b returned invalid JSON twice: Unterminated string starting at: line 216 column 20 (char 19659); done_reason=length, output_tokens=4096, content_chars=19665, num_predict=4096

No failed paper was automatically restarted or scientifically excluded. The
critic returned empty content twice for the first failure; the router exceeded
its JSON response budget for the second.

## Provenance and saved outputs

Branch: feature/retrieval-langgraph. Execution commit:
ee6ca5aa0f07a8994aa7046c0054feedae890c5a. Full outputs, per-paper questions,
events and console log are in
screening/outputs/opkc-human-screening-20261101/. The label-free desk used only
the 23 validated imports from the human-fulltext inbox. Compact per-paper results
and metrics are in 2026-11-01-human-pdf-screening.summary.json.

The original 134-paper benchmark summary remains unchanged, SHA-256
ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a.
Uploaded PDFs were read through their validated handoffs; this screening run did
not edit the originals. No new code tests were needed for this evaluation-only
report. Reports are committed locally; nothing was pushed.
