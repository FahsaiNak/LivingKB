# Human-supplied PDF import — 2026-11-01

**43 of the 59 requested PDFs were supplied. 23 now have validated screening
handoffs; 20 supplied files need further review, and 16 requests have no PDF.**
The working checklist at
`screening/outputs/opkc-human-fulltext-20261031/request.md` preserves the user's
collection checkmarks and annotates import status separately. A checked collection
box does not mean validation or screening has passed.

| Result | Papers |
| --- | ---: |
| Validated and imported | 23 |
| Supplied; identity review needed | 10 |
| Supplied; content/fidelity checks failed | 6 |
| Supplied; section/document-boundary review needed | 4 |
| PDF not supplied | 16 |

## Import and identity checks

All supplied originals were inventoried and SHA-256 checked unchanged after
processing. Imports used the production `submit_pdf` path with the provider
recorded as `User (PDFs supplied in this chat)`. Every successful handoff was
independently loaded through the actual screening loader with schema and Markdown
hash verification. Retained source hashes were independently rechecked, and no
reference labels entered the handoffs.

Real publisher PDFs exposed an overly narrow importer check: several put their
DOI on the last article page, beyond the first two pages. The importer now scans
the PDF for an exact, boundary-checked DOI and records its matching page numbers.
It still requires the normalized title on the first two pages, rejects journal
requests bearing preprint banners, and retains the unchanged Markdown, fidelity,
caption and metadata checks. The new regression was observed failing before the
fix. **167 retrieval tests and 73 screening tests pass**, run separately.

## Special cases handled

- `042.pdf` was a complete book. The requested RSV chapter was extracted from PDF
  pages **50–77**, corresponding to printed chapter pages **41–68**, into a separate
  working PDF. Its title and DOI match the request. It passed the existing
  structural checks with an explicit `FIDELITY_UNVERIFIED` warning because no
  independent abstract was available in the request. The handoff records both
  derived-source provenance and the parent book's hash/page range.
- `026.pdf` was also a complete book. The *Influenza in Man* chapter was extracted
  from PDF pages **172–233** into a separate working copy. Its requested DOI is
  not printed in that copy, so it remains pending identity review. The original
  book remains untouched.
- `044.pdf` is preprint **v3**, with a revised title. The official preprint API
  confirms the unchanged DOI, revised title, abstract, revision and posting date
  **2026-05-02**. The request preserves its previous title and records the metadata
  update. The current revision passed validation and was imported as a preprint.
- `031.pdf` and `043.pdf` identify themselves as author manuscripts. They were
  submitted as such, but remain pending because the DOI was not identifiable in
  the PDF. They were not relabeled as published versions.

## Why supplied files remain pending

Ten files lack an identifiable requested DOI. Some are clearly older papers or
author manuscripts; this is an identity-verification limitation, not proof that
the uploaded paper is wrong. Their requests now state that the PDF has already
been supplied and should not be downloaded again merely to address that check.

Six files fail the unchanged 0.9 independent-abstract fidelity threshold:
`001.pdf`, `002.pdf`, `010.pdf`, `039.pdf`, `047.pdf`, and `059.pdf`.
Observed differences include lost compound hyphens, damaged mathematical symbols,
and a substantive reference-text discrepancy. For `010.pdf`, the uploaded abstract
reports a confidence interval of **30–57%**, while the saved reference abstract
reports **25–69%**. The import does not decide which revision is authoritative or
edit either number to force a match. A source/version check is still needed.

Four files have no recognized second-level section headings: `037.pdf`, `038.pdf`,
`041.pdf`, and `055.pdf`. The Science PDFs also require attention to adjacent
articles or supporting material present in the downloaded document. No artificial
sections were inserted just to satisfy the validation count.

All 20 retain their original files and specific validation errors. They remain
unscreened; technical preparation failures do not produce scientific exclusions.

## Coverage and preservation

Including previously validated automatic/trial artifacts, the accumulated count
is **98/134 papers with validated full-text artifacts**, with 36 remaining:
20 supplied-but-pending and 16 not supplied. These artifacts span prior evidence
folders and the new import inbox; this is not a fresh consolidated 134-paper run
or a new screening-accuracy result.

No screening models were called and no screening records were created. The
original full-screening summary remains byte-identical. Uploaded PDFs and unrelated
user files were not modified. Raw inventories, import/retry results, diagnostic
conversions, official preprint metadata and derived chapters are under ignored
`retrieval/outputs/human-import-20261101/`. Successful handoffs are in
`screening/outputs/opkc-human-fulltext-20261031/inbox/`.
Compact per-paper results are in `2026-11-01-human-pdf-import.summary.json`.
