# LangChain Retrieval Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Deliver a LangChain paper and linked-dataset retrieval agent compatible with screening, evaluated on OPKC.
**Architecture:** Retain deterministic sources, conversion and cache code. Use LangChain's agent factory for decisions; enforce budgets, handoff validation and dataset acquisition in Python. OPKC answers remain evaluator-only.
**Tech Stack:** Python 3.11+, LangChain 1.x, langchain-ollama, Pydantic, httpx, jsonschema, pymupdf4llm, pytest.
**Spec:** ../specs/2026-10-29-retrieval-langchain-design.md

## Global Constraints

- Work on feature/retrieval-langchain; preserve original retrieval and screening branches.
- Use seven paper tools plus bounded linked-dataset discovery/download tools.
- All delivered papers must match screening's metadata and papers.json loader contract.
- Never run downloaded repository code or write the KB.
- Model requests and malformed-output recovery are bounded; direct DOI runs bypass survey minima.
- Agent-visible inputs exclude benchmark answers and curator labels.

## Review Focus

- Simultaneous delivery calls cannot exceed limits or overwrite inbox entries (Task 1).
- Malformed model reports cannot invent successful deliveries (Task 1).
- Partial caption loss and intermediate fidelity must block delivery (Task 2).
- A landing page or unsafe URL cannot become a successful data download (Task 3).
- Reformatted reference CSVs and unjudged new papers must not become false failures (Task 4).

### Task 1: LangChain orchestration and CLI
**Files:** retrieval/agent.py, retrieval/run.py, retrieval/requirements.txt, retrieval/tests/test_agent.py.
**Interfaces:** make_deps retains existing deterministic dependency shape; build_agent(deps, model) returns a LangChain graph; run_agent(prompt, deps, model) returns a validated report and messages.
- [x] Replace Pydantic AI scripted tests with LangChain BaseChatModel scripts that exercise search, delivery, malformed calls/reports, serial budgets and phantom deliveries; observe failure.
- [x] Port tools to LangChain, add bounded middleware and verified structured report; port CLI and usage collection.
- [x] Run complete retrieval suite; commit orchestration and tests.

### Task 2: Strict paper handoff
**Files:** retrieval/core/validate.py, retrieval/core/retrieve.py, retrieval/core/convert.py, retrieval/tests/test_convert.py, retrieval/tests/test_handoff.py.
**Interfaces:** retain retrieve(deps, doi, route, related_versions); preserve full metadata in papers.json. Tests load actual screening core.paper via a frozen reference loaded without package collision.
- [ ] Add failing tests for partial captions, fidelity 0.5..0.9, supplementary URL preservation, exact hash/path and real screening loader/quote checks.
- [ ] Enforce losses as errors; surface absent source statements and missing fidelity references without inventing paper text. Resolve supplement links; use deterministic delivery writes.
- [ ] Run complete suite and commit handoff changes.

### Task 3: Linked datasets
**Files:** retrieval/core/datasets.py, retrieval/agent.py, retrieval/tests/test_datasets.py.
**Interfaces:** discover_data_sources(deps, paper_id, url=None) returns source-linked candidate URLs; retrieve_dataset(deps, paper_id, url) saves original bytes and an auditable manifest. Candidate URL must originate in delivered paper or its discovered repository/supplement listing.
- [ ] Add failing HTTP-fixture tests for paper-to-repository discovery, correct raw file download/hash, missing/wrong files, landing-page rejection, private-address rejection and byte/file budgets.
- [ ] Implement GitHub tree and Zenodo record listing plus explicit paper/supplement links, bounded downloads and optional metadata manifest. Tools never execute source code.
- [ ] Run complete suite and commit acquisition support.

### Task 4: OPKC benchmark and documentation
**Files:** retrieval/evaluate.py, retrieval/core/benchmark.py, retrieval/tests/test_benchmark.py, retrieval/fixtures/opkc/data_manifest.json, retrieval/README.md, README.md.
**Interfaces:** evaluator creates isolated time-split KB/inbox and frozen acquisition cases; hashes or semantic table matching use only evaluator-visible references.
- [ ] Add failing tests for time split/label isolation, seen-vs-delivered metrics, changed CSV serialization, wrong raw files and unjudged candidates.
- [ ] Port conversion/rediscovery/version experiments to LangChain; add dataset experiment using curator-verified manifests, provenance and explicit unverified-case reporting.
- [ ] Document exact setup, CLI/handoff/evaluation commands and limits; run offline suite, CLI smoke checks and available live network/model checks; commit.

### Final review
- [ ] Fresh reviewer checks whole branch; resolve material findings with regression tests.
- [ ] Verify final diff, complete suite and preserved screening checkout; report branch, commits, checks and live-validation limits.
