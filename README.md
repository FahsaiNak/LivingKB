# LivingKB

LivingKB retrieves scientific papers, screens them for individual-level longitudinal
pathogen measurements, and recommends changes to the OPKC knowledge base. A person
approves each concrete KB change before it is applied.

## Workflow

```mermaid
flowchart TD
    Papers[Human provides paper list] --> Retrieve[Retrieve paper and linked data]
    Retrieve --> Screen[Screen eligibility and evidence]
    Screen --> Action[Extract rows and validate proposed changes]
    Action --> Review{Human approves the diff?}
    Review -->|Yes| KB[Update shared KB and refresh index]
    Review -->|No| Stop[Stop without changing the KB]
    Human[Human supplies missing PDFs or answers screening questions]
    Human -.-> Retrieve
    Human -.-> Screen
```

Retrieval and data acquisition run through screening. Action is a separate command
against a completed screening run. Pending screening review/recovery blocks action.
Figure digitization and missing source bytes become recovery tasks; they do not
produce validated rows automatically.

| Stage | Description | Instructions |
| --- | --- | --- |
| Retrieval | Resolve paper versions, retrieve and validate full text, download linked data, request missing PDFs | [Retrieval](agents/retrieval/README.md) |
| Screening | Gather evidence, inspect sources, map shared fields and derive eligibility labels | [Screening](agents/screening/README.md) |
| Action | Interpret a selected source, extract rows, validate and review the diff, request approval and apply supported changes | [Action](agents/action/README.md) |
| Curator workspace | Provide paper lists and PDFs, inspect screening results and tasks | [Desk](desk/README.md) |
| Shared KB | Authoritative measurements, canonical schema, derived index and inspection | [OPKC KB](KB/opkc/README.md) |
| Shared agent code | Configuration, desk layout, handoff, interpretation and table readers used by all stages | [Common](agents/common/README.md) |

## Setup

Run commands from the repository root unless a different working directory is shown.
Install all three agents' dependencies into the same Python environment:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r agents/retrieval/requirements.lock \
  -r agents/screening/requirements.txt -r agents/action/requirements-dev.txt
```

Start Ollama and make the models listed in [config.json](config.json) available.
The action model is `qwen3:14b` with `gpt-oss:20b` as the independent verifier; each can be selected independently.
Screening uses local Ollama models and requires no API key.

## Configure models and workflow parameters

Edit [config.json](config.json). All three agents and the launchers read this
file by default, regardless of the agent's working directory.

| Section | Settings |
| --- | --- |
| `ollama` | Shared inference host |
| `screening` | Models for each role/tier, context and output sizes, paper-text budget for source interpretation (`source_context_chars`), inspection and recovery budgets |
| `action` | Planner/provider, verifier model/provider, context/output sizes, retries and tool limits |
| `retrieval` | Download size, file-count and source-discovery limits |
| `memory` | Remember human feedback/choices and reuse them on future runs (`enabled`, store `path`) |
| `execution` | Paper list, optional run name, interactive mode, offline acquisition and creation mode |

For example, change `screening.models.small.reader` for the small-tier Reader,
or `action.model` for action planning. A null action verifier model/provider
inherits the main selection. Set `execution.interactive` to `true` to enable
terminal interaction by default. Explicit `--interactive` or `--no-interactive`
options override it; Slurm jobs always disable terminal questions.

To use a separate curator-created file, pass `--config PATH` to any agent command
(before the subcommand for action). It can contain just the settings to override;
remaining values come from the root configuration. Scripts also accept the
`LIVINGKB_CONFIG` environment variable pointing to an absolute configuration path.
Relative paper-list paths in the JSON are resolved from the repository root.

Precedence is explicit command-line options, then existing environment overrides
such as `OLLAMA_HOST` and `KB_MODEL`, then the JSON configuration. Unknown settings,
invalid limits and credential fields are rejected before execution. Keep any
provider credentials in environment variables.

Screening records its effective models, limits, host and execution options in the
run configuration report. Resume requires compatible model, retrieval and KB
settings; terminal interaction and offline acquisition may change. Each action
attempt saves a separate effective-configuration report and retains it in its
checkpoint/proposal, without API-key values.

## Run the workflow step by step

### 1. Provide the papers

Complete setup above, then edit the `papers` array in
[the paper list](desk/opkc_papers.json). It includes 134 papers; reduce the list
or use `--desk PATH` with your own JSON/CSV file to process a subset.

### 2. Retrieve and screen

From the repository root, choose one mode:

```sh
# Interactive: answer curator questions in the terminal when needed.
python agents/screening/run_desk.py --run-name my-study --interactive
```

Or run without terminal questions:

```sh
python agents/screening/run_desk.py --run-name my-study
```

Both commands retrieve papers and linked data as needed. Screening saves results,
evidence and curator/recovery tasks in the generated run folder. Choose one
command for the run, rather than running both against the same folder.

| Human interaction | With `--interactive` | Without `--interactive` |
| --- | --- | --- |
| Screening | Answer questions during execution when a decision needs a curator | Unresolved decisions remain pending and block action |
| Action | Review and approve/reject the proposed diff in the terminal | Pause at review and approve/reject later using the printed thread ID |

Omit `--run-name` for an automatic UTC name such as `2026-11-22_20-30-45_UTC`.
Use `--output PATH` instead for a custom location. `--prepare-only` retrieves full
text without running screening models. Default screening uses the shared KB index;
`--creation` disables coverage checks and the DAI label.

### 3. Handle missing full text and screening tasks

If a paper needs a PDF, list requests from the repository root:

```sh
python agents/retrieval/tool.py requests
```

Place the requested PDF in the desk upload folder, then submit it and continue
the same run:

```sh
python agents/retrieval/tool.py submit-dir --provided-by "Your Name" --version published
python agents/screening/run_desk.py --run-name my-study --resume --interactive
```

See [PDF submission](desk/uploads/README.md) for naming and validation. Resume
requires the same model configuration and KB snapshot. It retries missing/failed
preparation but preserves completed and pending screening results.

Read the generated run summary, human tasks and recovery tasks before action.
**Adding `--interactive` on resume does not reopen an already pending screening
review.** To revisit it interactively, start a new named run, optionally reusing
the earlier preparation with `--reuse-preparation RUN_DIR`. Use that new run's
name in the action commands below. Source recovery may still require manual work.

### 4. Check readiness and run action

Switch to the action directory and inspect the queue:

```sh
cd agents/action
python run_maintenance.py --screening-dir ../../desk/runs/my-study queue
```

Select a DOI listed as ready. Replace `REPLACE_WITH_DOI` below with that DOI.
Action interprets the selected source, extracts supported rows, validates the
exact diff and performs an independent model review.

For immediate human review:

```sh
python run_maintenance.py --screening-dir ../../desk/runs/my-study \
  run-screened REPLACE_WITH_DOI --interactive
