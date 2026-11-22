# Agents

LivingKB maintains the OPKC knowledge base with three agents. Each paper moves from
the shared [`desk/`](../desk/README.md) through retrieval, screening and action. A
person approves every change before it reaches [`KB/opkc/`](../KB/opkc/README.md).

```text
desk/opkc_papers.json
        │
        ▼
 retrieval/   prepare the paper (full text, metadata, hashes) and download its public data
        │      → desk/inbox/<paper>/
        ▼
 screening/   decide eligibility and whether extraction is possible; map the OPKC fields
        │      → desk/runs/<run>/<paper_id>/screening.json  (record + portable, hashed evidence bundle)
        ▼
 action/      turn a screened source table into exact KB row changes, check them, ask a person
        │      → approved, journalled write to KB/opkc/opkc.csv
        ▼
 KB/opkc/     authoritative OPKC CSV, shared schema (41 columns), derived index
```

| Agent | What it does | Uses a model? | Entry point |
| --- | --- | --- | --- |
| [retrieval](retrieval/README.md) | Resolves the current version, fetches and converts the full text, downloads linked data, and requests a PDF from a curator when it cannot get one | No | `retrieval/tool.py` (called by screening) |
| [screening](screening/README.md) | Reader, Locator and Librarian gather evidence; deterministic rules derive the label (DE, DE-NEA, DME, NA, MO, DAI); a Critic challenges it; unclear cases wait for a curator | Yes (local Ollama) | `screening/run_desk.py` |
| [action](action/README.md) | Plans an extraction from verified screening evidence, materializes every row in code, validates the diff, has it independently reviewed, then waits for human approval | Yes (planning and verification) | `action/run_maintenance.py` |

## How the stages hand off

The messages between agents follow two shared contracts in [`schemas/`](schemas/):
`paper_meta.schema.json` (retrieval → screening) and `screening_record.schema.json`
(screening → action). Each exists once and is read by both sides. New screening
records and the KB schema share release **2.4.0**, sourced from
`KB/opkc/schema.json`; action also accepts historical screening formats `1.0`–`1.7`.

- **Retrieval → screening:** screening calls `retrieval/tool.py` as a command for
  `prepare` and `acquire`. The two stages never import each other's code. Prepared
  papers live in `desk/inbox/`.
- **Screening → action:** each desk entry `desk/runs/<run>/<paper_id>/screening.json` holds the
  screening record and a hashed evidence bundle (paper text and selected data files).
  Action starts manually and refuses records whose review or recovery is pending.
- **Shared contract:** all three read `KB/opkc/schema.json` (41 columns and the field
  vocabulary) and the shared helpers in `KB/opkc/` (`handoff.py`, `interpretation.py`,
  `store.py`).
- **People:** curators edit `desk/opkc_papers.json` or provide a custom JSON/CSV list, supply PDFs in `desk/uploads/`,
  answer screening questions, and approve or reject each KB change.

## Run one OPKC paper

From the repository root:

```sh
python -m pip install -r agents/retrieval/requirements.lock -r agents/screening/requirements.txt \
                      -r agents/action/requirements-dev.txt

# 1. Edit the papers array in desk/opkc_papers.json (134 OPKC papers included).
# 2. Prepare, acquire data and screen the list (local Ollama models):
python agents/screening/run_desk.py --output desk/runs/my-run

# 3. Recommend and apply KB changes for a screened paper:
cd agents/action
python run_maintenance.py --screening-dir ../../desk/runs/my-run queue
python run_maintenance.py --screening-dir ../../desk/runs/my-run run-screened <DOI> --interactive
```

Without `--interactive`, action pauses at human review and prints a thread ID; resume it
later with `python run_maintenance.py approve <THREAD_ID>` or `reject <THREAD_ID>`.

## Tests

Each agent has its own suite, run from that agent's folder:

```sh
(cd agents/retrieval && python -m pytest -q)
(cd agents/screening && python -m pytest -q)
(cd agents/action && python -m pytest -q)
python -m pytest -q KB/opkc
```

The screening and action suites include whole-workflow tests. They run the real
screening and action graphs with scripted model answers on five synthetic papers
(`screening/tests/fixtures/`), and action consumes the screening output exactly as it
would a real run. No live model or network is needed. Action tests that need a
populated KB are skipped while `KB/opkc/opkc.csv` is empty.

Cluster job scripts for running the full OPKC desk are in [`scripts/hpc/`](../scripts/hpc/).
