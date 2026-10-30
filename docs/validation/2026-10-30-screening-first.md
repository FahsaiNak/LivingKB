# Screening-first verification — 2026-10-30

Branch: `feature/retrieval-langgraph`. The existing `screening_agent` baseline was merged into
this feature branch; the original checkout/branch and OPKC were not modified.

## Verified

- Retrieval tests: **88 passed**. Preparation reuses validated cached papers, bypasses novelty,
  excludes evaluation labels, rejects altered/outside-inbox content and runs from screening's
  directory without importing its incompatible `core` package.
- Screening tests: **63 passed**, including the original 50 demo tests. Coverage includes required
  preparation order, per-paper failure isolation, external inbox/schema/hash checks, independent
  contexts for identical paper IDs, label isolation, pending curator review, mandatory acquisition
  for data-related predictions, separate budgets, CSV and read-only XLSX previews, and post-hoc
  evaluation that includes preparation failures in the end-to-end denominator.
- The full desk has **134 distinct DOI/title entries**; references are separate. Eight reference
  statuses (`IDED`/`MA`) are unmapped and never silently converted to rejection labels.
- Independent code review found no blocking issues.

## Real-paper preparation smoke check

The real `screening/run_desk.py` entry point was run with `--prepare-only --offline` on three desk
papers using the previously recorded public-source HTTP cache. No model was invoked. All three
were prepared through PMC JATS, published to a fresh screening inbox and independently rehashed:

| Paper | DOI | Abstract fidelity |
| --- | --- | ---: |
| Kissler2023 | 10.1038/s41467-023-41941-z | 1.000 |
| Russell2024 | 10.1371/journal.pbio.3002463 | 0.917 |
| Jones2021 | 10.1126/science.abi5273 | 1.000 |

Local evidence: `screening/outputs/preparation-smoke/run/summary.json` and its sibling inbox.
The existing mock demo CLI was also checked after integration; its behavior remains unchanged.
Downloaded/converted content and run outputs remain ignored by Git.

## Limits

This verifies the workflow and file contract, not scientific model accuracy. The 134-paper desk
has not been fully screened with real models in this integration. The earlier acquisition audit
still has unresolved source/reference inventories; no new full-corpus retrieval success is claimed.
Offline mode can prepare only papers whose required network responses are cached. Missing or
invalid full text becomes a preparation failure, not an inferred screening label.

Public dataset acquisition retains supported-host, size and source-count boundaries. Previews
cover CSV, TSV and XLSX; other acquired formats require review. XLSX uses
[openpyxl's read-only mode](https://openpyxl.readthedocs.io/en/stable/optimized.html), with formula
values read from the file rather than executed. Acquisition reports remain distinct from scientific
screening judgments. Noninteractive human review remains pending; no durable cross-run curator
resume UI or downstream publication workflow was added.

The existing stages still expose separate top-level `core` packages. Run their test suites in
separate processes and install both requirements files into the same Python environment.
