# Screening-first Implementation Plan

> Implement inline with superpowers:executing-plans; obtain an independent final review.

**Goal:** Start screening from a label-free desk and require validated paper preparation before model decisions.
**Architecture:** Integrate screening baseline into the current feature branch. Reuse deterministic retrieval via a JSON tool process, with separate paper and dataset capabilities. Add context-specific paper/tool sources without changing the synthetic demo defaults.
**Tech Stack:** Python, existing LangGraph, JSON Schema, current retrieval converters.
**Spec:** ../specs/2026-10-29-screening-first.md

## Global constraints
- Work on feature/retrieval-langgraph; original screening_agent and OPKC stay unchanged.
- No gold labels or human decisions in model inputs or automatic curator responses.
- Failed preparation never publishes an invalid handoff or becomes a scientific rejection.
- Keep fixture demo commands working; no synthetic repository evidence in real runs.

## Review focus
- Cached papers altered after publication must be revalidated before screening.
- Identical paper IDs in different inboxes must not share stale cached content.
- Missing/failed full text must prevent all model calls and leave other desk papers processable.
- Human labels must not influence pending review, KB lookup or recorded predictions.
- Module-name collisions must not cause a preparation tool to import screening's core package.

### Task 1: Preparation and tool interface
Files: retrieval/core/preparation.py, retrieval/tool.py, retrieval/tests/test_preparation.py.
- [x] Write failing tests for known DOI preparation, valid-cache reuse, tamper/validation failure and JSON subprocess usage.
- [x] Implement preparation with existing conversion/validation code and a label-free tool protocol.
- [x] Run retrieval suite and commit.

### Task 2: Screening desk and required graph node
Files: screening/desk.py, screening/desk_graph.py, screening/run_desk.py, screening/core/paper.py, screening/core/steps.py, screening/core/tools.py, screening/screener_graph.py, screening/tests/test_desk.py.
- [x] Test required preparation order, failure isolation, external inbox integrity, missing gold access and pending human review.
- [x] Add label-free desk loading, retrieval tool adapter and external paper/tool context.
- [x] Wire prepare -> screen -> persist graph; retain original demo behavior.
- [x] Run both suites separately, then commit.

### Task 3: Corpus fixture and verification
Files: screening/fixtures/opkc/desk.json, screening/fixtures/opkc/human_labels.json, screening/README.md, README.md.
- [x] Freeze all 134 desk entries and isolate human labels; test coverage and label mapping.
- [x] Verify real cached paper preparation and a controlled external-paper screening through the graph.
- [x] Independently review, run final checks, document limitations and commit.

Verification completed on 2026-10-30: retrieval88 + screening63 tests, independent review, three real cached paper handoffs. Full134 real-model screening remains a separate experiment.
