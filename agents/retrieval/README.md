# Retrieval

Gets one known paper ready for screening, and downloads the public data it links to.
There is no chat model here: every step is deterministic Python. Screening calls this
agent as a command (`tool.py`), so the two stages never import each other's code.

## Workflow

```text
DOI or publisher URL
  │
  ▼ prepare  (core/preparation.py)
  ├─ resolve the current version: follow verified preprint → published links (up to 4 hops)
  ├─ reuse the inbox copy only if DOI, paths, metadata and SHA-256 still match
  ├─ otherwise fetch full text (JATS from Europe PMC / PMC / preprint servers / eLife, PDF fallback),
  │  convert it to Markdown, validate it, and write desk/inbox/<paper_id>/
  └─ no full text available → durable request in desk/uploads/open/ for a curator
  │
  ▼ acquire  (data_graph.py, a LangGraph of plain functions)
  prepare ─► discover ─► inspect (repeat per source) ─► download
  ├─ discover: data-availability links in the paper, DataCite deposits that cite this exact DOI,
  │  the publisher page and doi.org
  ├─ inspect: walk repositories (GitHub, Zenodo, Figshare, Caltech Data, PMC supplements, ...)
  └─ download: bounded, hashed original files; archives unpacked safely; code never executed
```

## Commands

`tool.py` prints one JSON result per call. Defaults use `desk/inbox` and `desk/uploads`
at the repository root.

```sh
python agents/retrieval/tool.py prepare --doi 10.1038/s41564-022-01105-z
python agents/retrieval/tool.py acquire --doi 10.1038/s41564-022-01105-z
python agents/retrieval/tool.py requests                     # open PDF requests
python agents/retrieval/tool.py submit-pdf --doi <DOI> --pdf paper.pdf --provided-by "Name" --version published
python agents/retrieval/tool.py submit-dir --provided-by "Name" --version published   # every PDF in desk/uploads/
```

- `submit-dir` matches each PDF to the pending request whose identity it carries (DOI in
  the text, or title on the first pages); the filename (`<paper_id>.pdf`) is only a hint.
  Accepted drops move to `uploads/done/<paper_id>.pdf`; rejected ones stay in `uploads/`
  and a snapshot goes to `uploads/rejected/`. `--version-override KEY=VERSION` and
  `--chapter-pages KEY=START-END` handle exceptions and whole-book PDFs.
- `--offline` uses only the HTTP cache (`.cache/http/`).

## Outputs

```text
desk/inbox/
  papers.json                     index read by screening
  <paper_id>/
    paper.md                      full text as Markdown (not tracked in Git)
    <paper_id>.meta.json          DOI, title, version, source, retrieval provenance, content hash
    datasets.json                shared acquisition cache manifest
    data/<sha256>-<original-file>          original bytes with source URL and SHA-256 (not tracked)
    human/<sha16>.pdf             accepted human PDF (chapter cut-outs: <sha16>_p<a>-<b>.pdf)
desk/uploads/
  <paper_id>.pdf                  drop folder
  open/<paper_id>.json            requests awaiting a PDF
  done/<paper_id>.json, .pdf      resolved requests and accepted drops
  rejected/<paper_id>-<sha16>.pdf snapshots that failed validation
```

Download sizes are capped (by default 200 MB per file, 1 GB per inbox, 500 MB per
unpacked archive). Unsupported hosts, controlled access and exhausted budgets stay
visible in the report and are never counted as successful acquisition. A downloaded
file is not evidence of relevant data; screening decides that.

## Code

| File | Role |
| --- | --- |
| `tool.py` | Command-line entry point used by screening and curators |
| `deps.py` | Shared setup: domain settings, HTTP cache, known papers, inbox |
| `data_graph.py` | Data-acquisition graph |
| `domains/opkc.toml` | OPKC domain settings and caps; the target-KB index path |
| `core/preparation.py`, `retrieve.py`, `convert.py`, `validate.py`, `versions.py`, `sources.py` | Version resolution, fetching, conversion and validation |
| `core/acquisition.py`, `datasets.py`, `data_links.py`, `data_providers.py`, `archives.py` | Data discovery and safe download |
| `core/human_fulltext.py` | PDF requests and curator submissions |
| `core/http.py`, `core/kb.py` | Cached public HTTP; papers already known to the KB |

The metadata it writes must match [`../schemas/paper_meta.schema.json`](../schemas/paper_meta.schema.json), the contract shared with screening.

## Tests

```sh
cd agents/retrieval && python -m pytest -q
```

All tests run offline against fake sources (`tests/fake_sources.py`, `tests/data/`).

Screening uses this same inbox for acquisition, with per-paper download budgets
and hash-verified cache reuse. It saves the acquisition report at
`desk/runs/<run>/<paper_id>/acquisition.json` and selected evidence beside the
screening result. Direct `acquire` calls retain standalone inbox report output;
`--no-report-file` returns the report without saving that extra copy.
