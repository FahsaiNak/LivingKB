# Retrieval

Retrieval prepares a known paper for screening and acquires the public data it
links to. It uses deterministic Python, not a chat model. Screening invokes
[tool.py](tool.py) as a command for preparation and acquisition.

## Agent workflow

1. Resolve supported preprint/publication relationships and the current version.
2. Reuse cached full text only when identity, metadata, paths and hashes match.
3. Otherwise retrieve supported full text, convert it to Markdown and validate it.
4. If full text is unavailable, create a curator PDF request.
5. Discover paper-linked data and DOI-linked deposits, inspect supported repositories,
   download bounded original files and unpack supported archives without executing code.

[preparation.py](core/preparation.py) handles preparation, while
[data_graph.py](data_graph.py) runs acquisition. [The OPKC domain settings](domains/opkc.toml)
configure scope and shared KB lookup. [config.json](../../config.json) supplies
shared download budgets. Screening decides data
relevance and extraction readiness; successful downloading alone does not establish either.

## Commands

After [setup](../../README.md#setup), run from the repository root:

```sh
python agents/retrieval/tool.py prepare --doi 10.1038/s41564-022-01105-z
python agents/retrieval/tool.py acquire --doi 10.1038/s41564-022-01105-z
python agents/retrieval/tool.py requests
python agents/retrieval/tool.py submit-dir --provided-by "Your Name" --version published
```

Each call prints one JSON result. Defaults use the shared desk inbox and upload
folders. Use `--inbox PATH` or `--cache-dir PATH` for custom locations.
`--config PATH` selects custom JSON settings. `--offline` uses cached HTTP
responses only; `--no-offline` overrides an offline default from configuration.
No uncached content is retrieved in offline mode.

For one PDF, use `submit-pdf` with `--doi`, `--pdf`, `--provided-by` and
`--version`. The PDF path must name a curator-supplied file. `submit-dir` matches
dropped PDFs to pending requests by document identity; filenames are hints.
`--version-override KEY=VERSION` and `--chapter-pages KEY=START-END` handle
per-paper exceptions and whole-book PDFs. Keys can be paper IDs or DOIs.

## Generated outputs

The following are created during execution and are absent in a fresh inbox:

```text
desk/inbox/
  papers.json
  <paper_id>/
    paper.md                         validated full text
    source.pdf                       downloaded PDF, when full text came from a PDF
    <paper_id>.meta.json              identity, provenance and content hash
    datasets.json                    acquired-file manifest
    data/<sha256>-<filename>          original downloaded bytes
    human/<sha16>.pdf                accepted curator PDF, when supplied
```

`source.pdf` exists only when the full text came from a downloaded PDF; papers
converted from JATS XML (PMC, Europe PMC, preprint servers) keep only `paper.md`.
A folder holding just `source.pdf` is a download that failed validation (for
example the wrong version); its paper stays on the missing-PDF list. Standalone
`acquire` on a paper that was never prepared writes `source-text.md` (plus
`source.xml` or `source.html`) instead of `paper.md`.
Accepted chapter excerpts include their page range in the retained filename.
PDF requests are generated under the desk upload area; see [uploads](../../desk/uploads/README.md).
Metadata follows [the shared paper contract](../schemas/paper_meta.schema.json).

The data cache is shared across runs, with hash-verified reuse and per-paper
budgets. The shipped configuration caps include 200 MB per file and 1 GB total per paper;
archive extraction has a separate expansion cap. Unsupported or inaccessible
sources and exhausted budgets remain explicit in the report.

Screening saves its acquisition report and selected evidence in the run's
paper folder, as described in [the desk layout](../../desk/README.md#generated-workspace).
Standalone `acquire` also saves an inbox acquisition report unless passed
`--no-report-file`; that option returns the JSON report for the caller to store.
