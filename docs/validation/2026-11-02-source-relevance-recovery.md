# Source relevance and targeted evidence recovery

New records use schema 1.4. Label definitions, OPKC essential fields, model tiers
and mandatory DME review are unchanged. Structural previews alone can no longer
establish relevant public data for DE.

## Source checks

`verify_data_access` retains structural/caption checks but table previews now
explicitly declare `verification_scope=structure_only`. The required
`review_sources` graph step asks Reader and Critic, using different model
families, to interpret each exact selected measurement and source. Both must
support measurement identity, units, assay and individual/time linkage.

Models select harness-supplied evidence IDs. The harness attaches exact text and
its original paper-context or source-tool reference, rejecting unknown or
cross-source/dimension IDs. Models cannot create citation text or transfer an
assay described in the paper onto a spreadsheet call. Measurement evidence must
identify the selected column or caption of the reviewed source. Interpretations,
selected IDs, resolved evidence and failed dimensions are retained in
`source_reviews`. Invalid/uncertain interpretations cannot establish public
relevant access or enter an extraction handoff.

The observed FR/RR/FL/RL milk-colour/consistency, CMT and milk-weight fields are
explicitly rejected as pathogen-load proxies, even if both models misclassify
them. This guard does not implement a universal scientific classifier: other
quantities still need Reader/Critic interpretation and valid evidence. Model
agreement is not independent empirical adjudication. Figures retain suggested,
caption-only methods requiring visual confirmation.

Duplicate structural calls share a review. At most twelve source interpretations
(including retries) are attempted per paper, in batches of up to three.
Uncertainty can retry with previous assessments and field-specific validation
errors. Exhausted reviews remain uncertain rather than implicitly accepted.

## Recovery and routing

The first inspection retains its six-preview budget. Up to four additional
previews are reserved across the paper, two per retry. Recovery prioritizes
unvisited relevant worksheets/files and can inspect later 11-row samples with
the original header. Row offsets are bounded at 500 and paths, sheet names and
artifact hashes remain tool-controlled. Source/sheet/window identities prevent
repeating the same preview; recovery counts and inspected sources remain in the
audit. Methods/assay/supplement/data snippets are prioritized for missing fields,
with later keyword hits included.

After Critic review, fields are reconciled again without overwriting defended
scientific facts. Newly relevant field/access gaps can use remaining replans.
Each new extraction cycle resets the Critic phase; owner defenses and final
responses are scoped to that cycle. The two-replan cap remains. Recovery also
stops when a retry yields no new previews or context hits, preserving unresolved
issues for the curator. Source review and field compatibility remain distinct.

## Validation

- **147 screening tests and 167 retrieval tests passed.** Regression cases cover
  milk-score rejection despite two agreeing model stubs, missing/unsupported
  source reviews, unknown evidence IDs, Critic disagreement, duplicate review
  reuse, retry feedback, unvisited worksheets, cumulative preview budget,
  bounded CSV row windows, and a complete graph cycle where a Critic correction
  triggers reconciliation, a remaining retry and a fresh Critic review.
- Historical schema/format validity is preserved: baseline 36/37 (one pre-existing
  invalid record), human-PDF cohort 21/21, tier-only cohort 24/24, access-policy
  cohort 25/25 and mandatory-inspection cohort 25/25.
- Original baseline summary SHA256 remains
  `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.

Bounded live checks used saved artifacts and prior agent facts/evidence, with
local models and no OPKC reference labels or curator answers. They were not
blind end-to-end screenings. Initial free-text citation checks exposed genuine
model citation failures, which remained uncertain; these motivated the final
evidence-ID protocol. All preliminary outputs remain under ignored
`screening/outputs/source-relevance-*-20261102` folders.

With the final evidence-ID protocol:

| Paper | Source-level result | Model responses / prompt+output tokens |
| --- | --- | --- |
| Ke, 10.1038/s41564-022-01105-z | Selected saliva Ct source supported by Reader and Critic | 2 / 5,509+427 |
| Savela, 10.1128/jcm.01785-21 | Both tested selected viral-load sources supported by Reader and Critic | 2 / 11,375+907 |

Results are retained in
`screening/outputs/source-evidence-id-smoke-20261102/results.json`.
The earlier live cattle check, using the same clinical-field guard before the
citation-ID refinement, rejected all six milk-score candidates and returned DME
even with all nine essential-field statuses supported. That result is preserved
in `screening/outputs/source-relevance-smoke-20261102/results.json`.
The final protocol's clinical guard is also covered by deterministic regression.

These checks establish source-review behavior, not final DE recovery or benchmark
accuracy. A separate 29-paper run is needed for final labels, preparation
coverage, pending reviews, costs and paired comparisons. Compared with the prior
1.2 run, the current implementation also includes the separately committed
nine-field OPKC contract and modeling-only MO definition; a comparison is not an
isolated ablation of source review alone. Previous benchmark records, original
PDFs and the sole PDF collection `request.md` are preserved.
