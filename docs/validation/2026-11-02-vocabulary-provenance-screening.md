# OPKC schema-vocabulary and provenance retry — 2 November 2026

**All 29 targets were processed, with one screening failure.** The runner ended at 19:09 MST (3 November 02:09 UTC). Its stage driver remains `stopped` because the final assertion disallows any screening failure. This is a completed desk traversal with errors, not a clean stage completion or an early termination before the last target. No rerun was started.

| Measure | Result |
|---|---:|
| Selected OPKC DE/DIGESTED targets | 29 |
| Prepared / screening records | 25 / 24 |
| Schema 1.5 + formats valid | 24/24 |
| Provisional model labels | DME 18; NA 6; DE 0; DE-NEA 0; DAI 0; MO 0 |
| Awaiting full text / screening failures | 4 / 1 |
| Pending curator reviews / curator-finalized decisions | 18 / 0 |
| Mapped OPKC agreement among predictions | 0/24 (0%) |
| End-to-end mapped agreement among selected targets | 0/29 (0%) |
| Prepared coverage / record coverage | 25/29 (86.2%) / 24/29 (82.8%) |

JSON validity, mapped-label agreement and end-to-end coverage are distinct. These results describe the selected 29-paper cohort, not the full 134-paper benchmark. All 29 references map to DE with the existing DIGESTED-to-DE mapping; labels were used only for cohort selection and post-hoc evaluation, never supplied to agents or curator.

## Configuration, staging and preserved outputs

Branch `feature/retrieval-langgraph`; implementation `40afc9f`, run HEAD `f171db1`. Models and thresholds remained fixed throughout. The input desk contains only DOI/title, and 26 loader-verified artifacts cover 25 targets, including verified eLife canonical DOI and preprint-publication chains. Four unresolved targets retried preparation. All screening used tier-only Router selection and the full evidence path, without Router labels or confidence.

The actual LivingKB snapshot does not yet exist. This retry explicitly used an empty **test** snapshot, SHA256 `c620523f65a753f3892c358df474d15cc3f6be44adf34e42af61ce28eed01b22`. Results do not measure real KB membership or production DAI performance. Available test-KB no-match was not silently substituted for missing production access.

The pilot passed schema/formats and paper-hash checks, with zero Ollama models loaded afterward. The remaining 28 then ran using resume. Pilot bytes were preserved: `c9f785b18d3af277601477b0a4ceb46824ce900b8772f58075e452ca365bfc03`. Two `run_completed` events represent pilot and resumed desk, not two full reruns.

## Why the result did not improve

The new provenance/coverage requirement became a dominant unresolved check: 16 records report rejected source identifier/scope/evidence/artifact binding, and eight also reject the additional/no-additional-observation claim. All 18 non-excluded records have model origin `reused`; this classification is itself a model output, not independent proof of secondary reuse. Six exclusions skip provenance. Final coverage is unknown in 22 records (including six skipped exclusions), and verified no-match in two. No record establishes complete or partial KB inclusion.

Examples show why this is not simply a data-access problem:

- Hakki (`10.1016/s2213-2600(22)00226-0`) and Savela (`10.1128/jcm.01785-21`) have all nine fields established and verified public tabular sources, yet both remain DME because their source-origin claims failed validation.
- Ke (`10.1038/s41564-022-01105-z`) has a relevant public spreadsheet with real `Ind`, `Time` and `Saliva_Ct` columns, but the final Reader still marks BiomarkerQuantity, Units and IndivID missing, as well as failing provenance.
- eLife has nine fields established, but provenance is rejected and final access evidence is unverified. The verified requested `.3` to canonical DOI chain remains valid.
- Science (`10.1126/science.abi5273`) has a retained `personHash`/`Date`/`log10Load` source, while its final scientific fact is aggregate and its label is NA. This is a source-review versus final-fact inconsistency, not evidence that accessible individual data are absent.

Four previously predicted DE papers all became DME. On the 24 papers with predictions in both this run and the previous source-relevance-plus-memory-retry view, transitions are DE→DME 4, DME→DME 13, MO→DME 1, DME→NA 4 and NA→NA 2. Paired mapped agreement fell from 4/24 to 0/24. The earlier derived mixed view had 25 records and labels DE 4, DME 18, MO 1 and NA 2; this run has one fewer record because of the new Critic failure. These changes include provenance policy, prompts, vocabulary and fresh model/source selection; they are not an isolated vocabulary ablation.

