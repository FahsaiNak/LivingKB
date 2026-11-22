# Shared OPKC Schema Implementation Plan

**Goal:** Screening and action read a single OPKC field contract.
**Architecture:** Shared JSON with canonical KB fields and vocabulary; each agent
keeps its existing loader and behavior. Legacy names remain accepted inputs.
**Tech Stack:** Python, JSON, pytest, pandas.
**Spec:** ../specs/2026-11-21-shared-opkc-schema-design.md

## Constraints and review focus
- Preserve all 41 existing CSV columns and values.
- Keep the nine screening essential fields and their evidenced meanings.
- Never treat study-local and global IDs as interchangeable.
- Missing ID components must not generate fabricated global IDs.
- Shared loading must work from agent directories and copied demo projects.

## Tasks
- [x] Add failing contract and ID tests covering shared paths, canonical fields,
  local IDs reused across studies, missing components and conflicting global IDs.
- [x] Build shared JSON from existing vocabulary/schema; switch loaders, default
  paths, provenance hashing, tools and demo paths. Remove duplicate definitions.
- [x] Derive recruitment GlobalIndivID in proposal normalization; emit canonical
  target keys while retaining legacy input compatibility.
- [x] Update expectations for canonical names; run screening and action suites,
  review the diff and document exact validation and limitations.

Execution: continue inline on the user's opkc_rec branch; leave changes reviewable
and uncommitted, matching the copied action baseline. No source-branch mutations.

Validation: focused contract tests were observed failing before the implementation;
15 contract/identity tests now pass. Final verification: screening 285 passed; action 138 passed, 47 live-screening
variants deselected. The focused integration test confirms recruitment proposals
retain local IDs and save derived global IDs without applying new KB rows.
Both copied KB files remain byte-for-byte equal to the source branch.
`git diff --check` passes.
Ruling: keep legacy field names as input aliases in the shared data file, while
emitting canonical names. This preserves existing proposals without maintaining
another field contract. The default schema overview retains its context-size
budget; full field meanings are requested through the existing schema tool.
