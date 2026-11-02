# Required-inspection screening: 29-paper OPKC cohort

The run completed all **29 selected targets**, producing **25 schema-valid
records** with **zero preparation-to-screening/model-stage failures** among the
25 prepared papers. Four targets still await validated full text. Predictions
were **3 DE, 15 DME, 5 MO and 2 NA**, with no DE-NEA or DAI. **Sixteen records
await human review**: all 15 DME plus one MO with a figure-method review.
No human review was finalized and no author messages were sent.

| Measure | Result |
| --- | ---: |
| Preparation coverage | 25/29 (86.2%) |
| Emitted records / prepared papers | 25/25 (100%) |
| Schema 1.2 validity, including formats | 25/25 (100%) |
| Exact mapped DE agreement / predictions | 3/25 (12.0%) |
| Exact mapped DE agreement / selected targets | 3/29 (10.3%) |
| Pending reviews / finalized human reviews | 16 / 0 |
| Full-text preparation failures / screening failures | 4 / 0 |
| Contact-author tasks | 0 |

JSON validity, scientific correctness, agreement with human workflow labels and
end-to-end coverage are separate measures. All 29 targets were selected from
reference DE/DIGESTED papers; DIGESTED was mapped to DE only after screening with
`desk.evaluate_predictions`. This positive cohort cannot estimate specificity or
accuracy over the full 134-paper OPKC desk. Neither references nor curator
answers were provided to agents.

## What improved

All 25 screened papers now attempted `verify_data_access`, compared with five in
the previous access-policy run. There were **95 calls**: **24 verified table/file
previews, seven caption-only figure locations and 64 unverified attempts**.
Thirteen papers had at least one successful preview or caption-location check.
These counts include repeated calls; they are not unique complete datasets.

The three new DE decisions were:

| DOI | Verified source and mapped fields |
| --- | --- |
| 10.1038/s41564-022-01105-z (Ke) | Supplementary XLSX, `data_samples`: `Ind`, `Time`, `Saliva_Ct` |
| 10.1016/s2213-2600(22)00226-0 | `trajectories.csv`: `participant`, `day`, `copy` |
| 10.1128/jcm.01785-21 (Savela) | Two XLSX previews including participant, enrollment/first-positive time and viral-load headers |

All three passed recorded field-quote checks, received Critic review and were
automatically accepted without a curator answer. They remain model decisions,
not independently adjudicated scientific findings or completed data extraction.
The source previews support a downstream extraction handoff; the report does not
claim that every cell, time anchor or scientific interpretation was validated.

All 25 papers have paired previous predictions. Of the previous **21 DME**,
**three became DE, fifteen remained DME and three became MO**. The other changes
were two MO remaining MO, one MO becoming NA and one NA remaining NA. Thus exact
mapped DE agreement increased **0/25 to 3/25** on the same prediction cohort.
The additional MO/NA decisions are disagreements with the positive reference,
not evidence of improved performance. Pending reviews decreased from 21 to 16.

## What remains unresolved

Fifteen DME papers still have missing fields, uncertain data existence/access or
unresolved scientific decisions. Even a verified source does not automatically
resolve the Reader: for example the sequential-infections paper retains missing
time/load/assay fields, and DOI 10.1038/s41586-024-08166-6 retains missing units
after six successful verification calls. Puhach still has no successful relevant
preview and retains rejected field evidence. The compact JSON lists each gap.

The audit found **three cases with fewer than two replans and final missing
fields**. The Critic changes scientific facts after the earlier exclusion path,
and the graph proceeds to the review gate rather than restarting field
reconciliation:

- 10.1101/2020.03.06.20031856: granularity changed; the verifier proposed MO,
  then the gate escalated to DME without Critic agreement for exclusion.
- 10.1093/cid/ciaa424: the same exclusion-to-review pattern, with missing fields
  and a caption-only figure method review.
- 10.1101/2020.03.09.20032896: empirical status changed to new data; final
  required-field gaps went directly to DME review.

This limits the promise that every newly relevant missing field receives the
full retry allowance. The gaps were preserved for human review; no running
policy, output or graph was changed to improve this benchmark retrospectively.

The four full-text failures remain 10.1126/sciimmunol.adj9285,
10.1126/scitranslmed.abo5019, 10.1001/jama.2020.3786 and
10.1073/pnas.0307506101. Exhausted routes do not prove that no full text exists.
Existing supplied-PDF identity/conversion issues remain separate from screening.

## Audit and resource use

All 25 records passed schema/format checks, Markdown hashes, tier-only/full-path
routing with no Router labels/confidence, actual inventory source IDs, actual
verified worksheet/column checks, and required-field quote/reference checks where
reconciliation was applicable. Inspection preceded the first verifier in every
record. Each used at most six previews and two mapping attempts. All DME records
require review; none contains a curator answer. The retry exceptions above are
the only failed checks in the compact audit.

The run inspected **141 bounded previews**. Fifteen inventories were explicitly
budget-limited; ten completed their bounded procedure. Final inventory statuses
include 298 budget-limited entries, 475 unsupported formats, 424 duplicates,
seven inaccessible entries and two unpreviewable entries. These counts describe
source/sheet entries, not distinct papers or missing datasets. Twenty-three
mapping errors remained recorded. A completed inspection is not exhaustive
retrieval or independent scientific relevance verification.

**400 acquired artifact hashes** from returned acquisition summaries and **57
unique preview/handoff file hashes** were independently rechecked with no
mismatch (the sets overlap). Mandatory catalogs reported four acquired, seventeen
partial and four resource-limited acquisitions. Runner-level acquisition fields
report two acquired, fifteen partial, one resource-limited and eleven not-run
(including four unprepared entries); those optional fields omit some earlier
inspection acquisitions and must not be interpreted as eleven papers with no
acquisition attempt.

There were **877 model responses**, **1,810,907 prompt tokens** and **207,719 output
tokens**; all 877 observed invocations completed, with no model/tool exceptions.
Models: granite4.1:3b 181, qwen3:4b 679, gemma4:12b 17. The previous run used 748
responses, 1,348,795 prompt tokens and 99,236 output tokens. Recorded screening
tools: **611 calls**, including 120 `peek_table`, 95 `verify_data_access`, 54
`read_required_context` and 31 `list_data_sources`; the JSON gives the full
breakdown. Unverified tool results remain failures to establish evidence even
when the call completed normally.

Extraction recommendations retained in handoffs were 15 read-CSV, nine
read-spreadsheet and seven digitize-figure entries, including repeat sources.
Figure methods remain **suggested/caption_only** and need visual confirmation.
Structural previews do not establish complete extraction, patient identity,
clinical relevance or correct day-zero interpretation by themselves.

## Human work and provenance

Use the generated [checkable screening/review tasks](../../screening/outputs/opkc-required-inspection-screening-20261101/run/human_tasks.md).
The existing [PDF collection checklist](../../screening/outputs/opkc-human-fulltext-20261031/request.md)
remains the sole PDF request list. The report creates no competing collection
checklist and sends no author contact.

Implementation: `eef0bc0d325d9740b3579386c10fbf697d98fb8e`, branch
`feature/retrieval-langgraph`. The separate run preserved all previous outputs,
models, rules and thresholds, seeding 26 loader-verified artifacts for 25
previously prepared targets plus four unresolved desk targets. Verified eLife
canonical and preprint-to-publication DOI chains were retained. Original 134-paper
summary SHA256 remains unchanged:
`ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.