## Runtime failure and full-text gaps

Only `10.1038/s41586-020-2196-x` failed screening. Gemma4:12b returned invalid/truncated Critic JSON twice: `Unterminated string`, `done_reason=length`, reported `output_tokens=256`, retry `num_predict=4096`. This is a structured-output failure; the logged error is not evidence of an Ollama memory failure. The desk continued and processed all later entries. The stage then stopped on `AssertionError: Screening failures preserved; inspect outputs.` All partial outputs and the exact error remain saved.

Four targets remain `awaiting_full_text`: `10.1126/sciimmunol.adj9285`, `10.1126/scitranslmed.abo5019`, `10.1001/jama.2020.3786`, and `10.1073/pnas.0307506101`. Their failed preparation attempts do not establish that full text is unavailable everywhere. The existing sole PDF collection checklist is preserved.

## Independent mechanical audit and scientific limits

All 24 saved records passed schema/formats, paper hashes, verified DOI chains, tier/full routing, pending DME/no fabricated curator approval, unique tool IDs and mandatory inspection-before-verifier checks. The audit checked 432 acquired artifact hash references, 74 verification file hashes, 18 successful worksheet/header mappings, 161 accepted field mappings, 38 source-column bindings, 200 evidence-ID attachments and 211 source-review quote references. Three accepted provenance source entries passed quote and artifact-binding checks. There were zero failed mechanical checks. Unsupported attempted mappings were excluded from successful-column checks and remained recorded as rejected/unverified outcomes.

Mechanical success does not validate scientific truth. Twenty-five distinct model source reviews were retained: 15 relevant, 10 irrelevant, with four Reader/Critic disagreements. Some retained source interpretations are scientifically unsafe despite valid quote attachment:

- Science’s `original_study` was accepted as an individual-ID column in `Culture_probability_data_wild_type.csv`. It identifies an originating study and cannot establish patient linkage. Its first preview rows are all the same study, `ranawaka`.
- Science Fig. 1 is first-positive distributions and Fig. 2 estimated mean viral-load/culture probability; these are not independent evidence of observed individual longitudinal trajectories.
- PBIO Fig. 1 combines a design schematic, representative Ct data and model fits. The caption alone does not establish an extraction-ready panel. The `digitize_figure` route remains suggested, without visual confirmation.
- `10.1093/cid/ciaa424` Figure 3 describes case-level trajectories, but axes, units, case linkage and the asymptomatic display anchor still need visual confirmation.

There were no DE records and no completed data extraction. Structural/source previews and model relevance assessments must not be presented as fully verified scientific extraction handoffs. No clinical milk-score proxy entered the retained sources.

The 24 saved records contain 172 inspection previews, including 36 follow-up previews across 27 recovery passes. All obeyed initial six plus at most four extra, at most two extra per recovery, offsets ≤500, at most two replans and the source-review budget. Fifteen inventories reached a budget limit. Thirty-seven mapping errors were recorded. Verification outcomes in saved records: 18 structural successes, 10 caption-source successes and 74 unverified attempts. Across all runner events, including the failed paper, there were 103 verification calls. Acquisition outcomes for saved records: acquired 4, partial 12, resource-limited 2, not run 6.

## Usage

Deduplicating the final cumulative usage snapshot for each paper across pilot/resume gives **968 model responses/attempts**, 3,152,591 prompt tokens and 349,617 output tokens. There were 935 successful logical completions and one failed logical call; internal structured-output retries account for additional responses. By model: Granite4.1:3b 169, Qwen3:4b 752, Gemma4:12b 47. The pilot was reused rather than re-screened.

There were 817 completed screening-tool calls: kb_lookup 155, peek_table 143, read_section 109, verify_data_access 103, read_required_context 90, find_data_links 52, list_sections 50, read_data_provenance_context 45, list_data_sources 33, list_repo_files 30, search_paper 4 and schema_vocabulary 3. These counts are agent/harness screening tools; acquisition has separate network/file operations.

## Per-paper provisional outcomes

