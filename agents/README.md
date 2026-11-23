# Agents

The workflow uses three agents and one shared OPKC knowledge base.

| Agent | Responsibility | Entry point |
| --- | --- | --- |
| [Retrieval](retrieval/README.md) | Resolve paper versions, validate full text, download linked public data and request missing PDFs; no chat model | [tool.py](retrieval/tool.py) |
| [Screening](screening/README.md) | Collect evidence with model agents, inspect sources and derive eligibility labels with deterministic rules | [run_desk.py](screening/run_desk.py) |
| [Action](action/README.md) | Plan a selected-table extraction, build and validate exact row changes, obtain independent review and human approval | [run_maintenance.py](action/run_maintenance.py) |

## Handoffs

Curators provide [the paper list](../desk/opkc_papers.json), or a custom JSON/CSV
list. Screening calls retrieval's command for preparation and acquisition. Papers
and downloaded data are reused from the shared inbox.

Screening writes a result and selected hashed evidence for each paper. Action
starts separately, validates the handoff, and refuses pending review/recovery,
unresolved labels and mismatched evidence. An eligible label alone does not
establish that a selected source is ready to extract.

The [paper metadata contract](schemas/paper_meta.schema.json) describes the
retrieval handoff. The [screening-record contract](schemas/screening_record.schema.json)
describes screening results. New screening records share release `2.4.0` with the
[KB field vocabulary](../KB/opkc/schema.json); action also reads supported historical
screening records.

Code the stages share, such as configuration loading, desk layout, the
screening→action handoff and source-interpretation checks, lives in
[common](common/README.md).

All stages refer to [the shared KB](../KB/opkc/README.md). Screening checks field
evidence and feasibility; action materializes measurement rows. A person approves
concrete changes before the authoritative CSV is updated.

## Execute

[config.json](../config.json) supplies the shared models, inference settings,
execution defaults and retrieval limits. All launchers use it. Agent commands
accept `--config PATH` for custom overrides; scripts accept `LIVINGKB_CONFIG`.


After [installing dependencies and configuring models](../README.md#setup), run
from the repository root:

```sh
python agents/screening/run_desk.py --run-name my-study --interactive
cd agents/action
python run_maintenance.py --screening-dir ../../desk/runs/my-study queue
python run_maintenance.py --screening-dir ../../desk/runs/my-study \
  run-screened REPLACE_WITH_DOI --interactive
```

The named run is created by screening; replace the DOI placeholder with a paper
from that run. Without `--run-name`, the Python command creates a UTC date-time
name. Use the same named run with `--resume` to continue it. Action can pause at
review and resume later using its printed thread ID.

See [the desk instructions](../desk/README.md) for paper lists, generated file
locations, PDF requests and curator tasks. [Cluster scripts](../scripts/hpc/)
provide Slurm execution with site-specific settings that must match the cluster.
