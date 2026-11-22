# LangGraph retrieval agent

This branch implements LivingKB's retrieval stage with explicit LangGraph `StateGraph` workflows.
**The default task is acquiring original data from a supplied paper.** Literature discovery is a
separate mode. No chat model is needed for acquisition: Python owns source traversal, downloads,
archive extraction, budgets and completion reporting.

```mermaid
flowchart LR
    START --> prepare_paper --> discover_sources --> inspect_source
    inspect_source -->|more sources| inspect_source
    inspect_source --> download_files
    download_files -->|archive documentation links| inspect_source
    download_files --> finalize_acquisition --> END
```

The agent follows data-availability links, supplementary files, exact-DOI DataCite relations,
publisher pages, repository READMEs and related/latest deposits. Downloading code alone does not
satisfy data acquisition. It preserves original bytes and provenance and never runs repository code
or modifies OPKC. The earlier Pydantic AI implementation is preserved in Git history at commit `9ec049b`.

## Install and test

Python 3.11+; from the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r retrieval/requirements.lock
cd retrieval
python -m pytest -q
```

The offline tests use scripted LangChain chat models through the actual graph, fake network
responses at the HTTP boundary, and a frozen copy of screening's loader/schema from `cf071e4`.
They test handoff fidelity, serial budgets, retries, hallucinated deliveries and linked-data
acquisition. They do not measure a real model's scientific judgment.

PyMuPDF4LLM is constrained to 1.x because 2.0 is a metadata-only migration package; the converter
uses the existing `pymupdf4llm` import. Follow the dependency lock for reproducible evaluation.

## Run

### Human full-text fallback

When automatic paper preparation exhausts its sources, the tool returns
`status: awaiting_full_text` and saves one request per original DOI under
`<inbox>/full_text_requests/`. The JSON contains the requested/resolved DOI, title,
failed routes, reason and a question asking a human for the PDF and its version.
This is an acquisition task, not a scientific screening decision.

From the repository root, list requests and submit a local PDF:

```sh
python retrieval/tool.py requests --inbox /path/to/inbox
python retrieval/tool.py submit-pdf --doi 10.1093/aje/kwm375 \
  --pdf /path/to/paper.pdf --provided-by 'Your name' --version published \
  --inbox /path/to/inbox --offline
```

To submit a whole folder, use `submit-dir`. Filenames are only hints: a desk entry number
(`NNN.pdf` → `<run-dir>/NNN.json`, with `--run-dir`) or paper-id filename
(`10_1093_aje_kwm375.pdf`) is used when the PDF carries that request's identity (DOI in the
text, title on the first two pages). Otherwise the PDF is matched to the one pending request
whose identity it carries, so misnumbered files still land on the right request, and a DOI
cited only in the reference list does not match. Unmatched or ambiguous PDFs are skipped with
a reason; each match goes through `submit-pdf`.
`--version` is the default; `--version-override KEY=VERSION` (KEY is a filename, stem or
DOI; repeatable) marks exceptions. A whole-book PDF (40+ pages) named for a chapter request has
that chapter cut out first: the chapter's printed page range (OpenAlex) is mapped to PDF pages
using the printed page numbers, and the chapter title must open the first extracted page.
`--chapter-pages KEY=START-END` gives the PDF page range by hand. Provenance records the
source book's hash, filename and page range. The output lists accepted/rejected/skipped/error per PDF.

```sh
python retrieval/tool.py submit-dir --dir /path/to/pdfs --run-dir /path/to/desk-run \
  --provided-by 'Your name' --version published --version-override 031=author_manuscript \
  --inbox /path/to/inbox --offline
