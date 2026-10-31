# PMC title discovery and direct API fallback — 2026-10-31

The agent's `prepare_paper` now searches PMC by title when DOI metadata does not
supply a PMCID. A new direct PMC OAI-PMH full-text route supplements existing
Europe PMC, NCBI EFetch and PMC cloud routes. The four targeted preparation retries
recovered **no additional papers**; a known accessible control successfully
produced a validated screening handoff through the new route.

## Behavior

- NCBI ESearch searches the normalized article title in the PMC Title field;
  ESummary checks up to five candidates. Both normalized title and DOI must match.
  A correction or similarly named study is not accepted merely on title similarity.
- Existing PMCIDs are reused without another title search. Preprints and current
  eLife records retain their existing authoritative-version routes.
- Discovery provenance is saved in the preparation report and
  `retrieval.pmc_discovery`. API errors are recorded separately from no match.
- `jats_pmc_oai` calls PMC's `GetRecord` API with `metadataPrefix=pmc`, unwraps its
  JATS article and retains its source URL. The embedded article DOI must match the
  requested DOI. Existing fidelity, caption, schema and hash checks still apply.
- OAI format errors are recorded as `no_source_found`; an HTTP refusal remains
  a download failure. HTTP 400 OAI error bodies are read rather than discarded.
- New title-search calls are spaced by 0.4 seconds in sequential execution.

PMC documents [title search and ESearch](https://pmc.ncbi.nlm.nih.gov/tools/get-pmcids/)
and [OAI-PMH full-text retrieval](https://pmc.ncbi.nlm.nih.gov/tools/oai/).
Its [developer guidance](https://pmc.ncbi.nlm.nih.gov/tools/developers/) directs
automated content retrieval through supported services. Accordingly, this change
uses APIs and does not scrape PMC article pages or their PDF links. Full-text API
availability is distinct from the presence of a PMC record.

## Targeted live results

| Requested DOI | Verified title-search result | Direct OAI full text | Prepared |
| --- | --- | --- | --- |
| `10.1126/scitranslmed.abo5019` | No match | No PMCID available | No |
| `10.7326/m20-1495` | `PMC7240870`, already known | `cannotDisseminateFormat` | No |
| `10.1093/infdis/jiab337` | `PMC8448437`, already known | `cannotDisseminateFormat` | No |
| `10.1093/cid/ciac510` | `PMC9278204`, already known | `cannotDisseminateFormat` | No |

All three OAI errors stated: “The document is unsupported for the given prefix.”
This establishes that the tested endpoint did not provide these records in its
full-text format. It does not establish that a paywall, embargo or specific
license is the cause. Existing publisher/Europe PMC download refusals and
wrong-version preprints remain recorded in each preparation result.

The control `10.1128/jcm.01785-21` (`PMC8849374`) returned full-text JATS through
the new endpoint. Its resulting Markdown passed abstract fidelity at **1.0**,
the source-caption check, metadata validation, and the actual screening loader's
schema and Markdown-hash checks. This paper was already prepared successfully
before this change, so it is not an additional recovery. Abstract fidelity does
not measure the entire paper's conversion fidelity.

## Verification and limits

**150 retrieval tests and 69 screening tests pass**, run separately. The new
regressions were observed failing before implementation: missing title discovery,
wrong-title/DOI rejection, OAI namespace handling, full-text format errors, direct
fallback delivery and mismatched full-text DOI rejection. Existing offline test
fixtures stub the added network boundaries.

An initial probe received two ESearch rate-limit responses. The final check used
the spaced calls and obtained all four title-search outcomes above. Raw evidence,
scripts, HTTP logs and the control handoff are preserved under ignored
`retrieval/outputs/pmc-title-fallback-20261031/`. Prior successful metadata and
source downloads were reused from read-only caches; new title searches and OAI
requests went online. This was not a wholly fresh-network benchmark.

The original full-screening summary and previous version-resolution results were
hash-checked unchanged. No models were called, no reference labels were supplied,
and no screening records were created. The accumulated prior preparation count
remains **74/134**, with **60 unresolved**; all 134 papers were not rerun under
this change. Compact results are in `2026-10-31-pmc-title-fallback.summary.json`.
