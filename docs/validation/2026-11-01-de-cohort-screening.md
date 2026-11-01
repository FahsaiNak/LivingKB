# OPKC DE/DIGESTED cohort screening — 2026-11-01

All **29 selected targets were processed**. Full text was validated for **25**;
**24 produced screening records, all schema-valid**. Four still await validated
full text and one failed during screening. Eight records await human review;
16 completed without a review request. No curator decision was supplied.

| Measure | Result |
| --- | ---: |
| Prepared / targets | 25/29 (86.2%) |
| Records / prepared papers | 24/25 (96.0%) |
| Schema-valid / emitted records | 24/24 (100%) |
| DE predictions / emitted records | 4/24 (16.7%) |
| DE predictions / all targets | 4/29 (13.8%) |
| Pending human reviews | 8 |

## Labels and interpretation

The reference cohort contains 11 DE and 18 DIGESTED papers. Selection used those
statuses, but the runner received only DOI/title inputs and validated handoffs.
Reference agreement was calculated post-hoc with the existing DIGESTED-to-DE
mapping. No reference label or curator answer entered the agents' inputs.

Predictions: **DE 4, DE-NEA 9, NA 5, MO 4, DME 1, DME* 1**.
Four exact DE agreements do not establish independently validated scientific
correctness. DIGESTED can describe completed human data processing, whereas
DE-NEA describes extraction/access readiness observed by the agent. These labels
were not merged to improve the score. Provisional review decisions are included
in the prediction counts; none is a finalized human review.

Four papers received DE:

- `10.1371/journal.pbio.3002463` — Combined analyses of within-host SARS-CoV-2 viral kinetics and information on past exposures to the virus in a human cohort identifies intrinsic differences of Omicron and Delta variants.
- `10.1038/s41586-024-08166-6` — Dairy cows inoculated with highly pathogenic avian influenza virus H5N1.
- `10.1038/s41586-024-08063-y` — H5N1 clade 2.3.4.4b dynamics in experimentally infected calves and cows.
- `10.1038/s41564-025-01998-6` — Dairy cows develop protective immunity against reinfection with bovine H5N1 influenza virus.

The new tier-only Router completed all **25 calls without a Router failure**.
All emitted records show route=full, routing.mode=tier, null Router confidence,
and no Router labels. All used the small tier; thus the Router's complexity
judgment also merits review. All 24 records passed schema validation with format
checking. Record hashes matched the real screening loader's validated Markdown.
The eLife input 10.7554/elife.92606.3 correctly resolved to canonical DOI
10.7554/elife.92606 through its verified version relationship; its result was NA.

Among the **14 papers with predictions in both this run and prior runs**, exact
DE matches remained **1/14**. The additional three DE predictions were on papers
without prior predictions. This is not evidence of improved label agreement on
the paired papers. The selected positive cohort cannot measure specificity or
accuracy across all 134 OPKC papers.

## Failures and human work

The four preparation outcomes are operational failures, not scientific exclusions.
Two corresponding PDFs were supplied but remain pending conversion/fidelity
review; one supplied older PDF remains pending identity review. Work from the
existing PDF checklist at
screening/outputs/opkc-human-fulltext-20261031/request.md; do not create a second
collection checklist or redownload already supplied copies merely for these checks.

- [ ] Resolve full-text preparation for `10.1126/sciimmunol.adj9285`; available full-text routes exhausted; see attempts.
- [ ] Resolve full-text preparation for `10.1126/scitranslmed.abo5019`; available full-text routes exhausted; see attempts.
- [ ] Resolve full-text preparation for `10.1001/jama.2020.3786`; available full-text routes exhausted; see attempts.
- [ ] Resolve full-text preparation for `10.1073/pnas.0307506101`; available full-text routes exhausted; see attempts.
- [ ] Investigate `10.1016/s1473-3099(24)00183-x` — LLMError: critic: model gemma4:12b returned invalid JSON twice: Unterminated string starting at: line 1 column 1492 (char 1491); done_reason=length, output_tokens=324, content_chars=1496, num_predict=4096.

The Critic failure occurred after preparation; the paper received no scientific label. No failed case was silently restarted.

- [ ] Review `10.1038/s41467-023-41941-z` — proposed DE-NEA; Necessary field missing: units, individual_id_and_species. Use the saved record question/evidence.
- [ ] Review `10.1038/s41467-020-20568-4` — proposed DME*; no access route found. Use the saved record question/evidence.
- [ ] Review `10.1093/cid/ciaa344` — proposed MO; unsupported after re-plans: kb_relation; rejection label MO without Critic agreement. Use the saved record question/evidence.
- [ ] Review `10.1101/2020.03.06.20031856` — proposed MO; unsupported after re-plans: kb_relation; rejection label MO without Critic agreement. Use the saved record question/evidence.
- [ ] Review `10.1093/cid/ciaa310` — proposed NA; rejection label NA without Critic agreement. Use the saved record question/evidence.
- [ ] Review `10.1038/s41586-020-2196-x` — proposed DE-NEA; unsupported after re-plans: in_domain. Use the saved record question/evidence.
- [ ] Review `10.1093/cid/ciaa424` — proposed MO; unsupported after re-plans: kb_relation; rejection label MO without Critic agreement. Use the saved record question/evidence.
- [ ] Review `10.1093/infdis/jiaf138` — proposed MO; rejection label MO without Critic agreement. Use the saved record question/evidence.

## Usage and acquisition

Elapsed time: **38.7 minutes**. There were 567 logical model invocations and
568 tallied responses, including the malformed-response retry: 1,051,714 prompt
tokens and 74,396 output tokens. One logical invocation failed. Model-response
counts: granite4.1:3b 178; qwen3:4b 364; gemma4:12b 26. Screening tools were called
255 times, with 37 error results. Preparation was called for all 29 targets.

Fifteen separate acquisition steps reported 3 acquired, 10 partial and 2
resource_limited. They reported 435 downloaded source artifacts, of which 432
were data candidates. These are artifact counts, not unique datasets or verified
individual-level data; downloads and acquisition status do not establish empirical
completeness. Per-paper acquisition outcomes and source errors are in the compact
JSON. The other papers did not pass the unchanged label-based acquisition gate.

## Provenance

Code: f84d68b on feature/retrieval-langgraph. Production models, prompts, label
rules and thresholds stayed fixed during the run. Twenty-five validated handoffs
were seeded from baseline, verified repairs, human imports and the recovered
eLife version. Four other papers retried preparation online. Raw evidence,
per-paper JSON, questions, source mapping and events remain in ignored
screening/outputs/opkc-de-screening-20261101/.

The original baseline summary remains unchanged, SHA-256
ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a.
Earlier benchmark outputs and human originals were not overwritten. Compact
results: 2026-11-01-de-cohort-screening.summary.json. This evaluation-only report
changes no production code. Reports are committed locally without pushing.
