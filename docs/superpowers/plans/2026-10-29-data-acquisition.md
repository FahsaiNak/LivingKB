# Data-first Acquisition Implementation Plan

> Use superpowers:executing-plans inline; verify each behavior with regression tests and obtain a final independent review.

**Goal:** Acquire public original datasets from supplied OPKC papers reliably using explicit LangGraph traversal.
**Spec:** ../specs/2026-10-29-data-acquisition-design.md
**Architecture:** Preserve paper/screening code; introduce deterministic source traversal and file acquisition graph, expand corpus-required provider connectors, and close verified OPKC acquisition failures.

## Constraints and review focus

- Remain on feature/retrieval-langgraph; never modify OPKC or screening branches.
- No benchmark expected links/bytes in agent-visible inputs.
- Code owns source traversal and completion; code-only ZIP or landing page is not data success.
- Enforce public URL, archive/path and resource boundaries; do not execute repository code.
- Separate inaccessible, unsupported, unverified and actual retrieval failures; keep unresolved cases visible.

### Task 1: Acquisition graph and CLI
Files: retrieval/data_graph.py, retrieval/core/acquisition.py, retrieval/run.py, retrieval/tests/test_acquisition.py.
- [x] Write failing tests: supplied known DOI, old code-only deposit -> latest -> raw data, pending leads before stop, failed source -> other source, resource exhaustion, source-only text versus valid screening handoff.
- [x] Implement named preparation/discovery/inspection/download/finalization nodes and CLI data-first route; retain explicit literature discovery mode.
- [x] Run full suite and commit.

### Task 2: Corpus-required source connectors and archives
Files: retrieval/core/datasets.py, retrieval/core/http.py, retrieval/tests/test_datasets.py.
- [x] Audit source types across OPKC; test missed supplement/provider links, repository docs, archive members, encoding/formats and size caps.
- [x] Add only required connectors and bounded archive access. Verify real public-source acquisition and regression tests.
- [x] Run full suite and commit.

### Task 3: Complete OPKC eligibility and acquisition benchmark
Files: retrieval/evaluate.py, retrieval/core/benchmark.py, retrieval/fixtures/opkc/data_manifest.json, retrieval/docs/OPKC_DATA_ACQUISITION.md.
- [x] Record the complete audited corpus and verified paper/source/reference mappings; retain unknown cases and provenance.
- [x] Run data-first acquisition on every confirmed accessible case, improve actual misses, and repeat only affected cases.
- [x] Report per-paper and per-artifact coverage without excluding public-source failures. Run full tests, independently review, commit and document remaining limits.

Acceptance remains open: the 134-paper audit has 10 verified reference inventories and 124 unresolved inventories/accessibility decisions. Do not claim every publicly accessible OPKC dataset is covered.
