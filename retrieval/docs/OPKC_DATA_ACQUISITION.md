# OPKC data acquisition validation

2026-10-29 · branch `feature/retrieval-langgraph` · Python 3.13.9.

The default workflow now acquires public original files from supplied papers using deterministic
LangGraph nodes. Literature discovery remains a separate model-driven mode. Known papers are
eligible, and screening conversion failure does not by itself block data-source acquisition.

## Acceptance status

**The full requirement is not yet met.** All 134 DOI entries in the current OPKC snapshot were
attempted. Ten papers have verified raw-source reference inventories: all **27 / 27 files** match
OPKC SHA-256 hashes. All 27 persisted downloaded/extracted files were independently rehashed.
The remaining **124 papers have unresolved reference inventories or accessibility**. They are not
classified as having no public data. `all_public_data_acquired` remains **false**.

| Paper | Reference data files matched |
| --- | ---: |
| Jones2021 | 5 / 5 |
| Alahakoon2025 | 7 / 7 |
| Russell2024 | 1 / 1 |
| Kissler2023 | 1 / 1 |
| Hakki2022 | 1 / 1 |
| Wongnak2024 | 1 / 1 |
| Vuong2024 | 1 / 1 |
| PenaMosca2025 | 1 / 1 |
| Facciuolo2025 | 1 / 1 |
| Savela2022 | 8 / 8 |

These inventories validate unchanged OPKC source copies, not every file that a paper might expose.
Savela's annotation PDF was also acquired but is excluded from the 27 data files. Figure-derived
Eales tables found in a public analysis repository are not counted as independent raw-data oracles.
Scientific suitability, figure digitization and harmonization remain downstream work.

## Corpus audit and evidence

- `fixtures/opkc/source_audit.json`: all 134 DOI entries, availability text, source URLs, supplements
  and source failures; snapshot of the working literature list, SHA-256
  `30863808d34d21c948db726cb03df42bf976d6f35bf2e193531ef55de8659531`.
- `fixtures/opkc/data_manifest.json`: evaluator-only paper/source provenance, expected original
  filenames, hashes and OPKC paths. No expected links or reference bytes are given to the agent.
- `fixtures/opkc/acquisition_audit.json`: compact per-paper outcomes and rescored reference checks.
- OPKC reference commit: `1bf152ff24919fa46ece7b9bbaf1978ad8a34484`. OPKC was read only;
  its pre-existing literature-list edit was preserved.

The full run returned source/data candidates for 56 papers. Overall statuses: 55 unresolved paper
sources, 71 partial acquisitions, 6 resource-limited acquisitions, and 2 with no recorded source/file
errors. These statuses are operational outcomes, not scientific eligibility judgments. A partial or
resource-limited paper can match its known raw references while retaining other failed leads.

The audit combines completed exploratory cases with later retries for Savela and Alahakoon.
Earlier cases may retain failures fixed later; the 134 cases were not all rerun under one final
code snapshot. Acquisition artifacts were rescored offline against the current manifest; resumed
cases recompute eligibility and file checks rather than copying stale benchmark judgments.

Local final rescoring evidence: `retrieval/outputs/eval/datasets_20261029T195652427693Z_rescored/results.json`.
Acquired files and full per-source errors remain under ignored `retrieval/outputs/`; compact
source/reference evidence is committed. Reference-file matches do not imply that all public data
has been found.

## Checks and resolved failures

- **83 offline tests pass**, including the existing screening loader/schema contract tests.
- Old Jones deposit -> latest deposit -> repository -> compressed files: five original raw files match.
- GitHub API quota failure: public codeload fallback, preserving the available branch/revision;
  README dataset links are followed, including README.txt and documentation inside archives.
- Plot PDFs and software dependency links no longer crowd out raw data. Data directories are
  prioritized before candidate caps; Alahakoon's seven observation CSVs now match.
- PMC HTML/404 supplementary responses: resolve exact DOI and filename from NCBI's official
  public-cloud metadata. Ke2022 raw data and other supplements download through that route.
- Legacy Caltech pages: recognize `/files/<filename>/content`, follow the public storage redirect,
  and preserve original files. Eight Savela data files match.
- Archive extraction preserves original bytes, rejects traversal/symlinks, bounds expansion and
  surfaces truncation. Code-only archives and HTML landing pages are not empirical-data success.

Provider implementation references: [NCBI public-cloud access](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/)
and its [current file/metadata layout](https://pmc-oa-opendata.s3.amazonaws.com/README.txt).

## Reproduce

From the repository root:

```sh
.venv/bin/python -m pytest retrieval/tests -q
.venv/bin/python retrieval/run.py --doi 10.1126/science.abi5273
.venv/bin/python retrieval/evaluate.py datasets --corpus --opkc-root ../OPKC --quiet
```

For an interrupted audit, `--resume-from <run-directory>` reuses completed artifacts and re-scores
against the current manifest. Keep the referenced original inboxes for semantic comparisons.

## Remaining work toward full coverage

Complete independent source/reference inventories for the 124 unverified cases; resolve readable
publisher/preprint versions and unsupported public repositories; distinguish actual restrictions
from browser challenges and temporary failures. Examples still unresolved include Puhach2022 and
Wagstaffe2024 source data. Source/candidate/file/transfer limits remain explicit failures; large
archives may need selective file access. The current default supports original downloadable
files and supplements, not arbitrary portal scraping or controlled-access downloads.
