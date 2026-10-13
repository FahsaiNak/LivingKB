# Retrieval agent

The Retrieval agent is the first stage of LivingKB. It finds papers worth screening, fetches their
full text, and hands the Screening agent the two files the
[screening interface contract](../screening/README.md) asks for: `paper.md` and `<paper_id>.meta.json`.

```mermaid
flowchart LR
    G([goal or trigger]) --> A{agent}
    A -- kb_overview --> KB
    A -- search_literature / read_abstracts --> EPMC[(Europe PMC)]
    A -- citation_neighbors --> OA[(OpenAlex)]
    A -- check_known --> KB[(KB index + screening index)]
    A -- find_other_versions --> V[(bioRxiv/medRxiv + Europe PMC)]
    A -- retrieve_paper --> R[fetch → convert → validate]
    R -- passes --> I[/inbox/paper_id/paper.md + meta.json/]
    R -- fails: issues --> A
    I --> S[Screening agent]
    A --> REP[/report: delivered, skipped, version links, curator questions/]
```

## What is agentic here, and what is not

The agent gets a goal ("find new papers in scope since 2024", "handle this DOI", "follow the
citations of this KB paper") and decides how to reach it:

| The model decides | Code does (deterministic, tested) |
| --- | --- |
| which searches to run, and how to refine them when results are off-topic or already known | calls Europe PMC, OpenAlex, bioRxiv/medRxiv; caches every response |
| which of the skimmed titles deserve a closer look (read_abstracts), and whether a candidate is in scope (leans toward recall) | lists search hits one line each and hides papers already in the KB, screening's index or the inbox |
| whether a preprint and a journal article are the same study | computes title similarity and shared authors as evidence |
| which version to fetch, and whether to retry another route after a failure | fetches JATS XML or PDF, converts, checks the five `paper.md` rules, validates `meta.json` |
| when to stop, and what to ask the curator | enforces the KB (never re-fetches known papers), a minimum survey before the first delivery, and the per-run budgets |

Code owns the hand-off: the model never writes files and cannot deliver a paper that fails
validation or is already in the KB. This follows the LivingKB design principles ("code owns the
workflow; models make narrow decisions").

## Quick start

```sh
cd retrieval
python3 -m venv .venv && source .venv/bin/activate     # Python 3.11+
pip install -r requirements.txt
python -m pytest -q                                    # offline: no network, no model

python scripts/import_opkc.py                          # OPKC list -> fixtures/opkc/ (already committed)
python run.py --doi 10.1101/2020.03.09.20032896        # one paper (a preprint with a journal version)
python run.py --goal "Find human challenge studies with daily viral load published since 2024"
python run.py --seed-doi 10.1038/s41467-023-41941-z    # follow the citations of a KB paper
```

Each run prints every tool call as it happens and writes `outputs/runs/<time>/`:
`report.json` (the agent's answer), `trace.json` (every tool call with arguments and timing) and
`usage.json` (model calls, tokens, cost, time).

### Models

| `--model` | Needs | Notes |
| --- | --- | --- |
| `claude-cli:sonnet` (default), `claude-cli:opus`, `claude-cli:haiku` | a Claude subscription and the `claude` CLI logged in | [claude_cli_model.py](claude_cli_model.py) runs each model step as one headless `claude -p` call with Claude Code's own tools, MCP servers, skills and settings switched off |
| `anthropic:claude-opus-5-5` | `ANTHROPIC_API_KEY`, `pip install "pydantic-ai-slim[anthropic]"` | standard Pydantic AI |
| `ollama:qwen3:8b` | an Ollama server, local or on the cluster (`OLLAMA_BASE_URL`, default `http://localhost:11434/v1`), and the model pulled | the team's local-model option. Start the server with `OLLAMA_CONTEXT_LENGTH=32768 ollama serve`: the agent's prompts reach tens of thousands of tokens, and Ollama silently truncates beyond its default window |

The tests use a scripted model, so they need none of these.

## Output: what the screener receives

```
outputs/inbox/
  papers.json                         # index, in the shape screening/core/paper.py reads
  10_1038_s41591_020_0877_5/
    paper.md                          # '# Title', '## Sections', availability section, captions, plain URLs, verbatim text
    10_1038_s41591_020_0877_5.meta.json
    source.pdf                        # only when the PDF route was used
```

`meta.json` has every field of `schemas/paper_meta.schema.json` (a copy of the screening schema at
commit `070c548`), plus a `retrieval` block the schema allows: the route used, the fidelity score,
validation warnings, related versions (e.g. the preprint of a journal paper) and the paper's
reference DOIs (leads for later searches).

**Plugging into the screener.** `load_paper()` in `screening/core/paper.py` already takes a
`fixtures` folder, so the screener reads the inbox unchanged:

```python
from core.paper import load_paper, list_paper_ids
inbox = Path("../retrieval/outputs/inbox")
for pid in list_paper_ids(inbox):
    paper = load_paper(pid, fixtures=inbox)
```

`papers.json` also carries `gold_label` when the paper is in the OPKC list, so the screening demo's
auto-curator works on real papers too.

### How a paper is converted

| Route (tried in this order) | Source | Quality |
| --- | --- | --- |
| `jats_pmc` | structured XML from Europe PMC, falling back to NCBI | exact text, real section structure, tables kept |
| `jats_preprint` | structured XML from bioRxiv/medRxiv (latest version) | same |
| `pdf` | open-access PDF via Europe PMC or OpenAlex, converted with pymupdf4llm and then cleaned up | headings guessed, line numbers and running headers stripped, hyphenation re-joined |

Every result is checked before delivery ([core/validate.py](core/validate.py)): the five `paper.md`
rules, the `meta.json` schema, and **fidelity**, the share of the paper's abstract sentences (from
Europe PMC metadata, independent of the file) found word for word in the markdown. Fidelity
predicts whether the screener's quote check will work on the text. A PDF that turns out to be a
different version of the paper (e.g. the preprint behind a journal DOI) is rejected with the
preprint's DOI, so the agent can decide what to do.

## Using it for another field

Everything domain-specific is in one file, [domains/opkc.toml](domains/opkc.toml): a description,
what is in and out of scope, starting queries, the KB index to check against, and the budgets.
Copy it, edit it, and pass `--domain domains/yours.toml`. The KB index is a CSV with the screening
contract's columns (`study_id, doi, title, cohort, status`); only `doi` is required.

## Evaluation against OPKC

OPKC curators found and labeled about 130 papers by hand. `scripts/import_opkc.py` turns their list
into `fixtures/opkc/opkc_papers.csv`, and [evaluate.py](evaluate.py) uses it as ground truth:

```sh
python evaluate.py conversion          # no model: fetch + convert + validate every OPKC paper; XML vs PDF
python evaluate.py versions            # preprints with known journal versions (and one false-link trap)
python evaluate.py rediscovery         # KB = OPKC before 2024; does the agent find OPKC's 2024+ papers?
```

Results land in `outputs/eval/<experiment>/summary.md`; `python evaluate.py report` combines
them into [RESULTS.md](RESULTS.md).

### Results at a glance (2026-10-11)

- **Conversion.** Of OPKC's 133 papers, 84 (63%) can be delivered automatically. 26 (20%) have
  no open full text anywhere, and 23 are blocked by publishers (HTTP 403) or exist only as
  scanned PMC copies. On the 67 papers available both ways, structured XML always passed
  validation, while the PDF route passed 51/67. PDF also lowered abstract fidelity
  (0.97 → 0.90), found fewer availability sections (31 → 21) and fewer section headings
  (11.4 → 5.1). That is why XML is tried first.
- **Version linking.** 4/4 correct with both Haiku and Sonnet. The cases are: a preprint whose
  journal version has a different title and no recorded link; a preprint with a recorded
  link; a preprint whose journal version is already in the KB, so it is skipped; and a
  look-alike that must not be linked. Haiku costs $0.014 for all four; Sonnet costs $0.18.
- **Rediscovery and efficiency.** The KB holds OPKC's 105 pre-2024 papers. Per run, every model
  surveys about 220 candidates and delivers 7–8 papers, never re-fetching a KB paper.
  - Cost per run: Haiku $0.03, Sonnet $0.44, Opus $3.95.
  - OPKC data-bearing 2024+ papers seen (of 19): Haiku 1, Sonnet 2.3, Opus 3. The fixed seed
    queries alone see 1.
  - Recall against OPKC's own list is low. 13 of the 19 missed targets were matched by the
    agent's queries but ranked below what it read (Europe PMC returns thousands of hits), 4
    used vocabulary no query covered, and 1 is not indexed.
  - Most delivered papers are new in-scope candidates OPKC has not listed, for example
    experimental H5N1 infection of dairy cows and household influenza shedding studies. Their
    precision still needs the screener or a curator.

Token use is recorded for every model call (`usage.json`, `per_call`), including retries.
The `claude -p` adapter keeps the fixed overhead per call at about 1k tokens by running bare
sessions. The first version, which loaded the user's MCP servers and skills, used 378k tokens
for a 2-call run; the same run now takes 17k.

## Files

| File | What it does |
| --- | --- |
| [agent.py](agent.py) | the agent: instructions, seven tools, the report it returns |
| [run.py](run.py) | command line entry point; writes report, trace and usage |
| [claude_cli_model.py](claude_cli_model.py) | Pydantic AI model backed by `claude -p` (subscription) |
| [core/sources.py](core/sources.py) | Europe PMC, OpenAlex, bioRxiv/medRxiv clients |
| [core/convert.py](core/convert.py) | JATS XML and PDF to contract markdown |
| [core/validate.py](core/validate.py) | contract checks and fidelity |
| [core/retrieve.py](core/retrieve.py) | fetch → convert → validate → write, one paper |
| [core/kb.py](core/kb.py) | what is already known (KB index, screening index, inbox) |
| [core/http.py](core/http.py) | cached HTTP, so runs can be replayed offline (`--offline`) |
| [evaluate.py](evaluate.py) | the three OPKC experiments |

## Open points for the team

- **Delivery.** The inbox folder implements the shared-folder option in the contract. If we pick a
  queue or table instead, only `core/retrieve.py::_write` changes.
- **paper_id.** Here it is the DOI with punctuation replaced (`10_1038_s41591_020_0877_5`): stable,
  readable, and unique across reruns. The screening fixtures use `p1`…`p5`.
- **meta.json loader.** `load_paper()` reads `papers.json`; reading each `<paper_id>.meta.json`
  directly would let the screener use the extra `retrieval` fields.
- **Supplements.** `supplement_urls` points to the PMC supplementary-file bundle or the preprint
  landing page; supplementary data files themselves are not converted.
