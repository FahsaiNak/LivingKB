# Empty-KB ingestion implementation plan

Goal: complete the approved audit sequence F07 → F10 → F05/F12/F13/F06 →
F04/F11/F14/F16 for machine-readable individual-level tables, using the existing
screening and action workflow. No extra recommendation/screening agent.

Design: screening emits a portable, hashed evidence bundle. Action proposes an
explicit extraction plan for a verified selected source. A deterministic extractor
reads the complete CSV/TSV/XLSX table (long or explicitly mapped wide), records
cell provenance and performs only documented conversions. It produces canonical
insert operations. Independent verification and human review see the concrete
rows and KB hash. A single-writer transaction journal records immutable before/after
artifacts and recovers an interrupted application idempotently. Unsupported plans
remain manual and do not write rows. Legacy recommendations remain reviewable.

Scope: one source per extraction plan, no implicit joins, figure digitization,
nonlinear conversion, or automatic retirement/schema migration. Missing values are
not false; new BelowLOD values are true/false/blank. Study namespaces are explicit,
global IDs are deterministic, ambiguous measurement identities block insertion.
Paper-source scientific correspondence still receives independent/human review.
The active KB remains empty throughout verification; tests use private targets.

Implementation choices: Python stdlib, existing pandas/Pydantic/LangGraph, and
openpyxl for named XLSX sheets. Keep proposal rows outside model-generated output;
recompute from source before application. Existing source branch is untouched.

- [x] 1. Test and implement portable hashed paper/artifact handoffs; check copied
  bundles, altered text/artifacts and absent evidence without fallback approval.
- [x] 2. Test and implement typed extraction plans, complete table parsing, per-cell
  provenance, row identity/essential/type constraints and documented conversions.
  Check wide layout, missing/censored values, duplicate observations, malformed
  rows, conflicting sample/namespace assignments and ambiguous mappings.
- [x] 3. Strengthen existing quote/tool evidence checks. Test invented suffixes and
  schema guidance; add row-scoped revision operations and exact cardinality checks.
- [x] 4. Integrate extraction with action graph, verifier and exact human diff;
  test recruit approval/rejection, invalid plans and changed source/KB after review.
- [x] 5. Add locked, hash-bound application journal and receipts with replay/recovery
  tests before/after CSV/index replacement; align light-mode write safeguards.
- [x] 6. Run stage regressions and an offline paper-to-insertion demonstration on
  isolated data. Update README/audit with supported scope and remaining gaps.

Review focus: no source-byte mutation after approval; no duplicate inserts on
replay; no silent omissions of table rows/cells; no model-invented categorical
constants; no lost updates between concurrent approved writers.


## Verification and implementation rulings

- 290 action tests passed with the preserved populated dataset explicitly selected;
  this includes fresh screening mock-output variants, actual threaded ToolNode use,
  empty-target extraction/application, stale hashes, independent per-row revisions,
  wide-table completeness, target header mismatch, concurrency and crash recovery.
- Against the intentionally empty default: 243 passed and 47 populated-data tests
  skipped. Those same populated tests pass in the explicit 290-test run.
- 287 screening, 194 retrieval and 5 shared-store tests passed.
- Compatibility CLI help works from another directory. Python AST checks,
  documentation links and git whitespace checks passed.
- Active CSV and derived index remain at zero rows; inspection hashes match. The
  89,721-row backup remains byte-identical to the original source branch.
- Read-only review found three gaps (wide omissions, missing raw-column bindings,
  malformed target headers); each received a reproducing regression and fix.

Ruling: automatic revisions require an extraction plan just like recruitment.
Generic quote/row-scoped recommendations remain manual because quotation existence
alone does not establish the source cell's proposed value. Light mode is strictly
recommendation-only, keeping a second mutation path from bypassing that boundary.

Ruling: approval binds to deterministic extracted rows and all dependency hashes;
application rechecks those bytes rather than rerunning interpretation/extraction.
The immutable journal preserves the exact diff and cell provenance.

Ruling: source bundles can be exported from existing ready decisions with original
source bytes. This avoids forcing a fresh acquisition/screening run. Duplicate
production entry points wrap the canonical implementation to preserve guarantees.

Remaining scope is explicit in the audit: joins, figures/PDF tables, qualitative
or unresolved censoring, cross-publication/cohort lineage, identity/schema migration,
retirement, missing-file initialization, durable screening review/recovery, release
and scientific evaluation. No actual paper was inserted into the active KB.
