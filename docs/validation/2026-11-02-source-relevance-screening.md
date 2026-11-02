# OPKC source-relevance screening — 2 November 2026

The approved run completed all **29 selected desk entries** at 19:27 UTC (12:27 MST), using committed implementation `656f658` and its saved production configuration. It produced **15 screening records from 25 prepared papers**; **10 prepared papers failed screening**, and **4 still need full text**. No run was restarted or model/prompt/rule changed.

| Outcome | Count |
|---|---:|
| Prepared full text, hash verified | 25/29 (86.2%) |
| Final screening JSON records | 15/29 (51.7%); 15/25 prepared (60.0%) |
| JSON schema 1.4 + format validity | 15/15 |
| Model labels | DE 4; DME 9; MO 1; NA 1 |
| Automatically screened / pending curator review | 5 / 10 |
| Screening failures / awaiting full text | 10 / 4 |
| Finalized human decisions / author-contact tasks | 0 / 0 |
| Post-hoc mapped OPKC agreement | 4/15 predictions (26.7%); 4/29 targets (13.8%) |

This is a positive-only cohort of 18 OPKC DIGESTED and 11 DE papers. DIGESTED maps to DE for evaluation only. These numbers are not full-134 accuracy, and JSON validity does not establish label correctness. Reference labels and curator answers were never supplied to the agents; the desk was label-free.

## DE predictions and independent scientific check

| Paper DOI | Prediction / disposition | Selected source |
|---|---|---|
| `10.1038/s41564-022-01105-z` (Ke) | DE, screened | XLSX `data_samples` and CSV; `Ind`, `Time`, `Saliva_Ct` |
| `10.1038/s41467-023-41941-z` | DE, screened | `ct_dat_refined.csv`; `PersonID`, `TestDateIndex`, `CtT1` |
| `10.1128/jcm.01785-21` (Savela) | DE, screened | `SI_Fig_4E_data.xlsx`, Sheet1; `Participant`, `Days Post-Enrollment`, `Adjusted Viral Load N1 (copies/mL)` |
| `10.1371/journal.pbio.3002463` | DE proposal, pending review | Fig 3 caption only; **independent source assessment rejects this as evidence of observed individual trajectories** |

The first three have source-specific table evidence supporting the selected measurements. This checks the handoff and preview, not a complete extraction into the OPKC schema. The PBIO caption explicitly describes fitted covariate-level trajectories and 10,000 simulated trajectories. Reader and Critic nevertheless marked it relevant. It agrees with OPKC's paper label but does **not** independently substantiate the selected extraction route. Its pending review must remain open. This corrects the earlier partial description of four agreeing DE predictions: only three currently have supported tabular handoffs.

The same scientific audit found three inappropriate figure handoffs for `10.1126/science.abi5273`: first-positive distributions and posterior estimates do not establish observed individual longitudinal trajectories. That paper remains DME. Exact quotes and agreement between models did not prevent these semantic errors. All four figure methods remain suggested/caption-only; no visual confirmation or human approval was fabricated.

## Runtime failures and preparation

All ten screening failures report **empty model output after the existing two-attempt JSON retry**, in Reader/Locator `qwen3:4b` calls. Twenty logical model-failure events occurred because both owners failed for each affected paper. There is no evidence here establishing the underlying service/resource cause; these are not paper-access or label decisions. Failed DOIs:

`10.1038/s41467-025-61553-z`, `10.1038/s41564-025-01998-6`, `10.1371/journal.ppat.1012171`, `10.1093/cid/ciaa344`, `10.1101/2020.03.06.20031856`, `10.1093/cid/ciaa310`, `10.1038/s41586-020-2196-x`, `10.1093/cid/ciaa424`, `10.1101/2020.03.09.20032896`, `10.1093/infdis/jiaf138`.

Four full-text failures remain: `10.1126/sciimmunol.adj9285`, `10.1126/scitranslmed.abo5019`, `10.1001/jama.2020.3786`, `10.1073/pnas.0307506101`. Exhausted tested routes do not prove no accessible copy exists. Existing PDF collection stays solely in [request.md](../../screening/outputs/opkc-human-fulltext-20261031/request.md).

Verified preparation chains preserve eLife `.3` → canonical `10.7554/elife.92606`, and preprint `10.1101/2020.03.06.20031856` → publication `10.1016/j.micinf.2020.05.008`; neither is treated as an identity mismatch. Provenance records 26 retained loader-verified artifacts for 25 prepared targets.

## Validation and bounded recovery