```

Submission requires an existing pending request. Use `author_manuscript` for an
accepted manuscript, or `vN` for a requested preprint revision. The DOI and normalized
title must be identifiable, with the title on the first two PDF pages and the DOI
anywhere in the PDF (some publishers print it on the final page). Matching DOI page
numbers are saved in submission provenance. A PDF that does not print its DOI (older
papers, scanned reprints) is accepted instead when the title is on the first two pages and the first author's surname
is in the PDF (usually page 1; group-authored papers list people at the end, so the pages are
recorded). Title comparison tolerates scan errors that swap l/I/1 and O/0. The first author comes from the request or, if missing, OpenAlex
(needs network). Such submissions record `identity: title_and_first_author` and an
`IDENTITY_NO_DOI` warning. Journal requests reject
explicit preprint banners, and an author-manuscript banner (NIH-PA, HHS Public Access, Europe PMC
Funders) cannot be declared `published`; a declared preprint revision must match the current
revision recorded in the request when one is available. The version is a human
declaration, not independent proof of publication status. Scanned PDFs without
extractable identity text remain pending; OCR is not added by this workflow.

The existing converter, abstract-fidelity threshold and metadata checks apply.
A rejected submission records its validation issues and stays pending. A successful
submission preserves the original PDF bytes, SHA-256, filename, provider name,
submission time and declared version. It creates `paper.md`, metadata and a
`papers.json` entry with `retrieval.route: human_pdf`. Reference labels are excluded.
PDF caption completeness remains an existing limitation.

Later preparation calls can reuse a validated human submission offline, checking
both the Markdown and retained PDF hashes. This uses the requested DOI/version
snapshot and human declaration; it does not perform a new online publication check.
The human submission command is not exposed as a screening/model tool.
Resume the original desk run as described in `screening/README.md`.

From `retrieval/`, acquire data from a supplied DOI or an existing inbox paper:

```sh
python run.py --doi 10.1126/science.abi5273
python run.py --paper-id 10_1126_science_abi5273
```

Known OPKC papers remain valid acquisition inputs; this mode bypasses the literature novelty gate.
It attempts a screening-compatible paper handoff, but a conversion failure can still provide
acquisition-only source text. Such text is excluded from `papers.json` and the report marks
`screening_handoff_ready: false`.

Literature discovery uses the model/tool LangGraph workflow and requires a tool-calling model:

```sh
ollama pull qwen3:8b
python run.py --mode literature --goal 'Find recent within-host pathogen kinetics studies since 2024'
python run.py --mode literature --seed-doi 10.1038/s41467-023-41941-z
```

The default literature model is `ollama:qwen3:8b`; `--model` and `OLLAMA_BASE_URL` override it.
`--with-data` enables dataset tools in literature mode. `domains/opkc.toml` configures scope,
read-only KB/status indexes and budgets. `--offline` requires cached network responses.

Each run saves `outputs/runs/<UTC-time>/report.json`, `trace.json` and `usage.json`.
Failures save `error.json`, trace and usage; unknown token costs remain null. The final report
cannot claim undelivered papers, and successful deliveries omitted by the model are reconciled
from deterministic tool results.

## Screening handoff

```text
desk/inbox/                 # repository root; shared with screening
  papers.json
  <paper_id>/
    paper.md
    <paper_id>.meta.json
    datasets.json           # optional, only after a successful dataset download
    data/<original-file>    # optional, original bytes; name includes a URL-derived prefix
