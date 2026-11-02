# OPKC memory-safe retry — 2 November 2026

**All ten previously failed papers now have screening records.** The staged retry finished at 14:57 MST (21:57 UTC), using implementation `a70936e`. There were no terminal model-call, screening or preparation failures. However, the predictions are **nine DME and one NA**, so runtime recovery has not solved the scientific screening disagreement.

| Measure | Result |
|---|---:|
| Previously failed targets / prepared / records | 10 / 10 / 10 |
| Schema 1.4 + formats valid | 10/10 |
| Model labels | DME 9; NA 1; DE 0 |
| Pending curator reviews / finalized decisions | 9 / 0 |
| Author-contact tasks | 0 |
| Mapped OPKC agreement, post-hoc | 0/10 (all ten references map to DE) |
| Failed-paper recovery coverage | 10/10 (100%) |

Reference labels were used only after execution. Inputs were a label-free desk selected from the ten `screening_failed` entries, with eleven verified handoff artifacts for ten targets, including the verified preprint-to-publication replacement. Models, scientific prompts, schemas, screening rules and thresholds match the source run. Runtime changes serialize calls within the screening process, use `keep_alive=0`, and provide bounded unload/retry plus a stop on unrecovered backend failure. No global Ollama settings changed.

## Runtime and preservation

The first target (`10.1038/s41467-025-61553-z`) completed as DME/pending review. The stage driver checked schema/formats, paper integrity and zero models resident afterward before resuming the other nine. Its original `000.json` SHA256 remains `eb9aad2eb38a0bb21e6399829623fa7308a4fa402fcf503759553b98b847bc1e`; it was reused, not screened twice. The two `run_completed` events correspond to pilot and resumed stages, not two full retries.

Ollama server logs from retry start through audit show **zero insufficient-memory or compute-error entries** and a maximum logged loaded-runner count of **one**. This supports the memory mitigation for this run; it is not a continuous OS memory measurement or proof against interference from other processes. Events contain zero failed logical model calls. Internal structured-output retries still occurred; raw HTTP responses and an explicit recovery-counter trace were not archived.

The source-run summary SHA256 remains `3193996a2abc68a3e1fc131f5656c2df4428857599dfdd167b5828a0173c31b9`. The original 134-paper baseline remains `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`. Original PDFs and all earlier runs were preserved.

## Per-paper outcomes

| Requested DOI | Model label | Principal unresolved issue / rule |
|---|---|---|
| `10.1038/s41467-025-61553-z` | DME | Pathogen and Biomarker evidence still missing after retries. |
| `10.1038/s41564-025-01998-6` | DME | Public-access claim lacks a supported source preview/relevance review. |
| `10.1371/journal.ppat.1012171` | NA | Model concludes no individual longitudinal kinetics; not independently established by JSON validity. |
| `10.1093/cid/ciaa344` | DME | Critic disagreement about granularity prevents finalizing exclusion. |
| `10.1101/2020.03.06.20031856` | DME | Unsupported KB lookup reference and exclusion without Critic agreement; validated publication is `10.1016/j.micinf.2020.05.008`. |
| `10.1093/cid/ciaa310` | DME | AssayType, Units and IndivID remain unresolved. |
| `10.1038/s41586-020-2196-x` | DME | In-domain evidence quote does not match the paper; Figure 2 needs visual confirmation. |
| `10.1093/cid/ciaa424` | DME | Scientific eligibility unresolved; Figure 3 needs visual confirmation. |
| `10.1101/2020.03.09.20032896` | DME | IndivID missing and empirical-data disagreement remains. |
| `10.1093/infdis/jiaf138` | DME | Biomarker missing and public access unsupported by a cited relevant source. |

These are remaining model/evidence failures, not proof that the papers lack eligible public data. All nine DME predictions have pending human review, and none contains a curator approval.

## Independent audit and scientific limits

