# PaperScraper trial against failed OPKC preparations — 2026-10-31

**Result: no additional full-text bodies or screening handoffs recovered.**
This was a targeted live trial of 12 of the 79 baseline preparation failures:
10 Elsevier DOI candidates and two Springer book chapters. The other 67 failures
were not tested with PaperScraper. These results do not establish that the papers
are unavailable through other sources or institutional access.

| Candidate group | Papers | Observed result |
| --- | ---: | --- |
| Elsevier / ScienceDirect | 10 | All returned publisher access-error pages containing `CLOUDFLARE_ERROR_1000S_BOX`; the parser then failed on absent article metadata |
| Springer chapters | 2 | Public API does not register Springer; direct use of its parser encountered unavailable pages on canonical chapter URLs |

## Compatibility and scope

The upstream source was pinned to `47399fbdf206bd74bf175481a5a2a979737882a1`.
The unchanged `PaperScraper()` constructor fails with current Selenium:
`TypeError: WebDriver.__init__() got multiple values for argument 'options'`.
Its bundled driver is a Linux x86-64 executable, incompatible with this Mac.
For the live extraction trial, current Selenium created an isolated headless Chrome
driver; only upstream constructor initialization was bypassed. Upstream extraction
code was unchanged. Chrome version and driver version are in the compact results.

The README's Springer support claim overstates public-API coverage:
`PaperScraper.__import_all_scrapers()` registers ScienceDirect, ACS, PMC and RSC,
but omits Springer. Springer was therefore tested separately by directly invoking
its existing parser. PMC's `get_body` and `get_abstract` are unimplemented, so it
was not counted as an additional full-text route for this trial.

The 12 cases were selected from baseline failures by Elsevier and Springer DOI
prefixes, not human screening labels. DOI redirects and Crossref metadata located
publisher URLs. A follow-up covered one ScienceDirect URL missed when Crossref
discovery failed and canonical `/chapter/` URLs for both Springer cases. In total,
14 browser page captures cover 12 unique papers. The browser was anonymous and
did not use institutional credentials. Publisher access checks were not bypassed.

No parser returned a full-text JSON body, so Markdown conversion, caption fidelity,
metadata-schema validation and screening were not reached. Zero handoffs reflects
failure before those checks, rather than 12 Markdown validation rejections.
No models or agents were called and no screening decisions were produced.

## Evidence and preservation

- Compact paper-level results: `2026-10-31-paperscraper-trial.summary.json`.
- Ignored local evidence: `retrieval/outputs/paperscraper-trial-20261031/`, including
  pinned upstream source, isolated dependencies, `trial.py`, `recheck.py`, captured
  HTML, `trial.json`, `recheck.json` and logs. Raw pages may contain network details;
  the compact committed results omit their visible-text excerpts.
- Every recorded page SHA-256 was independently checked against saved bytes.
- Original screening summary SHA-256 remains
  `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.
- Production code, dependencies, prompts, models, validation rules, baseline files
  and OPKC reference data were unchanged. Human labels were not used.

Source inspected: [NLPatVCU/PaperScraper at the tested commit](https://github.com/NLPatVCU/PaperScraper/tree/47399fbdf206bd74bf175481a5a2a979737882a1).

## Implication

This trial provides no evidence for integrating PaperScraper unchanged as the
solution to the 79 preparation failures. Publisher HTML remains a plausible
additional route, but this package needs runtime and dispatcher repairs, and those
repairs alone would not address the observed publisher access failures. Improving
our existing XML conversion and testing accessible HTML sources separately is a
better next experiment; retain existing completeness and version checks.
