# Action workflow repairs and real-paper verification

The [subsequent eight-entry benchmark](../opkc-v3-other-de-2026-11-21/README.md)
found substantial generalization failures, including an automatically accepted
Hakki proposal with incorrect metadata. The Ke2022 result below remains specific
to its selected saliva stream; it does not establish general scientific reliability.

The repaired workflow processed the **original four-entry Ke2022 handoff**, with
the original screening record and complete hashed source bytes. Local `qwen3:8b`
produced one structured decision and a separate scientific verification accepted
the resulting proposal. The run stopped at human review: nothing was approved or
applied, and both the private and authoritative KBs still have zero data rows.

## Result

| Check | Result |
| --- | --- |
| Workflow status | `review_pending` |
| Deterministic validation | valid, no errors |
| Independent verification call | approved, no errors or warnings |
| Candidate insert operations | 898 |
| Selected source rows | 934 |
| Missing saliva quantities skipped | 30 |
| Identical selected observations collapsed | 6, with all source rows retained |
| Reference unique saliva observations matched | 898 |
| Missing / unexpected unique candidates | 0 / 0 |
| Model calls | 1 planning + 1 verification |
| Elapsed time | 51.35 seconds |
| Planning tokens | 9,783 input; 351 output |
| Verification tokens | 7,983 input; 76 output |

Ollama reported an active 16,384-token context. Both measured inputs and outputs
fit that context. Character limits alone are not token measurements.

Comparison used the pinned OPKC reference from the original evaluation. All ten
compared fields agree after numeric formatting normalization and the explicitly
evidenced participant-ID annotation cleanup: `IndivID`, `TimeDays`,
`BiomarkerQuantity`, `Pathogen`, `IndivSpecies`, `AssayType`, `Biomarker`, `Units`,
`SampleSource`, and `DOI`. The workflow uses a deterministic DOI-derived namespace,
`opkc_b80edfb7a302de62`, rather than the reference label `Ke2022`; every generated
global individual ID was checked against that namespace and the cleaned raw ID.

## Repairs

- Stable mapping identities survive selection, assembly, prefill and extraction.
  Equivalent source URLs are provenance references; different measurement mappings
  in the same workbook remain distinct. Unknown IDs never select the first source.
- Code resolves a new study namespace or reuses the actual target's established
  namespace. Cross-DOI collisions and ambiguous lineage block automatic admission.
- Context-bound output schemas constrain evidence and source indices. Python
  copies exact quotations and canonical values; categorical metadata column choices
  use shared header vocabulary. Numerical observation cells cannot supply species,
  assay, biomarker, units or specimen labels.
- Shared schema 2.2.0 governs aliases and ingestion policy without adding columns.
  Normalization preserves original source terms. Unsupported quotations remain
  errors; raw unit-bearing duration columns cannot masquerade as pathogen load.
- Time evidence preserves observed-axis labels even when PDF text joins numeric
  ticks directly to `Days`. Identifier annotation cleanup requires the original
  explanation and rejects collisions; raw IDs remain in cell provenance.
- Validation reports independently checkable namespace, mapping and evidence errors
  together. Repeated invalid or rejected plans stop without another exploration loop.
- Identical projected rows collapse only under the explicit shared policy, retaining
  every contributing physical source row. Conflicting values and duplicates against
  the existing KB remain errors. Missing quantities are counted; censoring stays
  unknown unless explicitly supported.
- Reports expose unselected mappings, unmapped columns and follow-up coverage tasks.
  The scientific verifier receives explicit source bindings and representative raw
  cells, and reviews specimen/biomarker, assay/units, time and normalization. This
  replaces a broad review task that generated false missing-mapping objections.
  Rejections remain blocking; none were converted into approvals.

Regression cases cover the observed defects, evidence-index bounds, alias support,
numeric metadata misuse, duration misclassification, identifier collisions and
duplicate provenance. Screening, retrieval and shared-KB regression suites also
pass with the new shared schema. The full action suite has 332 passing tests.

## Scope and remaining work

This is **saliva extraction**, not full-study ingestion or an accuracy benchmark
across papers. Nasal and antigen streams need their own verified measurement
mappings. The existing `Virus_pos_days` mapping is a duration endpoint, not a
replacement for either stream. Eight populated reference metadata fields were not
extracted in this proposal: age bounds, pathogen subtype, sample method, assay
targets, platform and the two genome-equivalent conversion coefficients. These
are visible coverage work, not a claim that all 41 fields match the reference.

The same local model served planning and verification through separate calls;
that does not establish independent model errors or calibrated confidence.
Human scientific review remains required. Figure extraction and unsupported joins
remain outside this table workflow.

Evidence: [run summary](fixed-run-summary.json),
[candidate comparison](candidate-comparison.json), and the
[original failed evaluation](README.md). Complete private candidate/provenance
artifacts, saved prompts and reproduction scripts are in
`/private/tmp/livingkb-opkc-v3-evaluation/fixed-review/`; the candidate CSV is
`candidates.csv`. The parent directory retains the reference files, comparison
script and intermediate failure reports. Test runs never apply to the shared KB.
