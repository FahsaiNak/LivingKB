# Automatic DOI/version resolution — 2026-10-31

`prepare_paper` now resolves verified current versions itself. This is part of the
agent's reusable preparation tool, including the screening-first workflow and
DOI-based data acquisition. No manual DOI mapping or model-generated relationship
is required. Implementation: `799efaa` on `feature/retrieval-langgraph`.

## Behavior

- Preprint inputs check the site's publication link before retrieval. A verified
  newer publication DOI is followed automatically. For unresolved journal inputs,
  linked preprints or the bioRxiv/medRxiv reverse publication index can establish
  the relationship to a newer DOI. Similar titles alone do not authorize a change.
- A newer revision can retain its DOI. Numeric revision order, fresh online
  metadata, cache invalidation and revision-specific source files prevent an older
  manuscript from being labeled current. eLife publication versions are checked
  even when the canonical DOI stays unchanged. Offline checks use cached snapshots.
- Old and new DOIs, provider evidence and the bounded, cycle-checked relationship
  chain are saved in the report and paper metadata. Related DOIs are retained.
  Validation uses metadata for the retrieved version, including its abstract and
  publication/preprint status. Current eLife source downloads retain public-host,
  DNS, redirect and transfer limits and refresh their source bytes on preparation.
- The screening desk permits a changed DOI only when its preparation report and
  saved metadata contain the same verified relationship chain. Its result row
  retains the original input DOI. Acquisition by an already-screened `paper_id`
  stays on that exact artifact; DOI-based acquisition uses version resolution.
- A journal DOI already confirmed by the preprint site is not replaced by an older
  preprint merely because the journal download is blocked.

Providers use the [bioRxiv/medRxiv API](https://api.biorxiv.org/),
[arXiv's metadata API](https://info.arxiv.org/help/api/user-manual.html), and
[eLife's official API](https://github.com/elifesciences/api-raml). eLife revisions
must appear in its current record or version history. Unrelated API records,
unknown revisions, unverified DOI changes and resolution cycles are rejected.

## Live check of the seven previously wrong-version cases

| Requested DOI | Version lookup result | Preparation outcome |
| --- | --- | --- |
| `10.1126/scitranslmed.abo5019` | bioRxiv links to this same journal DOI | Still unresolved; journal access blocked |
| `10.7326/m20-1495` | medRxiv links to this same journal DOI | Still unresolved; published full text not retrieved |
| `10.1093/biostatistics/kxaa009` | arXiv record lists no publication DOI | Still unresolved; no verified newer DOI obtained |
| `10.7554/elife.92606.3` | eLife verifies canonical `10.7554/elife.92606`, current version of record | **Prepared successfully** |
| `10.1093/infdis/jiab337` | Latest medRxiv revision is v2 and links to this same journal DOI | Still unresolved; published full text not retrieved |
| `10.1093/cid/ciac510` | medRxiv links to this same journal DOI | Still unresolved; published full text not retrieved |
| `10.1016/j.sste.2024.100664` | arXiv record lists no publication DOI | Still unresolved; no verified newer DOI obtained |

The eLife finding corrects the earlier classification: `.3` is its current version
of record, and its canonical DOI differs from the version DOI. Both are now
recorded. eLife's API publication version is 1 and its source filenames use `v1`;
that is a separate numbering scheme from reviewed-preprint revisions `.1`–`.3`.

The final eLife check retrieved the current API-declared PDF at
`https://cdn.elifesciences.org/articles/92606/elife-92606-v1.pdf`, with abstract
fidelity 1.0. XML conversion still fails a 30-source/29-recognized-caption check,
so the tool uses its existing PDF fallback. The PDF retains a warning for 95
possible broken hyphenations. Abstract matching does not establish whole-paper
fidelity or PDF caption completeness; validation thresholds were not lowered.

The real screening desk accepted this saved handoff with the original DOI retained,
the resolved DOI recorded, schema validation and a verified Markdown SHA-256. No
screening models were run and no scientific screening labels were produced.

## Verification and saved evidence

- **139 retrieval tests and 69 screening tests pass**, in separate processes.
  Regressions cover verified publication links, API identity mismatches, numeric
  revision order, newer publication versions under the same DOI, refreshed source
  bytes, stale-cache rejection, cycles and unrelated prepared DOIs.
- Initial live preparation covered all seven cases. After tightening source/cache
  freshness, the recovered eLife case was rechecked with the final code and then
  passed through the actual screening desk in preparation-only mode.
- Raw API responses, HTTP traces, paper outputs and code hashes are under ignored
  `retrieval/outputs/version-resolution-20261031/`: `live/` contains all seven
  initial outcomes; `final-elife/` contains the final handoff and desk validation.
- Compact results: `2026-10-31-version-resolution.summary.json`.
- No human labels were supplied to the tool. No PaperScraper integration, model
  changes, prompt changes or reference-label mapping changes were made. Real model
  calls and tokens: **zero**.
- Original screening and preparation baseline files remain unchanged. The full
  screening summary SHA-256 remains
  `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.

This is a targeted seven-case validation, not a new full-corpus benchmark. The six
remaining failures distinguish a confirmed current DOI with unavailable content
from a preprint record that provides no newer publication DOI. An absent API link
does not prove that no newer publication exists elsewhere.