```

To pause and review later, omit the flag:

```sh
python run_maintenance.py --screening-dir ../../desk/runs/my-study \
  run-screened REPLACE_WITH_DOI
```

These are alternatives; do not start the same paper again while its review is
pending. Inspect the displayed proposal and saved exact diff before deciding.

### 5. Approve or reject

With interactive action, enter `approve` or `reject` at the terminal prompt.
For a paused review, use its printed thread ID from the same action directory,
Python environment, KB and checkpoint configuration. Choose one command:

```sh
python run_maintenance.py approve REPLACE_WITH_THREAD_ID
# Or:
python run_maintenance.py reject REPLACE_WITH_THREAD_ID
```

Supported source-backed `recruit` and `revise` plans update the shared CSV after
approval, refresh the KB index and save an application receipt. Rejection leaves
the KB unchanged. Retirement and schema-gap proposals remain manual work even
when approved. A clean `no_action` result requires no additional human approval.

Re-run `queue` to inspect the recorded action outcome. The run's generated
reports contain status; proposals/checkpoints and application receipts use the
locations described in [action instructions](agents/action/README.md).

## Human-feedback memory

Both agents remember the choices a human makes and reuse them on later runs,
keyed by the paper's DOI. The store is a single JSON file (default
[desk/memory.json](desk/memory.json), set under `memory` in
[config.json](config.json); `enabled: false` turns it off).

- **Screening** records each curator label decision (accept/override and the
  chosen label with any note). On a later run of the same paper, that decision is
  shown in the curator prompt, and -- when the run is non-interactive -- it is
  reused instead of leaving the review pending, so you are not asked again.
- **Action** records each approve/reject decision per measurement stream, with
  the "decisions to confirm" warnings you saw. On a later run of the same paper,
  that decision is surfaced in the review prompt and added to the proposer's and
  verifier's context as human-provided background (never as source evidence); the
  new proposal is still reviewed and approved/rejected again.

The store is append-only per paper (newest decision last) and written
atomically. Because it is keyed by DOI, it is shared across runs and run folders:
a decision made in one run informs the next. Nothing records a decision the human
did not actually make (auto-accepted screening and clean `no_action` results are
not stored). Delete the file to forget all remembered decisions.

## Files and generated outputs

[The schema](KB/opkc/schema.json) defines the 41 canonical measurement columns
and shared vocabulary. New screening records use its shared release version,
currently `2.4.0`. Stage-specific message contracts live in [agent schemas](agents/schemas/).
[The living KB](KB/opkc/opkc-kb.csv) starts from the OPKC release in `KB/opkc-og/` (see [KB/opkc](KB/opkc/README.md#the-living-kb)) and grows as the action agent applies approved changes.

The inbox and runs start empty. The following paths are **generated during execution**:

```text
desk/inbox/<paper_id>/               reusable paper text, metadata and source files
  data/                              downloaded supplements, tables and archives
desk/runs/<run>/<paper_id>/
  screening.json                     screening result, provenance and handoff
  acquisition.json                   acquisition report, when acquisition ran
  evidence/                          hashed paper and selected source snapshots
desk/runs/<run>/reports/              summary, configuration, curator tasks and action status
desk/memory.json                      remembered human screening/action decisions, keyed by DOI
```

Action creates its proposal/checkpoint files and KB application journals when
needed. Their defaults are described in the action README. Raw paper files,
runs, caches and credentials stay outside Git.

## Local and cluster launchers

[The one-paper launcher](scripts/run_opkc_paper.sh) runs preparation, screening
and action locally. It defaults to one Ke et al. paper and uses the shared model
configuration. Set `RUN_NAME` for a custom run folder and `INTERACTIVE=1` for
terminal screening questions and action approval.

[Cluster launchers](scripts/hpc/) run preparation, screening and PDF submission
with Slurm. They contain site-specific repository paths, accounts, partitions and
Ollama locations; adapt those settings before submitting. Set the same `RUN_NAME`
and `MODE` for preparation and screening. Preparation can generate a date-time
name; screening and resume must be given that same name through `RUN_NAME` or
`execution.run_name`. Set `RUN_NAME` before chaining jobs so both use one run.

See [the agent overview](agents/README.md) for stage handoffs.

## License

[MIT](LICENSE).
