# Desk

This is the shared curator workspace for retrieval, screening and action. The
[authoritative KB](../KB/opkc/README.md) lives outside the agent and desk folders.

## Paper list

[config.json](../config.json) selects the default paper list and optional run
name, terminal interaction, offline acquisition and creation mode. Command-line
options override those execution defaults. Use `--no-interactive` to disable
terminal prompts when the configuration enables them.


[opkc_papers.json](opkc_papers.json) is the default input, with 134 paper entries.
Edit its `papers` array to select what to process:

```json
{
  "papers": [
    {"doi": "10.1038/s41564-022-01105-z", "title": "Optional title"},
    {"doi": "10.1038/s41467-023-41941-z"}
  ]
}
```

From the repository root:

```sh
python agents/screening/run_desk.py --run-name my-study
```

Omit `--run-name` for a UTC date-time name such as `2026-11-22_20-30-45_UTC`.
Use `--run-name my-study --resume` to continue that run with the same model/KB
configuration, or `--output PATH` instead to choose a full output location.
`--run-name` and `--output` cannot be combined.

Retrieval never removes entries from the input list. Progress is recorded in
inbox metadata and run results. Add `--prepare-only` to prepare papers without
screening models, or `--interactive` to answer screening questions during a run.
Pending screening results stay pending on ordinary resume.

## Custom JSON or CSV input

Use `--desk PATH` with a curator-created JSON or CSV file. These custom files
are not included in this branch. JSON uses the `papers` array shown above.
CSV requires `doi`; `title` and `url` are optional:

```csv
doi,title
10.1038/s41564-022-01105-z,Daily longitudinal sampling
10.1038/s41467-023-41941-z,Viral kinetics
```

Save CSV as comma-separated UTF-8. DOI links are accepted; duplicate or invalid
DOIs are rejected. Other columns do not provide expected screening labels.

## Generated workspace

The inbox and run folders start empty. Files below are created during execution;
they are output locations, not files included in this branch:

```text
desk/
  inbox/
    papers.json                     prepared-paper index
    <paper_id>/
      paper.md                      validated full text
      source.pdf                    downloaded PDF, when full text came from a PDF
      <paper_id>.meta.json           metadata and provenance
      datasets.json                 acquisition cache manifest
      data/                         downloaded supplements and datasets
      human/                        accepted curator PDFs, when supplied
  uploads/
    <paper_id>.pdf                  curator-provided drop
    open/                           pending PDF request JSON
    done/                           resolved requests and accepted drops
    rejected/                       rejected PDF snapshots
  runs/<run>/
    <paper_id>/
      screening.json                result, preparation, acquisition and handoff
      acquisition.json              report, when acquisition ran
      evidence/                     hashed selected paper/data snapshots
    reports/                        summary, configuration, tasks and action status
  status.csv                        generated retrieval status for the default list
  status.md                         generated missing-PDF summary
```

`source.pdf` exists only when the full text came from a downloaded PDF; papers
converted from JATS XML (PMC, Europe PMC, preprint servers) keep only `paper.md`.
A folder holding just `source.pdf` is a download that failed validation (for
example the wrong version); its paper stays on the missing-PDF list.

Run folders use the requested paper ID. Retrieval may resolve a published version
with a different inbox ID. Agents reuse the inbox, while each run retains its own
assessment and selected evidence. Acquisition caches verify hashes before reuse.
Standalone retrieval can write an inbox acquisition report; screening saves the
report in the run's paper folder.

## Curator actions

Use [the PDF submission instructions](uploads/README.md) when retrieval requests
full text. Inspect the run's generated human/recovery task lists before invoking
[action](../agents/action/README.md). Action's readiness command explains which
papers are ready or blocked; its review displays the proposed KB changes.

[desk_status.py](../scripts/desk_status.py) generates the desk-wide retrieval
status. [index_run.py](../scripts/index_run.py) generates a run's readable index.
The run index is an operational report; do not pass it as a target-KB index.