```

- `paper.md`: title first, section headings, original availability statements, captions and plain
  URLs. JATS is preferred; PDF is a fallback. PMC's current AWS dataset supplies additional
  published-version XML/PDF sources after DOI and manuscript-status checks. Publisher HTML can
  supply linked PDFs through exact-DOI metadata or OJS paper links; previews are not converted
  into full text. New publisher/cloud downloads retain bounded public-host checks. No LLM rewrites the paper.
- Metadata: `paper_id`, DOI, title, preprint flag, version, relative `paper_md`, source URL,
  UTC retrieval time, UTF-8 SHA-256, supplement URLs, authors/date and retrieval provenance.
- `papers.json`: all metadata plus `file` relative to the inbox and the metadata file path.
  This matters because screening's loader reads the index, not the separate metadata file.

Structural errors, detected caption loss, hidden Markdown URLs, wrong-version PDFs and abstract
fidelity below 0.9 block delivery. An abstract sentence survives verbatim or as a near match
(similarity >= 0.9 to the text it aligns with), because metadata abstracts are often worded
slightly differently from print ('approximately 6 h' vs '6 h', '>or=' vs '≥', corrected numbers);
near matches are reported as a `FIDELITY_APPROXIMATE` warning. Line-break hyphenation damage
('par- ticipants') and text already matched by another sentence never count as near matches.
Short-format papers without two standard sections (reports, perspectives, old journals, book
chapters) may use the converter's other headings instead (`R1_UNSTRUCTURED` warning). Scanned
PDFs whose OCR text layer pymupdf4llm skips fall back to plain text extraction.
Missing independent abstracts or unavailable source statements
are explicit warnings; retrieval does not invent a data-availability statement. Abstract matching
cannot prove fidelity of the entire paper, and PDF caption completeness remains uncertain.
Detached XML floats and appendix captions are retained, and publisher capitalization/extended-data
labels count toward the unchanged completeness requirement. Abstract cleanup preserves scientific
inequalities and normalizes typographic hyphens. Same-DOI PMC author manuscripts are explicitly
labeled `version: author_manuscript` with a warning. A failed PDF's validation does not prevent
trying the next candidate. Failed preparations expose per-attempt `failure_type` and aggregate
`failure_types`, distinguishing source, download, conversion, validation and version problems.

When DOI metadata has no PMCID, preparation searches PMC by title through NCBI ESearch
and ESummary (up to five candidates). Both the normalized title and DOI must match;
title similarity alone never establishes identity. Successful title discovery is recorded
in `retrieval.pmc_discovery`. Existing PMCIDs are reused without another title search.
The `jats_pmc_oai` route retrieves JATS directly through PMC's OAI-PMH API, retaining
the exact source URL and requiring an embedded matching DOI. Full-text format errors
are recorded as unavailable sources. This route uses the supported API rather than
scraping PMC article pages; appearing in PMC does not guarantee API full-text availability.

Paper preparation resolves versions automatically. For bioRxiv/medRxiv and arXiv preprint
inputs, it checks the site's publication link before retrieving. After a wrong-version failure,
it checks the linked preprint or the bioRxiv/medRxiv publication index for a verified newer DOI.
eLife's official API verifies reviewed-revision DOIs and the current version of record.
The tool follows bounded, cycle-checked relationships rather than guessing from similar titles.
If the publication DOI is already the requested DOI, a blocked journal download remains a
retrieval failure; preparation does not substitute an older preprint under that journal DOI.

Online version lookups refresh metadata. A changed revision invalidates the prepared-paper
cache; current-version source files are fetched for that revision instead of using unversioned
archive copies. Offline runs use the latest cached metadata snapshot. A resolved handoff keeps
`doi` and `paper_id` for the actual retrieved paper, plus `requested_doi` and
`retrieval.version_resolution` with the verified relationship chain. `retrieval.version_check`
records the checked revision/publication version; related DOIs remain in `related_versions`.
The screening desk retains the original input DOI in its result row and accepts a changed
paper DOI only when the preparation report and saved metadata contain the same verified chain.
Acquisition by an explicit screened `paper_id` stays on that exact artifact.

On the screening branch, its existing loader can consume the inbox:

```python
from pathlib import Path
from core.paper import list_paper_ids, load_paper
inbox = Path('/absolute/path/to/LivingKB/desk/inbox')
for paper_id in list_paper_ids(inbox):
    paper = load_paper(paper_id, fixtures=inbox)
