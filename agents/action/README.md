# Action

Action turns a screened paper into proposed OPKC changes. A model interprets the
selected source, field bindings, units and time basis. Code materializes rows,
checks them and computes the exact before/after diff. A separate model call
reviews the proposal; a person approves every applied KB change.

## Agent workflow

[maintain_graph.py](maintain_graph.py) runs the graph with a SQLite checkpoint:

```text
Screened intake and verified evidence
    → optional paper/KB tool lookups
    → narrow source/measurement decision
    → deterministic extraction and validation
    → independent model review
    → human approval
    → journalled KB write and index refresh
```

[Intake](agent/intake.py) refuses pending screening review/recovery, unresolved
labels and evidence hash mismatches. Figure-only inputs or missing source bytes
become recovery work rather than fabricated rows.

[Extraction](agent/extraction.py) reads the selected CSV/TSV/XLSX table or R data frame (`.rds`) and
retains source-cell provenance. Deterministic checks cover mappings, identity,
units, specimen, species and time. Specific feedback can trigger a corrected
proposal; repeated plans and exhausted retry budgets stop the attempt.
[The verifier](agent/verifier.py) reviews bindings, sampled rows and warnings.

Source-backed `recruit` and `revise` plans can be applied after approval.
`retire` and `schema_gap` recommendations are saved for manual handling. A clean
`no_action` needs no additional human approval; warnings can still require review.
Ambiguous mappings, duplicate observations and publication-lineage issues become
explicit recovery tasks.

A paper already represented in the KB defaults to `no_action`: a `recruit` is
rejected when the KB already holds rows for the paper's DOI/StudyID, the screening
label is `DAI` (data already in KB), or the corpus marks it as already digested, so
the data is never duplicated. With the **auto-recruit** option on, a verified
`recruit` of a paper that is *not* already represented is applied without the human
approval pause (anything with warnings, or any `revise`/`retire`, still pauses). It
is off by default: set `action.auto_recruit` in configuration, `KB_AUTO_RECRUIT=1`,
or pass `--auto-recruit` to `run-screened`/`run` (and `--no-auto-recruit` to force it
off for one run).

## Execute

After [setup](../../README.md#setup) and a completed screening run, use
`agents/action/` as the working directory:

```sh
cd agents/action
python run_maintenance.py --screening-dir ../../desk/runs/my-study queue
python run_maintenance.py --screening-dir ../../desk/runs/my-study \
  run-screened REPLACE_WITH_DOI --interactive
```

`my-study` is a previously generated screening run, not an included folder.
Replace the DOI placeholder with a paper listed by `queue` as ready.
Without `--interactive`, review pauses and prints a thread ID. From the same
working directory, KB and checkpoint configuration:

```sh
python run_maintenance.py approve REPLACE_WITH_THREAD_ID
python run_maintenance.py reject REPLACE_WITH_THREAD_ID
```

Each run updates two reports in the screening run's `reports/` folder:

- `action_tasks.md`: one checklist of every paper that needs a person (approve or
  reject, fix and re-run, digitize figures), in the same layout as screening's
  `human_tasks.md`. Ticks are kept when it is regenerated; rebuild it any time with
  `python review_report.py ../../desk/runs/<run>`.
- `action_reviews/<paper>.md`: the detail for one paper (how each KB field is
  sourced, Mapper changes, problems and sample rows).

Choose approve or reject for that review. For a held measurement, pass
`--source-mapping-id ID` to `run-screened`, using the ID from the saved task.
To replay an interrupted KB application, use
`python run_maintenance.py recover-application REPLACE_WITH_APPLICATION_ID`.

## Models and storage

[The shared configuration](../../config.json) defines the planner/verifier models,
inference parameters, retry budget and tool limit. A null verifier selection
inherits the main model/provider. Pass `--config PATH` before the subcommand for
custom JSON overrides, or set `LIVINGKB_CONFIG` for scripts. Explicit model flags
and existing environment settings override configuration defaults.

`execution.interactive` supplies the default for action review. Use
`--interactive` or `--no-interactive` to select the behavior explicitly.


| Setting | Default or use |
| --- | --- |
| `KB_PROVIDER`, `KB_MODEL` | `ollama`, `qwen3:4b`; providers also include OpenAI and Anthropic |
| `KB_VERIFIER_PROVIDER`, `KB_VERIFIER_MODEL` | Same as the main model unless explicitly selected |
| `OPKC_KB_PATH`, `OPKC_SCHEMA_PATH` | Shared authoritative CSV and schema |
| `KB_PROPOSALS_DIR` | Generated proposals under `data/proposals`, relative to the working directory |
| `KB_CHECKPOINT_DB` | Generated SQLite checkpoint at `data/checkpoints.sqlite`, relative to the working directory |

Model flags go before the subcommand; for example:

```sh
python run_maintenance.py --provider ollama --model qwen3:8b \
  --screening-dir ../../desk/runs/my-study run-screened REPLACE_WITH_DOI --interactive
```

[settings.py](agent/settings.py) resolves model/environment settings and
[the shared KB](../../KB/opkc/README.md) defines the schema and authoritative target.

Effective configuration reports, proposal/checkpoint files, action status and KB application
journals are **generated during execution** and are absent initially. Successful
applications retain before/after snapshots, the approved plan and a receipt in
an application-specific journal beside the target CSV. Status and per-attempt configuration reports are written to the
screening run's reports folder. Older flat inputs retain their existing report
location. API-key values are excluded from saved configuration. [The writer](agent/database.py) locks the target
and checks the approved KB, schema and source hashes before replacing the CSV.

## Portable evidence

Screening stores selected hashed sources with its per-paper result. To rebuild a
portable handoff from an available ready record, use the `export-handoff`
subcommand with `--inbox PATH` and `--output PATH`; all supplied paths must refer
to the source workspace or the intended new destination. Missing original bytes
remain unresolved and cannot be reconstructed from previews.

The [screening contract](../schemas/screening_record.schema.json) defines accepted
record versions and readiness fields. Action accepts new shared-release `2.4.0`
records and supported historical formats without changing their original versions.
