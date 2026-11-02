# Mandatory data inspection and Reader reconciliation

The prior 29-paper access-policy run produced 21 DME records, and only five of
25 screened papers called `verify_data_access`. Inspection is now a required
harness step rather than an optional Locator action. Label rules and model tiers
remain unchanged.

## Implementation

- Inventory acquired files and named paper tables/figures; deduplicate source
  hashes and preview up to six sources/worksheets. Enumerate actual workbook
  sheets, inspecting at most three per workbook within that total budget.
- Map actual source IDs and exact headers with at most two model attempts.
  The harness supplies paths/URLs/sheets and invokes `verify_data_access`.
- Reconcile Reader eligibility and all seven required fields with verified
  previews and literal paper context. Each supported field needs an exact quote
  and, for tool evidence, a successful recorded call. Failed evidence leaves a
  field missing with an explicit reason.
- Missing fields trigger Reader replanning even without unsupported facts;
  the existing two-replan limit bounds retries. Unresolved gaps appear in the
  curator question. Confirmed exclusions without verified previews do not need
  field reconciliation.
- Schema 1.2 retains inspection inventory, mapping decisions, field evidence and
  reconciliation. Historical 1.0/1.1 records remain readable.

## Validation

- 117 screening tests and 167 retrieval tests passed. Tests cover mandatory
  inspection, unknown source rejection, actual named worksheets, real versus
  invented field quotes, preview budget, missing-field retries and curator gaps.
- Historical schema/format audit: original 134-paper run 36/37 records valid
  (unchanged pre-existing invalid record); human-PDF run 21/21; previous DE
  cohort 24/24; access-policy cohort 25/25. No historical files were changed.
- Original benchmark summary SHA256 remains
  `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.
- The synthetic demo figure case now expects DE plus visual review, consistent
  with the previously agreed public-data policy. OPKC reference labels were not
  changed or passed to models.

Targeted live checks used saved source artifacts, old agent state and local
models, without downloading data or invoking the full Critic/curator path:

| Paper DOI | Verified previews | Required fields after reconciliation | Verifier proposal | Model responses / tokens in+out |
| --- | ---: | --- | --- | --- |
| 10.1128/jcm.01785-21 (Savela) | 2 | All seven supported | DE | 2 / 12,815+1,200 |
| 10.1038/s41564-022-01105-z (Ke) | 1 | All seven supported | DE | 2 / 9,399+1,064 |
| 10.1038/s41591-022-01816-0 (Puhach) | 0 | Pathogen/load evidence rejected | DME | 3 / 9,397+2,390 |

These are stage-level proposals, not completed screening decisions or a measured
accuracy improvement. Puhach's inspected sheet did not demonstrate repeated
measurements linked to the same individual; its proposed mappings failed that
check. Its field quotes also failed literal-evidence validation. A separate full
29-paper run is needed to measure final decisions, review counts and paired
changes against the previous run.

## Limits

Six previews are not exhaustive retrieval. Budget-limited, inaccessible,
unsupported and inconclusive sources remain visible in the audit. Replans reuse
inspection rather than downloading or mapping repeatedly. Wide tables, PDF data
and layouts without a usable preview still require follow-up. Figure captions
establish location only; visual method confirmation remains pending. Structural
previews and literal quote checks do not independently validate scientific
relevance, clinical day-zero interpretation, complete extraction or every cell.
No rule forces DE solely because a file exists or extraction is possible.

Human tasks retain checkboxes. The existing human full-text `request.md` remains
the sole PDF collection checklist; no author contact is sent automatically.
