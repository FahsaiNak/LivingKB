# OPKC preparation repairs — 2026-10-31

**18 of the 79 preparation failures now produce validated screening handoffs.**
All 55 original handoffs still pass the updated Markdown, independent-abstract,
metadata-schema, file-hash and actual screening-loader checks. Combined preparation
coverage is **73/134 (54.5%)**, up from 55/134 (41.0%). **61 remain unresolved.**
This is preparation coverage, not screening-label accuracy or dataset completeness.
No screening models were rerun and no new screening records or labels were produced.

Implementation: `7c2121d` on `feature/retrieval-langgraph`.

## Changes tied to observed failures

- Captions already present as `FIG`, `TABLE`, extended-data and appendix labels were
  falsely rejected by the case-sensitive caption recognizer. Recognize those labels
  while retaining the source-caption count requirement and missing-caption tests.
- Recover detached XML floats and figures/tables skipped by the section traversal,
  once per source element. Detached floats are part of the
  [JATS article structure](https://jats.nlm.nih.gov/publishing/tag-library/1.4/element/floats-group.html).
- Replace regex removal of abstract HTML, which could delete text between scientific
  `<` and `>` signs, with HTML parsing. Normalize typographic hyphens consistently
  in retrieval fidelity and screening quote checks; broken words remain rejected.
- A PDF failing content validation no longer prevents trying another discovered
  PDF. Include additional OpenAlex locations explicitly marked as open published
  versions, without adding submitted-version alternatives from that list.
- Add fallback discovery from the
  [current PMC cloud dataset](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/), verifying
  PMCID, DOI and published-version metadata. Do not assume a larger version number
  is the publisher version. Reject cloud XML that lacks a full-text body.
- Discover publisher-linked PDFs only when article DOI metadata matches exactly.
  Support standard citation PDF metadata and OJS paper links. These downloads use
  public-host/DNS checks, redirect validation and transfer limits. Stale HTTP DOI
  redirects are upgraded to HTTPS before requesting the target; HTTP is never sent.
- Retain the existing handling of same-DOI PMC author manuscripts, but identify
  them as `author_manuscript` with an explicit warning instead of calling them
  publisher typeset text. Wrong-DOI preprint substitution remains blocked.
- Record source, download, conversion, content-validation, metadata-validation and
  version failures separately. Exhausted routes are no longer all described as
  validation failures.

## Recovered handoffs and limits

| Route | Recovered |
| --- | ---: |
| PMC XML | 15 |
| Preprint XML for the supplied preprint DOI | 2 |
| Published PDF obtained through PMC cloud | 1 |
| Total | 18 |

Savela2022 (`10.1128/jcm.01785-21`) now passes from its existing XML: all three
captions were already present under uppercase labels. Nature extended-data captions
and detached PMC figures are also retained and counted. The Lancet paper
`10.1016/s0140-6736(03)13410-1` passes through a published cloud PDF with abstract
fidelity 0.933 after its XML fails fidelity.

Of the 18 new handoffs, three are explicitly labeled author manuscripts and two
are preprint version `v1`. Fourteen have abstract fidelity 1.0; one has 0.917 and one
0.933. Two letters have no usable independent abstract and retain
`FIDELITY_UNVERIFIED` warnings. Missing availability sections also retain warnings.
The 0.9 fidelity threshold and source-caption requirement were not lowered.
Abstract matching does not establish whole-paper fidelity. XML source figure/table
counts were rechecked for the 17 new XML handoffs; PDF caption completeness remains
an existing limitation for the one PDF recovery.

## Remaining preparation failures

These categories overlap across the 61 unresolved papers and must not be added:

| Recorded failure type | Papers |
| --- | ---: |
| Download blocked | 40 |
| No supported source on at least one attempted route | 33 |
| Unsupported host or non-public DNS result | 21 |
| Content validation failed | 9 |
| Wrong version/DOI | 7 |
| Other download failure | 2 |

These are operational observations, not evidence that all 61 papers lack public
full text. In particular, the Journal of Statistical Software paper
`10.18637/jss.v098.i10` exposes a paper PDF, verified by a separate discovery probe,
but the bounded production fetch rejects the host's non-public DNS result in this
environment. The guard remains enforced, so it is not counted as recovered.

General publisher HTML-to-Markdown conversion is **not implemented in this change**.
The inspected Nature page for `10.1038/s41564-024-01668-z` exposes an abstract and
back matter without the main narrative. The eLife URL for `10.7554/elife.92606.3`
resolves to content carrying a different DOI. Neither is admitted as the requested
full-text paper. Remaining abstract mismatches and metadata citation differences
are kept visible; they are not accepted through approximate semantic matching.

## Verification and reproducibility

- **119 retrieval tests and 66 screening tests pass**, in separate processes.
  New regressions were first observed failing, including genuine caption loss,
  corrupted inequalities, damaged words, failed-PDF fallback, abstract-only XML,
  publisher DOI mismatch and HTTPS-only redirect handling.
- The final handoff audit independently verifies metadata JSON schemas, all 73
  saved Markdown hashes and loading through the current screening loader. The new
  handoffs contain no evaluation labels. No human reference-label file was used.
- All 79 original failures are accounted for by unique DOI. The first replay
  completed preparation for every case. Later source-discovery checks reused the
  18 validated outputs and retried the unresolved cases; all 18 outputs were then
  independently revalidated under the final code. Original successful handoffs
  were rechecked, not reconverted or overwritten.
- Responses from the previous live run were read from its cache; uncached requests
  went online into separate caches. This is not a fresh-network or timing benchmark.
- Local raw evidence, caches, scripts and checkpoints are under ignored
  `retrieval/outputs/preparation-repair-20261031/`. `verified-pass/results.json`
  contains the final 79 outcomes; `verified-pass/provenance.json` records code
  hashes; `validate_results.py` checks the saved outputs without network access.
- Compact committed results: `2026-10-31-preparation-repairs.summary.json`, including
  all recovered and unresolved DOIs, versions, fidelity scores and failure groups.
- The original screening summary remains byte-identical, SHA-256
  `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.
  Screening models, prompts, label mapping, OPKC files and baseline outputs were
  unchanged. PaperScraper was not integrated. Model calls and tokens: **zero**.