```

The screening demo CLI and mock curator still assume synthetic fixtures. This branch guarantees
loader/contract compatibility, not a production screening CLI integration. It produces no
screening labels, admission decisions or harmonized OPKC records.

## Data acquisition outputs and boundaries

Each paper receives `acquisition.json` and, after downloads, `datasets.json` plus `data/` files.
Reports distinguish source artifacts from possible data files and retain source URLs, actual
download URLs, revisions, byte counts, timestamps, SHA-256 hashes and archive member paths.
A file-format check does not establish that a file contains relevant empirical observations;
`contents_verified` and `empirical_eligibility_verified` remain false pending scientific screening.

GitHub uses immutable commit URLs when the API is available, with public codeload fallback when
rate limited. Repository plot/output directories and metadata are excluded. Zenodo, Figshare,
Caltech Data, linked publisher files and PMC supplementary files are supported; failed PMC web
files are resolved against the exact DOI and filename in official NCBI public-cloud metadata.
ZIP, tar, gzip and bzip2 extraction is bounded, rejects unsafe paths/symlinks and reads README
links without executing code. Original downloads remain intact.

Default caps: 256 downloads, 200 MB per file, 1 GB downloaded per inbox, 128 source pages,
512 candidates per listing, 500 MB expanded per archive and 5,000 archive members. HTTPS,
public-host/DNS/redirect checks, streaming byte limits and a 90-second transfer budget apply.
Truncated listings and exhausted budgets remain incomplete. Existing downloads count toward
budgets and are reused. Unsupported hosts, controlled access, unresolved paper sources and
unverified references remain visible; none are silently counted as successful acquisition.

## OPKC evaluation harness

The frozen discovery fixture contains 133 unique DOIs. The separate
`fixtures/opkc/corpus.json` contains the 134-DOI full-corpus input with DOI/title
only. This file contains no agent predictions, acquisition outcomes or reference
labels. Expected source-file hashes and provenance in `data_manifest.json` are
held on the evaluator side; agents do not receive them. Run from `retrieval/`:

```sh
python evaluate.py conversion                    # all papers, no LLM; paired JATS/PDF checks
python evaluate.py conversion --limit 3          # quick live smoke test
python evaluate.py rediscovery --cutoff 2024-01-01
python evaluate.py versions                     # four curated linking/false-link cases
python evaluate.py datasets --manifest fixtures/opkc/data_manifest.json --opkc-root /path/to/OPKC
python evaluate.py datasets --corpus --opkc-root /path/to/OPKC
python evaluate.py report
```

Every evaluation uses an isolated inbox and KB, never the default full KB. Rediscovery exposes
only pre-cutoff titles/DOIs, hides held-out targets and curator labels, and reports seen/read/
attempted/delivered recall separately. DME is uncertain and reported separately. Papers absent
from the curated list are unjudged; precision requires curator review of new candidates.

`fixtures/opkc/data_manifest.json` is evaluator-only. It freezes OPKC commit/file hashes and
expected provenance. Confirm paper-to-repository links before marking a case `verified`;
provisional cases stay unresolved; confirmed public failures remain in the recall denominator.
The full-corpus goal cannot pass while any case remains unresolved. File acquisition and
content matching are separate measurements. Immutable source files use hashes; explicitly
configured `table_rows` cases compare CSV/TSV rows independent of serialization/order and need
`--opkc-root /path/to/OPKC`. A downloaded ZIP can be checked for a reference member without
extracting or running its contents. Curated/figure-derived OPKC tables are not raw-download
oracles; reproducing their transformations is a downstream extraction benchmark.

Runs save per-item results, provenance and summaries under `outputs/eval/`. Model experiments
also save prompts, trace and usage, including failed attempts. Repeat runs with the same model,
budgets, cache and frozen corpus when comparing against the original Pydantic AI branch.
Previous experimental reports and generated acquisition audits are excluded from this integration.
Run a fresh workflow after merge at a fixed commit, and publish its reports separately.
Offline regression tests do not establish full-corpus screening accuracy.


### Central target KB

The default OPKC domain reads `../KB/opkc/kb_index.csv`, derived from the authoritative
`../KB/opkc/opkc.csv`. Default dependency setup checks derived-file hashes before
using the index. `--kb-index PATH` still selects a different explicit target.
Files under `fixtures/opkc/` are frozen evaluation inputs, not the live KB authority.
The shared schema and inspection report are in `../KB/opkc/` for all stages.
