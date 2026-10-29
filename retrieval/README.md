# LangGraph retrieval agent

This branch implements LivingKB's retrieval stage with an explicit LangGraph `StateGraph`.
LangChain supplies model and typed-tool interfaces; Pydantic validates reports. The original
Pydantic AI implementation remains on `retrieval_agent` for comparison.

```mermaid
flowchart LR
    START --> model
    model -->|tool calls| tools[Serial tools]
    tools --> model
    model -->|final report| validate_report
    validate_report -->|invalid: up to 3 recoveries| model
    validate_report -->|valid| END
```

The model plans searches, reads selected abstracts, investigates versions and chooses papers
or data files. Python owns fetching, conversion, validation, budgets and file writes. The agent
never modifies the KB or executes downloaded repository code.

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

Start Ollama and install a tool-calling model, for example `ollama pull qwen3:8b`.
From `retrieval/`:

```sh
python run.py --goal 'Find recent within-host pathogen kinetics studies since 2024'
python run.py --doi 10.1101/2020.03.09.20032896
python run.py --seed-doi 10.1038/s41467-023-41941-z
python run.py --doi 10.1126/science.abi5273 --with-data
```

The default model is `ollama:qwen3:8b`. `--model ollama:granite4.1:3b` uses another installed
local model. `OLLAMA_BASE_URL` can point to a remote Ollama server; the client requests a 32768-token
context. Other LangChain provider strings need their integration package and credentials,
for example `--model openai:<model>` with `langchain-openai`. No paid API is required by tests.

`domains/opkc.toml` configures scope, seed queries, read-only KB/status indexes and budgets.
The default index contains the full OPKC literature list, so its known DOIs are refused. To test
retrieval of an already listed paper, supply a separate evaluation index:

```sh
printf 'study_id,doi,title,cohort,status\n' > /tmp/empty-kb.csv
python run.py --doi 10.1126/science.abi5273 --kb-index /tmp/empty-kb.csv --with-data
```

`--max-papers` and `--request-limit` bound successful paper deliveries and model calls. Direct DOI
requests bypass the survey minimum; monitoring/citation exploration does not. `--offline`
requires cached network responses; it does not replace the chat model with a mock.

Each run saves `outputs/runs/<UTC-time>/report.json`, `trace.json` and `usage.json`.
Failures save `error.json`, trace and usage; unknown token costs remain null. The final report
cannot claim undelivered papers, and successful deliveries omitted by the model are reconciled
from deterministic tool results.

## Screening handoff

```text
outputs/inbox/
  papers.json
  <paper_id>/
    paper.md
    <paper_id>.meta.json
    datasets.json           # optional, only after a successful dataset download
    data/<original-file>    # optional, original bytes; name includes a URL-derived prefix
```

- `paper.md`: title first, section headings, original availability statements, captions and plain
  URLs. JATS is preferred; PDF is a fallback. No LLM rewrites the paper.
- Metadata: `paper_id`, DOI, title, preprint flag, version, relative `paper_md`, source URL,
  UTC retrieval time, UTF-8 SHA-256, supplement URLs, authors/date and retrieval provenance.
- `papers.json`: all metadata plus `file` relative to the inbox and the metadata file path.
  This matters because screening's loader reads the index, not the separate metadata file.

Structural errors, detected caption loss, hidden Markdown URLs, wrong-version PDFs and abstract
fidelity below 0.9 block delivery. Missing independent abstracts or unavailable source statements
are explicit warnings; retrieval does not invent a data-availability statement. Abstract matching
cannot prove fidelity of the entire paper, and PDF caption completeness remains uncertain.

On the screening branch, its existing loader can consume the inbox:

```python
from pathlib import Path
from core.paper import list_paper_ids, load_paper
inbox = Path('/absolute/path/to/retrieval/outputs/inbox')
for paper_id in list_paper_ids(inbox):
    paper = load_paper(paper_id, fixtures=inbox)
```

The screening demo CLI and mock curator still assume synthetic fixtures. This branch guarantees
loader/contract compatibility, not a production screening CLI integration. It produces no
screening labels, admission decisions or harmonized OPKC records.

## Optional linked datasets

`--with-data` adds two tools to the seven paper tools:

1. `discover_data_sources(paper_id)` finds links in the delivered paper and supplements.
2. `discover_data_sources(paper_id, url)` lists linked GitHub or Zenodo files. Zenodo DOIs resolve
   to record URLs; Zenodo metadata exposes related repositories and latest versions. GitHub files use immutable commit URLs.
3. `retrieve_dataset(paper_id, url)` downloads a discovered candidate, rejecting HTML landing
   pages and obvious file-format mismatches. It preserves the bytes and writes `datasets.json`
   with source URL, discovery source, revision, timestamp, media type, size and SHA-256.
   ZIPs without recognizable data-file members are flagged. The final report includes a code-owned
   acquisition summary; downloaded source artifacts do not imply verified empirical data.

Default caps: 10 dataset files, 25 MB per file and 100 MB total per inbox. Existing downloads
count toward caps and are reused. The manifests are separate from screening's metadata schema.
Downloads are limited to supported public scholarly hosts, with HTTPS, DNS and redirect checks,
streaming size limits, and no credentials or repository execution. Other hosts and authenticated
repositories require an explicit future integration. GitHub listings stop at 60 candidate files;
truncation is surfaced. GitHub branch names containing slashes and arbitrary DOI redirects are
not currently resolved. A valid downloaded table may still be aggregate, simulated or irrelevant;
scientific suitability belongs to screening.

## OPKC validation

The frozen literature fixture contains 133 unique DOIs. Run from `retrieval/`:

```sh
python evaluate.py conversion                    # all papers, no LLM; paired JATS/PDF checks
python evaluate.py conversion --limit 3          # quick live smoke test
python evaluate.py rediscovery --cutoff 2024-01-01
python evaluate.py versions                     # four curated linking/false-link cases
python evaluate.py datasets --manifest fixtures/opkc/data_manifest.json
python evaluate.py report
```

Every evaluation uses an isolated inbox and KB, never the default full KB. Rediscovery exposes
only pre-cutoff titles/DOIs, hides held-out targets and curator labels, and reports seen/read/
attempted/delivered recall separately. DME is uncertain and reported separately. Papers absent
from the curated list are unjudged; precision requires curator review of new candidates.

`fixtures/opkc/data_manifest.json` is evaluator-only. It freezes OPKC commit/file hashes and
expected provenance. Confirm paper-to-repository links before marking a case `verified`;
provisional cases are shown but excluded from validated aggregate rates. File acquisition and
content matching are separate measurements. Immutable source files use hashes; explicitly
configured `table_rows` cases compare CSV/TSV rows independent of serialization/order and need
`--opkc-root /path/to/OPKC`. A downloaded ZIP can be checked for a reference member without
extracting or running its contents. Curated/figure-derived OPKC tables are not raw-download
oracles; reproducing their transformations is a downstream extraction benchmark.

Runs save per-item results, provenance and summaries under `outputs/eval/`. Model experiments
also save prompts, trace and usage, including failed attempts. Repeat runs with the same model,
budgets, cache and frozen corpus when comparing against the original Pydantic AI branch.
Historical `RESULTS.md` describes that original agent and must not be presented as LangGraph
results. A full new 133-paper/model benchmark is distinct from offline regression tests.