| Requested DOI | Outcome | Missing fields or failure |
|---|---|---|
| `10.1038/s41564-022-01105-z` | DME | BiomarkerQuantity, Units, IndivID |
| `10.1038/s41467-023-41941-z` | DME | TimeDays, IndivSpecies |
| `10.1371/journal.pbio.3002463` | DME | IndivID |
| `10.1126/sciimmunol.adj9285` | awaiting_full_text | available full-text routes exhausted; see attempts |
| `10.1016/s1473-3099(24)00183-x` | DME | TimeDays, BiomarkerQuantity, AssayType, Units, DOI, IndivID |
| `10.1016/s2213-2600(22)00226-0` | DME | Provenance/coverage unresolved |
| `10.1128/jcm.01785-21` | DME | Provenance/coverage unresolved |
| `10.1126/scitranslmed.abo5019` | awaiting_full_text | available full-text routes exhausted; see attempts |
| `10.1038/s41564-024-01668-z` | DME | TimeDays, Biomarker, BiomarkerQuantity, IndivID |
| `10.1038/s41591-022-01816-0` | DME | Provenance/coverage unresolved |
| `10.1126/science.abi5273` | NA | Model excludes individual longitudinal kinetics |
| `10.1038/s41586-024-07849-4` | NA | TimeDays, IndivID |
| `10.1038/s41586-024-08166-6` | DME | Provenance/coverage unresolved |
| `10.1038/s41586-024-08063-y` | DME | Pathogen, Units |
| `10.7554/elife.92606.3` | DME | Provenance/coverage unresolved |
| `10.1038/s41467-020-20568-4` | DME | Provenance/coverage unresolved |
| `10.1101/2025.07.02.662782` | NA | IndivID |
| `10.1038/s41467-025-61553-z` | NA | AssayType, Units |
| `10.1038/s41564-025-01998-6` | DME | Provenance/coverage unresolved |
| `10.1371/journal.ppat.1012171` | NA | Model excludes individual longitudinal kinetics |
| `10.1093/cid/ciaa344` | DME | Units |
| `10.1101/2020.03.06.20031856` | DME | BiomarkerQuantity, Units, IndivID, IndivSpecies |
| `10.1093/cid/ciaa310` | DME | Pathogen, Units, IndivID |
| `10.1038/s41586-020-2196-x` | screening_failed | LLMError: critic: model gemma4:12b returned invalid JSON twice: Unterminated string starting at: line 1 column 816 (char 815); done_reason=length, output_tokens=256, content_chars=1018, num_predict=4096 |
| `10.1093/cid/ciaa424` | DME | Provenance/coverage unresolved |
| `10.1101/2020.03.09.20032896` | DME | Provenance/coverage unresolved |
| `10.1001/jama.2020.3786` | awaiting_full_text | available full-text routes exhausted; see attempts |
| `10.1093/infdis/jiaf138` | NA | IndivID |
| `10.1073/pnas.0307506101` | awaiting_full_text | available full-text routes exhausted; see attempts |

## Review and preservation

- [ ] Review the 18 checkbox curator tasks in [run/human_tasks.md](../../screening/outputs/opkc-vocabulary-provenance-screening-20261102/run/human_tasks.md). No curator decisions or author-contact messages were supplied.
- [ ] Diagnose and regression-test source-origin evidence binding before another cohort rerun; a vocabulary-only improvement is not demonstrated.
- [ ] Resolve the Science study-ID/individual-ID and aggregate-figure errors, and reconcile source-level findings with final scientific facts.
- [ ] Diagnose the one truncated Critic response before retrying that paper; this monitor did not restart it.
- [ ] Generate the actual LivingKB observation snapshot before production DAI checks. Keep the test condition explicit.

Preserved SHA256: original134 `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`; source29 `3193996a2abc68a3e1fc131f5656c2df4428857599dfdd167b5828a0173c31b9`. Original PDFs, old run summaries and unrelated .DS_Store files were not modified.

Compact results and audit counts: [summary JSON](2026-11-02-vocabulary-provenance-screening.summary.json). Raw outputs and the read-only audit script live under `screening/outputs/opkc-vocabulary-provenance-screening-20261102/`. Only the new report files are committed locally; nothing was pushed. Git-ignored raw outputs require separate transfer. The sole PDF collection checklist remains [request.md](../../screening/outputs/opkc-human-fulltext-20261031/request.md).
