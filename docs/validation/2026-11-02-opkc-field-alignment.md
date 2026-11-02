# OPKC essential-field alignment

New screening records use schema 1.3 and OPKC's nine essential column names:
`Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`,
`DOI`, `IndivID`, and `IndivSpecies`.

Definitions were checked against the published
[OPKC data standard](https://openpkcommons.org/charts/data_standard/),
[ingestion schema](https://github.com/OpenPKCommons/OPKC/blob/main/code/ingest_studies/schema.py)
(blob `142595f6b69c43efa6c2c23fc6c05bc79a490166`) and
[data guidelines](https://github.com/OpenPKCommons/OPKC/blob/main/data/README.md)
(blob `5b41fd616c9a8db93e89de2eb4c9543c9390315f`).

The internal record describes screening evidence, not extracted OPKC measurement
rows. `Biomarker` names the measured marker; `BiomarkerQuantity` describes its
value. DOI and StudyID are distinct; StudyID is encouraged and does not block
screening compatibility. Individual identity and species are checked separately.
Supported event-relative time is allowed; symptom onset is not the sole anchor.
Metadata may come from the paper rather than a raw-file column.

Only IndivID supports the separate `assignable` status. It requires evidence that
individuals remain distinguishable plus an evidence-backed assignment plan in
`identifier_assignments`. StudyID may have an optional separate plan. Assignment
plans do not create final identifiers or invent patient linkage. Invalid plans
are rejected in reconciliation and independently checked by the verifier.

The record reports three separate `check_results`:

- `opkc_compatibility`: readiness of essential fields, missing fields and
  assignable IDs at screening-evidence scope.
- `screening_eligibility`: existing scientific/KB rules, with unsupported
  scientific evidence reported as uncertain.
- `access_policy`: existing public-access verification, contact basis and issues.

Label precedence is preserved: MO means modeling only; uncertainty remains DME
with mandatory review; the public-extraction/contact policy is unchanged.
Representing non-pathogen biomarkers does not automatically broaden this
workflow's pathogen-kinetics inclusion policy. Structural data-preview checks
still do not independently validate scientific relevance or complete extraction.

The quote checker now examines decoded tool-result strings rather than their
JSON serialization. Regression tests cover genuine text with newlines and
quotation marks, as well as invented evidence rejection. This fixes the
previously reproduced false rejection of genuine tool-provided quotes.

## Validation

- 135 screening tests and 167 retrieval tests passed.
- 17,280 equivalent old/canonical field-status and atomic-fact combinations
  preserved the previous label, deciding facts and rule text.
- New-record tests require all nine fields, reject legacy combined fields,
  require a plan for assignable identity, distinguish species from identity,
  and verify the three separate checks. Synthetic fixtures were updated; OPKC
  human references were not changed or supplied to models.
- Historical schema/format validation remains: original baseline 36/37 valid
  (one pre-existing invalid record), human-PDF run 21/21, tier-only DE cohort
  24/24, access-policy cohort 25/25, mandatory-inspection cohort 25/25.
- Original baseline summary SHA256 remains
  `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.

Historical records remain readable as versions 1.0–1.2; no species, biomarker
identity or modern readiness assessment is inferred from an old combined field.
Existing benchmark records and user PDFs were preserved. No new live screening
run or retrospective relabeling was performed, so improvements in label accuracy
have not been measured for this change.
