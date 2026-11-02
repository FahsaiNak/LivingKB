# OPKC vocabulary and empirical-data provenance

Implemented on `feature/retrieval-langgraph`: initial vocabulary commit `ad3bcff`, provenance/coverage and schema 1.5 commit `40afc9f`. Commits are local; nothing was pushed.

## Behavior

- The local, versioned nine-field OPKC vocabulary supplies definitions, alias candidates, allowed derivations, evidence requirements and counterexamples. It is guidance based on the OPKC standard, not an official OPKC ontology or observational evidence. Reader, Locator and Critic share it. Accepted mappings retain exact evidence, actual mapped columns and vocabulary version/hash. Publication DOI is distinguished from a table's day-of-illness `DOI`; equivalent typographic hyphens are accepted, DOI-prefix matches are rejected.
- `reuses_others` describes data origin and no longer automatically forces DME. Modeling-only remains MO. Trace current and original-study DOIs/dataset identifiers, linked artifacts, observation scopes and evidence of additional observations; query a versioned target snapshot.
- DOI/cohort/preprint relationships are candidates. DAI requires complete observation coverage, evidence of no additions, actual KB scope quotes and independent Critic confirmation; it still requires curator review. Partial coverage requires positive overlap and distinguishable additions. Extraction handoffs retain only sources bound to uncovered observations and their scope.
- Four separate checks are saved: OPKC compatibility, scientific eligibility, database coverage and access. Public eligible observations can be DE even when extraction is needed. Unresolved evidence remains DME with pending review. No author messages or fabricated human approvals were supplied.
- Missing/unreadable, changed or truncated KB snapshots remain unknown, never an empty database or proof of DAI. Exact DOI lookup avoids prefix collisions. Snapshot results omit reference screening labels. New records use schema 1.5; historical records remain readable.

## Verification

**187 screening tests and 167 retrieval tests passed.** Tests cover reused public data, relationship-only DAI rejection, full/partial/no/unknown coverage, distinct observations from one cohort, no-positive-overlap partial claims, invalid identifiers, unsupported scientific evidence, snapshot availability, vocabulary ambiguity and the whole synthetic DAI graph. All 25 historical schema 1.4 records from the source-relevance and memory-safe retry runs validate against the updated schema, including formats.

The original 134-paper summary remains unchanged:
`ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.

## Representative real-artifact component checks

Two saved, hash-verified papers were checked with local `qwen3:4b`, retaining their existing tier, inspection and source reviews. Saved tool IDs/references were namespaced before adding new calls. The new provenance resolver, Reader field reconciliation, cached provenance refresh and deterministic verifier were executed. This was **not** a fresh full screening/Source-Critic/curator cycle, extraction run, or benchmark evaluation. No reference labels entered these calls.

An explicitly empty **test** CSV was used; it establishes no real LivingKB membership. There were five model responses, 35,141 prompt tokens and 7,078 output tokens. Source previews remain structural evidence; these checks do not independently prove scientific correctness.

| Paper | Supported essentials | Access | Component outcome | Remaining gap |
|---|---:|---|---|---|
| Hakki et al., `10.1016/s2213-2600(22)00226-0` | 9/9 | Public, verified from retained source review | DME | Model-proposed source identifier/scope/evidence/artifact binding failed validation; additional/no-additional claim also lacked valid exact evidence. |
| eLife, canonical `10.7554/elife.92606` | 8/9 | Public, verified from retained source review | DME | Same source-origin validation failure; proposed IndivID evidence also failed the exact-quote/tool-reference check. Requested `.3` is handled through the existing verified publication chain. |

Both prior agent predictions were DME and both component outcomes remain DME: **no DE gain demonstrated**. Alias guidance and correct label rules alone did not resolve these model evidence failures. These are component outcomes, not replacement screening records. No OPKC mapped-label agreement, 29-paper accuracy or 134-paper accuracy is inferred from them.

Machine-readable outcomes, hashes, evidence-backed mappings and usage are in [the compact summary](2026-11-02-vocabulary-provenance.summary.json). Full local component artifacts and the validation script are under `screening/outputs/opkc-vocabulary-provenance-validation-20261102/`. The live checks used the same provenance prompt and no-hit test-KB path; a final tested guard rejecting partial-coverage proposals with only negative comparisons does not participate in this no-candidate case.

## Remaining work

- [ ] Generate the actual LivingKB snapshot from included observations, with `study_id` and `doi`, plus `source_doi`, `dataset_id`, `cohort`, `title` and observation-level `data_scope` where available. The user confirmed this snapshot does not yet exist. A paper's screening label is not proof that its data were ingested.
- [ ] Configure the real snapshot with `--kb-index /absolute/path/to/target_snapshot.csv` before production DAI assessment. Until then production coverage remains unavailable and otherwise eligible papers may remain DME.
- [ ] Review the two rejected source-origin claims and the eLife individual-ID evidence before claiming model-quality improvement or launching a new full cohort run. The existing sole PDF collection checklist remains unchanged.