All ten records pass schema/formats, paper/source hashes, tier-only/full routing with no Router labels and null confidence, mandatory inspection, authentic source/worksheet/header checks, quote-reference checks, identifier-plan evidence checks, and bounded preview/replan/source-review checks. The audit checked ten prepared paper hashes, 131 acquired files, five verification-source paths, 119 essential-field quotes and 52 expanded source-evidence IDs. Independent artifact reads confirmed selected headers for all five successful table verifications. There are no failed mechanical audit checks.

Six distinct source interpretations were retained: two relevant, four irrelevant, with one Reader/Critic disagreement rejected. Verification calls returned five structural successes, six caption-source successes and 44 unverified outcomes. The only final extraction handoffs are **two suggested figure methods**, with no completed extraction:

- `10.1038/s41586-020-2196-x`, Figure 2: the caption explicitly describes viral-load kinetics in individual cases, with panels mapped to patient numbers.
- `10.1093/cid/ciaa424`, Figure 3: the caption describes case-specific normalized viral loads by day since symptom onset, including an arbitrary display anchor for an asymptomatic case.

Both captions support candidate individual trajectories, rather than the modeled/aggregate figures flagged in the preceding run. Neither was visually checked for axes, measurement units or correct case linkage; visual confirmation remains pending. No clinical milk-score proxy entered a handoff. Exact quotes and structure alone do not independently validate scientific eligibility, every field assignment, the NA exclusion or the DME decisions.

There were 65 previews, including 12 follow-up previews across 14 recovery passes. All remained within initial six plus at most four extra, at most two extra per retry, row offset ≤500 and two replans. Fifteen recovery context reads supplied 22 new snippet hits relative to earlier context. Five papers reached the replan cap; four stopped after no new preview/context evidence. Twenty mapping errors were recorded and did not become accepted verified headers. Post-Critic reconciliation and cycle-scoped defense checks passed wherever applicable. These checks demonstrate bounded execution, not successful scientific recovery.

## Usage and interpretation

There were **414 logged model calls including internal retries**, 398 successful logical completions, 1,009,351 prompt tokens and 148,773 output tokens. Model calls: Granite4.1:3b 85, Qwen3:4b 321, Gemma4:12b 8. Totals use the final cumulative usage per paper, so the pilot/resume logs are not double-counted.

Screening tools: **299 completed calls** — read_section 70, verify_data_access 55, peek_table 44, read_required_context 34, list_sections 23, find_data_links 21, kb_lookup 19, list_repo_files 14, list_data_sources 12, search_paper 7. Acquisition outcomes: partial 8, acquired 1, not_run 1. Acquisition success is separate from evidence validity and screening correctness.

For convenience, a **derived mixed-run view** replaces only the ten failed source-run entries with these results: 25/29 screening records, four awaiting full text; labels DE 4, DME 18, MO 1, NA 2; 19 pending reviews. Mapped agreement is 4/25 predictions (16%) or 4/29 targets (13.8%). The original PBIO DE still has an unconfirmed simulated-figure route. This view is neither a new full-29 run nor full-134 accuracy, and it does not overwrite any earlier summary.

- [ ] Review the nine checkable curator tasks in [run/human_tasks.md](../../screening/outputs/opkc-memory-safe-retry-20261102/run/human_tasks.md), including the two figure routes.
- [ ] Diagnose the remaining eligibility, field-evidence and source-selection disagreements before another scientific-policy run; no additional screening run was started.

The sole PDF collection checklist remains [request.md](../../screening/outputs/opkc-human-fulltext-20261031/request.md). Full counts and compact per-paper outcomes: [summary JSON](2026-11-02-memory-safe-retry.summary.json). Raw records: [run/summary.json](../../screening/outputs/opkc-memory-safe-retry-20261102/run/summary.json). Reports are committed locally; raw outputs remain Git-ignored and require separate transfer to collaborators. No author messages were sent.
