# Creation-mode and provenance fix — 5 November 2026

**The fresh focused pilot produced DE for both Hakki and Savela**, with all nine essential fields supported, verified public sources, no pending reviews and **zero KB lookup calls**. This demonstrates removal of the unintended duplicate-coverage blocker under the explicitly approved creation policy. It is not a 29-/134-paper accuracy estimate, independent scientific validation, full extraction or database ingestion.

## Implemented behavior

- Omitting `--kb-index` selects creation mode. KB Librarian/model calls and duplicate lookups are skipped; DAI is disabled, including curator overrides. Outputs record `mode=creation`, `status=not_assessed`, `kb_check=skipped`, `reason=no_kb_index_provided`, `verified=false`. This is intentional deferral, not proof of globally unique observations.
- A supplied index selects snapshot mode. An invalid/unreadable index fails before preparation/model calls. Total snapshot row count distinguishes an explicitly empty snapshot from no matches in a nonempty one; verified empty snapshots resolve coverage to `none` without ancestry proof. Run configuration and snapshot hash are persisted; resume requires matching configuration and cannot silently mix historical runs without saved configuration.
- Provenance tracing uses supplied source keys and bounded evidence IDs. The harness attaches the real quotations, source references and artifact-call IDs. The current verified publication DOI is a candidate for primary observations. A separate Critic checks relationship meaning, origin conflicts and additions claims. Rejected candidates retain specific reasons. Descriptive provenance warnings do not alone escalate creation-mode papers; scientific relevance, patient linkage, required fields and access checks remain mandatory. Terminal inference-backend failures remain fatal; invalid descriptive provenance JSON is recorded as unresolved rather than manufactured evidence.
- Citation retrieval now handles bracketed, parenthesized, inline `.n` and superscript numeric citations plus author/year references. Balanced parentheses inside DOIs are retained. Context/references remain bounded; this is not an exhaustive citation resolver.
- Schema 1.6 separates `proposed_label`, nullable `final_label`, `review_status` and structured `review_reasons` with fact names/codes. An unsupported decision has no forced proposed label; a supported DE may still await a required visual review. Legacy `label.status`/`derived` retain the DME view for existing consumers. Pending human questions no longer ask a curator to accept DME; leaving an unresolved decision pending does not become a finalized label or a completed desk row.
- Confidence is explicitly an uncalibrated diagnostic heuristic, `used_for_review=false`; no arbitrary confidence threshold was added. Mandatory evidence checks remain authoritative. A study-name `original_study`/`source_study` column is rejected as an individual identifier. Unsupported nondeciding access facts no longer escalate an otherwise supported exclusion.

## Verification

**207 screening tests and 167 retrieval tests passed.** Regression controls cover creation versus snapshot, no-match versus empty snapshot, unreadable supplied index, no DAI in creation, real KB evidence still required in snapshot/historical records, quote/identifier selection errors, misleading assay evidence, primary/publication candidates, citation styles, publication DOI parentheses, study-name IDs, provisional-versus-final decisions and pending curator handling. All 49 preserved recent schema 1.4/1.5 records validate with formats against the updated schema.

Implementation commits on `feature/retrieval-langgraph`: `fa7db2d` (creation/provenance/review fields), `961be33` (creation-specific schema evidence rule), `99cbff3` (unresolved curator presentation/pending status). All commits are local; nothing was pushed. Models, model prompts and screening thresholds were frozen during each pilot stage. The final review-presentation change was tested after the model run; it does not change scientific rules or model calls.

## Focused outcomes

| Check | Hakki: `10.1016/s2213-2600(22)00226-0` | Savela: `10.1128/jcm.01785-21` |
|---|---|---|
| Saved-artifact component result | DE; 9/9 fields | DME; six field citations rejected |
| Fresh full-workflow result | DE; 9/9 fields | DE; 9/9 fields, after two replans |
| Proposed / final label | DE / DE | DE / DE |
| Review status / human approvals | not_required / none | not_required / none |
| KB assessment | intentionally skipped | intentionally skipped |

The component checks reused prior inspection/source reviews with namespaced evidence references. They were not fresh full screening or final records. In the fresh pilot each paper ran the full agents, inspection, field reconciliation, source review and Critic workflow with no reference labels or curator answers. The pilot reused loader-verified prepared papers and independently acquired/previewed source files. It did not force earlier predictions or supply desired labels.

Both fresh records pass schema/formats, paper hashes, evidence checks, source hashes, actual worksheet/header checks, tier-only/full routing and the separated decision/review contract. Audit totals: 18 supported field mappings, two accepted provenance quote checks, seven verification-source hash checks and six actual-column checks. These checks establish mechanical provenance and source structure, not independent truth of all model origin/relevance interpretations.

The first staged validation exposed a real schema inconsistency: its legacy KB-fact evidence minimum rejected the intentionally empty evidence for a skipped check. A regression reproduced it. The schema exception is restricted to explicit creation mode, with `kb_relation=unknown` and empty evidence; snapshot mode and historical records retain their nonempty-evidence requirement. Hakki was revalidated **without re-screening** before Savela continued. Its original `000.json` bytes remain SHA256 `b5592d0b3cc1c5afff81e523dcfc4d9bc15faee76c0f1fd388a9763bb6eeb0d8`. The validation stop and repair history are preserved in the run folder.

Usage from the final cumulative per-paper event snapshots, counting Hakki once: **65 model responses/attempts, 272,203 prompt tokens and 26,406 output tokens**. The run recorded no failed logical model calls. The original 134-paper summary remains SHA256 `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`; prior source-run summaries and original PDFs were preserved. Unrelated .DS_Store files were untouched.

## Remaining limits

- The two engineering targets were chosen because they exposed the regression; do not extrapolate their outcomes to the 18 DME papers or the full cohort.
- Savela's component failure and two fresh replans show that required-field quotation/reference generation remains fragile and costly. The new evidence-ID contract specifically repairs provenance tracing; it does not eliminate all Reader field-reconciliation errors.
- Current origin and scientific-relevance assessments remain model judgments. Provenance warnings can remain descriptive in creation mode while selected-source scientific/access checks still decide eligibility and review.
- Confidence thresholds require a suitable mixed-label held-out evaluation before deployment. No confidence calibration was claimed or performed.
- No additional 29-paper run was started. No author messages, curator answers, new KB snapshot or fully extracted dataset were generated.

Full local outputs: `screening/outputs/opkc-creation-pilot-20261105/` and `screening/outputs/opkc-creation-components-20261105/`. Machine-readable outcomes and audit counts: [summary JSON](2026-11-05-creation-provenance-fix.summary.json). Raw outputs remain Git-ignored; reports and code can be shared through the branch, while raw artifacts require separate transfer. The sole human PDF checklist remains unchanged.