All 15 records pass schema/formats, tier-only/full-path routing with no Router labels and null confidence, mandatory inspection, authentic selected table headers/worksheets, content/source hashes, assignment-plan quote checks and retry bounds. All nine DME records are pending review; no record contains a finalized curator answer. No field was marked assignable in this run; retained optional plans have valid quote references, which alone cannot prove an identity plan is scientifically sufficient.

The audit checked 25 prepared content hashes, 578 acquired-file hashes, 12 distinct verification/handoff file paths, 188 essential-field evidence quotes and 167 expanded source-evidence IDs. Independent artifact reads confirmed selected headers for all 16 successful table-verification calls. All relevant accepted source-review IDs resolve to their exact supplied quote/reference and selected source. One DME paper, `10.1016/s1473-3099(24)00183-x`, retained `__no_evidence_available__` placeholders in six rejected Reader/Critic assessments; those were marked irrelevant and never accepted into the handoff. Thus all-schema validity must not be described as all evidence attempts being valid.

Across completed records: 111 previews, 23 extra previews in 13 recovery passes across seven papers; each pass added at most two, total extras at most four per paper, row offsets at most 500, and at most two replans. Recovery context reads: **15**, with **26** new snippet hits relative to earlier logged context. Six papers reached the replan cap; one stopped after no new preview/context evidence. Ten inspection inventories were budget-limited; five complete. There were **24** recorded mapping errors; invalid mappings did not become verified headers.

Twenty distinct source interpretations were assessed: 13 relevant and seven irrelevant, with two Reader/Critic disagreements rejected. No paper reached the 12-attempt source-review cap. Structural verification results were 16 verified, four caption-source-verified and 49 unverified calls. The cattle `10.1038/s41586-024-08166-6` had three clinical milk-score/weight candidates rejected and remains DME; **no clinical milk-score proxy entered a handoff**. The earlier six-candidate check was a separate smoke test, not this run.

Post-Critic reconciliation is present before subsequent verification in every applicable final trace; defense/final-Critic events are scoped consistently to their cycle. This run does not demonstrate a successful post-Critic replan recovery: the bounded recovery cases primarily terminate unresolved. Structural previews and exact quote provenance still require independent scientific interpretation.

## Comparison, usage and human work

Among the **15 paired predictions** available in both runs, DE increased from 3 to 4: two retained DE, one DME→DE, one MO→DE, and one DE→DME. Six retained DME, two MO→DME, one DME→MO and one NA retained. The prior full run had 25 predictions; ten now failed screening, so comparing 4/15 directly with 3/25 exaggerates improvement. The current nine-essential-field/schema changes and MO=modeling-only definition also differ from the prior run; this is not a pure source-review ablation. The DME→DE gain is sequential infections; the MO→DE PBIO result has the scientific caveat above.

Logged model calls including internal retries/failures: **661** (606 successful logical completions, 20 failed logical completions); 1,640,246 prompt tokens and 192,537 output tokens. Per-model calls: granite4.1:3b 175, qwen3:4b 461, gemma4:12b 25. Source-review logical completions: 14 Reader and 14 Critic. Screening tools completed **435** calls: peek_table 104, verify_data_access 69, read_section 62, read_required_context 52, kb_lookup 46, find_data_links 28, list_sections 27, list_repo_files 24, list_data_sources 20, search_paper 3. Model usage uses the last cumulative total per paper, including failed papers, not a sum of cumulative snapshots.

Acquisition outcomes across 29 targets: acquired 3, partial 8, resource_limited 2, not_run 16. These describe acquisition operations, not screening correctness or complete data extraction. Originals and previous runs were preserved. The original 134-paper summary SHA256 remains `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.

- [ ] Review the ten generated curator tasks in [run/human_tasks.md](../../screening/outputs/opkc-source-relevance-screening-20261102/run/human_tasks.md), especially PBIO Fig 3 and the Science aggregate figures.
- [ ] Diagnose the empty local-model responses before planning a separate, explicitly tracked retry of the ten failures. This run was not restarted.

Full per-paper outcomes and audit counts: [compact JSON](2026-11-02-source-relevance-screening.summary.json). Original records/evidence are in [run/summary.json](../../screening/outputs/opkc-source-relevance-screening-20261102/run/summary.json); prepared Markdown/metadata are in [inbox](../../screening/outputs/opkc-source-relevance-screening-20261102/inbox). The report and compact results are committed locally; raw outputs remain Git-ignored and need to be sent separately to collaborators. No author messages were sent.
