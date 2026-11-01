# Data-access policy and verifier — 2026-11-01

The screening workflow now distinguishes access from extraction work. After
scientific eligibility is established, verified public relevant data yield DE,
including spreadsheet/table parsing and figure digitization. Confirmed data with
no established public route yield DE-NEA and a contact task. Uncertain eligibility,
existence, required fields or deciding evidence yields DME and curator review.
DME* is retired for new records. Confirmed scientific exclusions remain NA/MO;
verified KB relationships remain DAI with review. Missing fields no longer turn
public data into DE-NEA. Unresolved exclusions become DME for a curator to decide.

## Implementation

- The Locator has `verify_data_access`: bounded CSV/TSV/XLSX previews with exact
  individual-ID, time and measurement mappings, a named XLSX sheet, and a check
  for repeated measurements of the same individual. Named Markdown tables are
  scoped to their own caption; neighboring tables cannot supply missing rows.
- The Verifier rejects public claims based only on filenames/listings and catches
  verified public sources contradicting on-request claims. Uninspected public-data
  declarations remain leads, not proof of access or a basis for claiming restricted
  access. Known-data contact fallbacks require a cited author statement or access
  discovery; public candidate leads must be investigated first.
- A confirmed lack of a public route is recorded as `no_public_route_established`,
  distinct from `explicit_author_statement`; the former does not claim that authors
  promised access. Public code alone does not establish accessible measurements.
- Extraction handoffs retain location, mapped fields, recommended method, method
  status, evidence call ID, and file path/hash where available. The Critic's compact
  tool view includes mapped values rather than unrelated spreadsheet columns.
- Acquisition provenance URLs are accepted for previewing their already-acquired
  files, with source/path checks intact and stored hashes rechecked. Unrelated
  URLs remain rejected. Previewing does not execute formulas or run repository code.
- New screening records use schema 1.1, `data_access` and `human_tasks`. Historical
  1.0 records remain readable under their original outcomes. New DME records require
  curator review; retired labels cannot be introduced by curator input.
- Desk runs generate checkable `human_tasks.md` for contact and review, preserving
  checked items on resume. Existing PDF collection work stays in its original
  checklist. No emails or other author messages are sent automatically.

## Verification

**107 screening tests and 167 retrieval tests pass**, run separately. New
regressions were observed failing before fixes: public-access labeling, DME review,
required-field completeness, source-preview enforcement, public/on-request
contradictions, named-table boundaries, acquired-source URL previews, unsupported
eligibility, curator uncertainty and checkable task persistence. An explicit
raw-data-on-request statement is not mistaken for a public-data declaration.
The five demo papers exercise the full graph and schema 1.1 handoffs. Scripted
responses validate the harness, not real scientific accuracy.

A production-backend check used the previously acquired Savela XLSX
(10.1128/jcm.01785-21, Fig_2B_data.xlsx). Its Sheet1 preview contains Participant,
Days Post-Enrollment and Viral Load N1 (copies/mL), with 11 sample rows. The
verifier accepts the mapped preview and rejects an on-request claim citing that
same source. The source hash is retained. This check reused saved bytes with no
network or model calls; it did not modify the old run. Raw evidence is in ignored
screening/outputs/access-policy-smoke-20261101/results.json.

Historical schema validation still gives 36/37 valid baseline records, 21/21
human-PDF records and 24/24 prior DE-cohort records. The original baseline summary
is unchanged, SHA-256
ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a.
Existing benchmark predictions and uploaded PDFs were not rewritten.

## Limits and next evaluation

A bounded preview demonstrates structure and repeated mapped measurements, not
complete extraction or independent semantic correctness of every field. Reader
eligibility and Critic evidence checks still matter; a calibration dataset must
not be confused with clinical kinetics merely because both have time/value columns.
Wide tables, unsupported formats and inconclusive previews remain unverified.
A figure caption confirms the location in the validated paper, not image pixels,
axes/scales or digitized points: its method remains suggested, its scope is
caption_only, and visual confirmation is requested without downgrading public
access to DE-NEA. Complete extraction belongs to the next agent.

The 29-paper DE/DIGESTED cohort will be rerun in a separate output directory under
this policy. Reference labels remain post-hoc only; all earlier results are retained.
No improved real-model accuracy is claimed by these implementation tests.
