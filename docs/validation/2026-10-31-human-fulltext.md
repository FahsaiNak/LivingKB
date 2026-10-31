# Human full-text PDF fallback — 2026-10-31

When `prepare_paper` exhausts retrieval routes, the paper now remains
`awaiting_full_text`. It has no screening record or exclusion label. A durable
JSON request identifies the original/resolved DOI, title, attempted routes,
failure reasons and a question asking a human to supply the PDF and its version.
Technical failures without a normal retrieval report remain preparation failures.

## User workflow

From the repository root, use the same inbox and desk output directory:

```sh
python retrieval/tool.py requests --inbox /path/to/inbox
python retrieval/tool.py submit-pdf --doi 10.1093/aje/kwm375 \
  --pdf /path/to/paper.pdf --provided-by 'Your name' --version published \
  --inbox /path/to/inbox --offline
python screening/run_desk.py --desk /path/to/desk.json --inbox /path/to/inbox \
  --output /path/to/existing-run --resume
```

Use `author_manuscript` for an accepted manuscript, or `vN` for a requested
preprint revision. Add `--prepare-only` to the resume command to avoid model calls.
The command-line runner prints the count of papers needing a PDF. Requests live
under `<inbox>/full_text_requests/`; resolved requests remain as provenance but
are omitted from the pending list. An automatic recovery also closes its request.

Submission requires a pending request. The requested DOI and normalized title
must be identifiable on the first two PDF pages. A longer/different DOI cannot
pass through punctuation or filename collisions. Journal requests reject
explicit preprint banners. A declared preprint revision must match the revision
recorded in the request, when known.

The original bytes, SHA-256, filename, provider name, time and declared version
are retained. Existing Markdown conversion, abstract-fidelity and metadata checks
apply. Invalid PDFs and failed conversions leave the request pending with specific
validation issues. Successful submissions publish screening-compatible Markdown,
metadata and `papers.json`, without reference labels. Verified DOI-resolution
relationships are preserved when the original request points to a newer DOI.

`--resume` requires an existing run and matching ordered desk identifiers/URLs.
Completed screening and pending scientific-review records are preserved without
rerunning their models or rewriting their per-paper files. Unresolved entries
are retried; a prepare-only run can advance to screening. Intermediate summaries
retain the unprocessed saved rows, including completed results later in the desk.

## Verification

**166 retrieval tests and 73 screening tests pass**, in separate processes. New
regressions were observed failing before their implementations. They cover
persistent requests, wrong titles/DOIs, preprint banners, corrupted conversion,
malformed PDFs, exact DOI boundaries, requested revisions, retained-byte tampering,
verified DOI changes, offline/URL-only resumption, automatic request resolution,
pending status without labels, preservation of completed results, and prevention
of a resume operation silently starting a new run.

The real command-line smoke test used the previously recovered HAL PDF for
`10.1093/aje/kwm375` as a validation fixture, explicitly attributed to
`Validation fixture (not a human upload)`. It exercised an offline preparation
failure, pending-request listing, real PDF submission/conversion, resolved-request
listing, cached preparation and `run_desk.py --resume --prepare-only` through the
real subprocess bridge and screening loader. Abstract fidelity was **1.0**;
source and Markdown hashes were independently rechecked. The final desk status
was `prepared`, with no scientific screening record. A missing availability-section
warning remains visible.

## Limits and preservation

The declared version is human-supplied, not independent proof of publication
status. Cached human submissions use that request/version snapshot and recheck
the stored hashes; they do not perform a fresh online publication check.
PDFs without extractable identity text, including scans, stay pending; OCR was
not added. Abstract matching does not prove whole-paper fidelity, and PDF caption
completeness remains an existing limitation. The submission command is not exposed
as a model tool. This workflow provides local JSON requests and CLI submission;
it does not add a browser upload interface or send notifications to other people.

No screening models were run and no benchmark labels, prompts or mappings were
changed. The original 134-paper benchmark summary remains byte-identical. The
smoke test reuses an already recovered paper and adds no new unique recovery or
screening prediction. Prior benchmark outputs were not rewritten or backfilled.
Evidence is under ignored `retrieval/outputs/human-pdf-20261031/`; compact results
are in `2026-10-31-human-fulltext.summary.json`.
