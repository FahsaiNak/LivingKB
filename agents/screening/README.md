# Screening

Screening determines whether a paper contains eligible individual-level,
longitudinal pathogen measurements, whether sources are accessible, and how
source fields map to the shared OPKC vocabulary. Model agents gather evidence;
deterministic rules derive labels. People decide unresolved cases.

## Agent workflow

[The desk graph](desk_graph.py) prepares each listed paper through retrieval,
invokes [the screening graph](screener_graph.py), and persists results.
Acquisition runs when data tools first need it; the per-paper result is cached
and recorded by the desk afterward.

```text
Router → Planner → Reader / Locator / Librarian
    → inspect sources → resolve provenance → reconcile fields → review sources
    → verify quotes and derive label → targeted recovery or Critic challenge
    → owner defenses → final checks → curator if needed → finalize
```

| Role | Responsibility |
| --- | --- |
| Router | Select the model tier; every paper still follows the full workflow |
| Planner | Assign evidence work and targeted recovery |
| Reader | Establish scope, study design and essential-field evidence |
| Locator | Find and inspect sources, access conditions and measurement mappings |
| Librarian | Check target-KB coverage; skipped in creation mode |
| Critic | Challenge the evidence that determines the label |
| Figure inspector | Inspect figures when visual tooling and a model are available |

[The shared configuration](../../config.json) defines models for both tiers and
workflow budgets; [config.py](config.py) loads them. Small-tier defaults include Qwen for routing/evidence work and
`gpt-oss:20b` for Critic review. All screening roles use local Ollama models;
no inference API key is required.

Labels in [rules.py](core/rules.py): **DE** eligible/public data; **DE-NEA** data
exist but require contact; **DME** uncertain; **NA** out of scope or no usable
data; **MO** modelling only; **DAI** already represented in the KB.
Screening establishes feasibility and evidence; action extracts measurement rows.

## Execute

After [setup](../../README.md#setup), run from the repository root:

```sh
# Automatic UTC run name.
python agents/screening/run_desk.py

# Named run with curator questions answered during execution.
python agents/screening/run_desk.py --run-name my-study --interactive

# Continue that run with the same model and KB configuration.
python agents/screening/run_desk.py --run-name my-study --resume
```

The shared `execution.interactive` setting supplies the default. Use
`--no-interactive` to override it for an unattended run.

These are alternative invocations. A run directory is generated when started;
`my-study` is an example, not an included run.

| Option | Behavior |
| --- | --- |
| `--config PATH` | Custom JSON overrides; defaults to the root configuration |
| `--desk PATH` | Custom JSON/CSV list; default is [opkc_papers.json](../../desk/opkc_papers.json) |
| `--inbox PATH` | Custom prepared-paper inbox; default is the shared desk inbox |
| `--run-name NAME` | Name under the desk runs folder; default resembles `2026-11-22_20-30-45_UTC` |
| `--output PATH` | Full output path instead of a run name |
| `--prepare-only` | Prepare papers without screening models |
| `--kb-index PATH` | Custom target-KB index; default is the shared derived index |
| `--creation` | Disable KB coverage checks and DAI; cannot combine with `--kb-index` |
| `--reuse-preparation RUN_DIR` | Reuse a previously generated run's preparation |
| `--offline` | Retrieval uses cached HTTP only; inference uses local Ollama |

Resume checks the saved model/retrieval configuration and KB snapshot. Terminal
interaction and offline acquisition can be changed on resume. It preserves completed
and pending review/recovery results; it does not resolve their tasks. Inspect
the generated curator/recovery task lists before sending a paper to action.

## Generated results and handoff

The following files are generated during execution and are not supplied by this branch:

```text
desk/runs/<run>/
  <paper_id>/
    screening.json                  preparation, screening record and handoff
    acquisition.json                acquisition snapshot, when acquisition ran
    evidence/                       hashed paper and selected source snapshots
  reports/
    summary.json                    all entries in list order
    run_configuration.json          models, mode and KB snapshot
    human_tasks.md                  decisions only a curator can make (label review, contacting authors)
    recovery_tasks.md               label evidence the agent could not confirm
    source_mapping_tasks.md         written by action: verified sources it could not map
```

Verified data sources that still need their mapping (assay, units, specimen, time basis
quoted from the paper) are repaired by action's Mapper from the screening record; action
lists in `source_mapping_tasks.md` only those it could not fix. Mapping does not change a
paper's label. To rebuild the screening task files for an existing run without screening
again, run `python agents/screening/core/task_report.py desk/runs/<run>`.

Reusable paper text and raw downloads live in the shared inbox, with supplements
under each paper's data folder. See [the desk layout](../../desk/README.md#generated-workspace).

[steps.py](core/steps.py) assembles the report from workflow state.
[The screening-record schema](../schemas/screening_record.schema.json) defines
its structure. New records take shared release `2.4.0` from
[the KB vocabulary](../../KB/opkc/schema.json), including matching mapping versions.
Action validates the result and selected evidence before extraction; a pending
screening review or recovery blocks intake.
