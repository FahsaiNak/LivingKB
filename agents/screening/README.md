# Screening

Decides, for each queued paper, whether it holds individual-level, longitudinal
pathogen kinetics that OPKC can use, whether the data are accessible, and how its
source tables map to the OPKC fields. Evidence comes from model agents; the label comes
from fixed rules; people decide the uncertain cases.

## Workflow

Two LangGraph graphs. The desk graph (`desk_graph.py`) runs once per queued paper:

```text
load queue ─► prepare_paper ─► screen_paper ─► acquire_data ─► persist_result ─► next paper
              (retrieval tool)  (graph below)   (record result)  (<paper_id>.json + evidence bundle)
```

The screening graph (`screener_graph.py`, steps in `core/steps.py`) runs inside
`screen_paper`:

```text
router ─► planner ─► reader ┐   evidence agents (ReAct loops with read-only tools)
                     locator ├─► inspect_data ─► resolve_provenance ─► reconcile_fields
                     librarian┘   ─► review_sources ─► refresh_provenance ─► verifier
verifier (no model: checks every quote, derives the label by rules)
  ├─ unsupported facts → planner (targeted recovery, at most 2 re-plans)
  ├─ label-deciding facts → critic ─► owners defend ─► verifier
  └─ gate ─► curator (interrupt, only with --interactive) ─► finalize
```

| Role | Model (small tier) | Job |
| --- | --- | --- |
| Router | qwen3:8b | Picks the small or large model tier; every paper takes the full path |
| Planner | qwen3:14b | Assigns work; on a re-plan, sends targeted recovery requests |
| Reader | qwen3:14b | Scope, study design, the 9 essential OPKC fields |
| Locator | qwen3:8b | Data links, table previews, access, source interpretation |
| Librarian | qwen3:8b | Coverage against the target-KB index (skipped with `--creation`) |
| Critic | gpt-oss:20b | Challenges the facts that decide the label |

Labels (`core/rules.py`): **DE** eligible, public data; **DE-NEA** data exist but need
contact; **DME** uncertain (curator decides); **NA** out of scope or no usable data;
**MO** modelling only; **DAI** already in the KB.

Screening checks that the evidence supports extraction; it does not extract rows.
Action does that.

## Run

From the repository root (Ollama must have the models in `config.py`):

```sh
python agents/screening/run_desk.py --output desk/runs/my-run           # whole desk/queue
python agents/screening/run_desk.py --output desk/runs/my-run --prepare-only
python agents/screening/run_desk.py --output desk/runs/my-run --interactive   # answer curator questions
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--desk` | `desk/queue` | Queue folder (one JSON per paper) or a desk JSON file |
| `--inbox` | `desk/inbox` | Prepared papers |
| `--output` | `desk/runs/<UTC timestamp>` | Run folder |
| `--kb-index` / `--creation` | `KB/opkc/kb_index.csv` | Target-KB index, or skip coverage checks (no DAI) |
| `--mode hybrid` | `ollama` | Send the Reader to NVIDIA (needs `NVIDIA_API_KEY` in `.env`) |
| `--resume`, `--reuse-preparation RUN` | | Continue a run; reuse an earlier run's preparation |
| `--offline` | | Retrieval uses cached HTTP only |

## Outputs

```text
desk/runs/<run>/
  <paper_id>.json          one per desk entry (requested DOI as an id, e.g. 10_1101_2020_03_09_20032896; queue
                           folder: the queue file name): preparation, screening record, data acquisition,
                           and a portable handoff (hashed paper text + selected data files in evidence/)
  reports/
    summary.json           all entries, in desk order
    run_configuration.json models and KB snapshot hash (resume refuses a different configuration)
    human_tasks.md         curator questions, as checklists
    recovery_tasks.md      technical gaps queued for recovery
```

Screening reads papers against [`../schemas/paper_meta.schema.json`](../schemas/paper_meta.schema.json), and its record follows
[`../schemas/screening_record.schema.json`](../schemas/screening_record.schema.json) (version 1.7), the contract action reads.
Action reads only entries whose status is `screened`; pending review or recovery blocks it.

## Code

| File | Role |
| --- | --- |
| `run_desk.py`, `desk.py`, `desk_graph.py` | Desk command, queue loading, per-paper preparation and persistence |
| `screener_graph.py`, `core/steps.py` | Screening graph and its steps and routing |
| `core/tools.py`, `core/retrieval_tools.py` | Read-only agent tools; the bridge to the retrieval command |
| `core/inspection.py`, `core/data_access.py`, `core/figures.py` | Table previews, access checks, figure inspection |
| `core/provenance.py`, `core/source_review.py`, `core/field_search.py` | Source origin and KB coverage, source interpretation, field evidence search |
| `core/rules.py`, `core/recovery.py` | Label rules; targeted recovery requests |
| `core/llm.py`, `core/prompts.py`, `core/schema.py`, `config.py` | Model backends, prompts, structured-output schemas, settings |
| `core/vocabulary.py`, `core/kb.py`, `core/paper.py` | Shared OPKC field contract, KB index lookup, paper loading |
| `core/task_report.py` | Curator and recovery task lists |

## Tests

```sh
cd agents/screening && python -m pytest -q
```

`tests/harness.py` runs the real screening graph with scripted model answers
(`tests/fixtures/mock_responses.json`) on five synthetic papers (`tests/fixtures/papers/`).
This covers each label, exclusion guards, recovery, critic debate and the record schema,
without Ollama or network access.
