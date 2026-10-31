# Additional full-text API trial — 2026-10-31

**CORE discovery led to one additional publicly downloadable paper, which passed
the existing Markdown, metadata and screening-loader checks.** Crossref supplied
additional links but no further validated handoff. BioC returned no full text for
14 of the target PMC papers; one request remained rate-limited.

This is an isolated validation trial, not a production integration. The normal
`prepare_paper` implementation was not changed.

## API coverage and outcomes

| Service | Coverage | Result |
| --- | --- | --- |
| CORE search | 45 requests attempted; seven returned HTTP 200, 38 returned HTTP 429 | Three DOI-verified matches; repository links led to the HAL recovery |
| Crossref | 45 DOI lookups returned verified records | 68 deposited links across 43 papers; 34 eligible candidate links across 21 papers; no validated recovery |
| NCBI BioC | 15 known PMC records | 14 HTTP-200 responses explicitly reported no result; one HTTP-429 response persisted on retry |
| BioC accessible control | `PMC8849374` | Returned full-text BioC JSON, confirming a working endpoint |

CORE is **partially tested**, not exhausted. Its anonymous full-text field stated
“Not available for public API users.” Its rate-limit headers reported a limit of
10, zero remaining allowance and a reset timestamp. No CORE API key was configured
or used. Rate-limited searches are not classified as papers absent from CORE.
Four linked CORE output records were also fetched successfully.

Crossref returns metadata and full-text links, not the content itself. Links
marked only for similarity checking were excluded from this trial. The selected
CORE/Crossref candidates produced 41 distinct URL attempts. Initial results were
24 HTTP failures, four request/policy errors, three HTML responses, eight
unsupported-format responses, and two URLs returning the same HAL PDF whose
version needed inspection. The HAL version was subsequently verified as below.

The eight unsupported-format responses were Elsevier XML containing metadata
without article full text. Each was followed with an explicit `view=FULL` request;
all eight returned HTTP 401 with `AUTHENTICATION_ERROR` / `Invalid API Key`.
A newly observed De Gruyter Brill XML link was separately tested and returned
HTTP 202 with an empty body. These outcomes do not establish that institutional
or authenticated access would fail.

## Recovered paper

- DOI: `10.1093/aje/kwm375`.
- Title: *Time lines of infection and disease in human influenza: a review of
  volunteer challenge studies*.
- Source: [HAL repository PDF](https://hal.inrae.fr/hal-02668741/document), found
  through CORE's DOI-verified work and output records.
- Twelve-page PDF, including a repository cover sheet. The first article page
  (PDF page 2) contains the publisher typesetting, journal, volume/issue,
  pagination, requested DOI and publication date. Its version was verified from
  those article details, rather than inferred from CORE's unknown version field.
- Existing converter output: 58,332 characters; independent-abstract fidelity
  **1.0**, above the unchanged 0.9 requirement. The original Europe PMC abstract
  was reused from the prior evidence cache.
- Metadata schema and Markdown SHA-256 passed the actual screening loader with
  `verify=True`. No reference label was included. The handoff retains the source
  URL, source hash and explicit trial/version evidence.
- A missing availability-section warning remains. Abstract matching does not
  establish whole-paper fidelity, and PDF caption completeness remains uncertain.

The saved trial handoff is under
`retrieval/outputs/additional-api-20261031/hal-validation/inbox/`.
It is not automatically retrievable by the unchanged production tool yet.

## Counts, scope and reproducibility

There are now **75 accumulated validated full-text artifacts** if this trial
recovery is included, leaving 59 papers without such artifacts. The last
production preparation coverage remains **74/134**, with 60 unresolved; the full
corpus was not rerun and the new sources were not integrated. No screening models
were run, so screening accuracy and screening coverage have not changed.

The original screening summary, preceding 45-paper results and production source
files were hash-checked unchanged. No model calls, model tokens or new screening
records were produced. Production tests were not rerun because production code
was unchanged; its preceding verification remains 150 retrieval and 69 screening
tests passing.

Downloads used explicit, finite trial-only host additions for repository and
publisher domains found in the DOI-verified responses. Public-DNS, HTTPS, port,
redirect and byte-limit guards remained enforced. Nonstandard-port links were
not admitted. Production host policy was not edited. Some prior metadata was
reused from caches; the new API requests and trial downloads were saved to
separate caches. This was not a wholly fresh-network benchmark.

Raw responses, request logs, scripts, the CORE limit evidence and trial handoff
are preserved under ignored `retrieval/outputs/additional-api-20261031/`.
Compact per-paper results are in `2026-10-31-additional-apis.summary.json`.

Provider documentation: [CORE API](https://core.ac.uk/services/api),
[Crossref full-text links](https://www.crossref.org/documentation/retrieve-metadata/text-and-data-mining/),
[BioC PMC API](https://www.ncbi.nlm.nih.gov/research/bionlp/APIs/BioC-PMC/), and
[Elsevier Article Retrieval](https://dev.elsevier.com/documentation/ArticleRetrievalAPI.wadl).
