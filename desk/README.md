# Desk

The shared work area for papers moving through LivingKB. Retrieval, screening,
action and curators all default to these folders. The knowledge base itself is
in [`../KB/opkc/`](../KB/opkc/).

| Folder or file | What goes here | Who writes it | In Git? |
| --- | --- | --- | --- |
| `opkc_papers.json` | Default curator-managed list of papers to process; one entry per DOI | Curators | Yes |
| `inbox/` | Prepared papers: `papers.json`, `<paper_id>/<paper_id>.meta.json`, plus `paper.md`, `source.*`, `data/` and accepted human PDFs in `human/<sha16>.pdf` | Retrieval | Metadata only |
| `uploads/` | PDFs curators drop in as `<paper_id>.pdf` (see its README) | Curators | No (PDFs) |
| `uploads/open/` | One request `<paper_id>.json` per paper still waiting for a PDF | Retrieval | Yes |
| `uploads/done/` | Resolved requests (and the original dropped PDF) | Retrieval `submit-dir` | Requests only |
| `uploads/rejected/` | Snapshots of submitted PDFs that failed validation | Retrieval `submit-dir` | No |
| `inbox/full_text_requests/` | Only two leftover PDFs (`008.pdf`, `091.pdf`, papers with no request) until the curator decides | Nobody | No |
| `status.csv`, `status.md` | Generated: one retrieval-status row per queued paper, and the list of PDFs still owed | `scripts/desk_status.py` | No |
| `runs/<run>/` | `<paper_id>/` assessments and evidence; `reports/` summaries, index and task files | Screening and action | No |

Paper PDFs, full text (`paper.md`, `source.*`), downloaded data and run results
stay on disk and are never committed.

## Paper files and run assessments

```text
desk/
  inbox/
    papers.json
    <paper_id>/
      paper.md
      source.*
      <paper_id>.meta.json
      datasets.json
      data/                     downloaded supplements, tables and archives
      versions/<sha256>/        preserved differing paper/metadata snapshots
  runs/<run>/
    <paper_id>/
      screening.json            screening envelope and provenance
      acquisition.json          acquisition report for this run
      evidence/                 hashed paper and selected data snapshots
    reports/                    summaries, status index and curator tasks
```

Retrieval and screening reuse the same inbox data. Each run retains its own
assessment and selected evidence, so action can verify the exact bytes used by
screening even if a later retrieval changes the inbox. Run folders use the
requested paper ID; a resolved published version can have a different inbox ID.
Differing data snapshots have hash-prefixed filenames rather than overwriting
older bytes. Action accepts both this layout and historical flat records.

To migrate existing run files, stop retrieval, screening and action writers,
then inspect and apply the migration:

```sh
python scripts/migrate_paper_workspaces.py
python scripts/migrate_paper_workspaces.py --apply
```

The migration preserves screening JSON bytes, checks hashes before deleting
sources, archives conflicting snapshots, and records transfers in each run's
`reports/workspace_migration.json`. It refuses pending action approvals; finish
or reject those first. The frozen synthetic `legacy` demo is left unchanged.
Existing Git LFS placeholders are preserved; moving them does not fetch their
contents. Standalone retrieval can still write an inbox acquisition report;
screening disables that output and saves the report in the run's paper folder.

## Edit the default paper list

[`opkc_papers.json`](opkc_papers.json) contains all 134 papers from the original
`screening/fixtures/opkc/desk.json`, in the same order and with the same titles.
It replaces the per-paper `queue/` directory and the duplicate HPC batch list.
Add or remove entries in its `papers` array:

```json
{
  "papers": [
    {"doi": "10.1038/s41564-022-01105-z", "title": "Optional paper title"},
    {"doi": "10.1038/s41467-023-41941-z"}
  ]
}
```

From the repository root, process the list with:

```sh
python agents/screening/run_desk.py --run-name my-run
```

Omit `--run-name` to create a UTC date-time folder automatically, for example
`desk/runs/2026-11-22_20-30-45_UTC/`. Use `--run-name my-run --resume` to resume
that named run, or `--output /path/to/run` to choose a full output path.
`--run-name` and `--output` cannot be combined.

The default paper list is `desk/opkc_papers.json`. Local runs, cluster jobs, the retrieval
status report and the run index all use this list. Retrieval does not remove
papers from it; progress stays in the inbox and run records. Add `--prepare-only`
to retrieve papers without running screening models.

## Optional custom JSON or CSV list

Use `--desk /path/to/my_papers.json` to process a different JSON batch. CSV input
also remains supported, with a required `doi` header and optional `title` and
`url` columns:

```csv
doi,title
10.1038/s41564-022-01105-z,Daily longitudinal sampling of SARS-CoV-2 infection
10.1038/s41467-023-41941-z,Viral kinetics of sequential SARS-CoV-2 infections
```

```sh
python agents/screening/run_desk.py --desk /path/to/my_papers.csv --output desk/runs/my-run
```

Save CSV as comma-separated UTF-8 (Excel UTF-8 exports are supported). Headers are
case-insensitive, spaces around cells are trimmed, and blank rows are ignored.
DOI links such as `https://doi.org/...` are accepted. Duplicate or invalid DOIs
are rejected. Only `doi`, `title` and `url` are passed into the workflow; other
columns do not supply expected screening labels. No JSON conversion is required.
The desk-wide `status.csv`/`status.md` describe the default list; a custom run's
results and index describe its own input list.

## Supply a PDF for a request

`status.md` lists the PDFs still owed, and `uploads/open/` holds the requests. Drop
each PDF into `uploads/` as `<paper_id>.pdf`, then run:

```sh
python agents/retrieval/tool.py submit-dir --provided-by "Your Name" --version published
```

## Migrating an existing checkout (cluster)

The layout above replaced numbered run entries, `upload/`, `inbox/human_submissions/`
and the mixed `inbox/full_text_requests/`. `scripts/migrate_desk_layout.py` converts a
checkout in place and is safe to run twice. Do it in this order:

1. Commit and push the migrated tracked files from the checkout where it was applied.
2. On the cluster: `git pull`.
3. Immediately run `.venv/bin/python scripts/migrate_desk_layout.py --apply`.
4. No cluster job may run between the pull and the migration. Check `squeue` first,
   because the script cannot see SLURM jobs.

## Moving an existing checkout to `desk/`

This layout replaced `screening/outputs/`. That folder's PDFs, paper text and run
data used to be tracked, and they are now untracked. **In any other checkout
(for example the cluster copy), move them before pulling**, or Git will delete
them when it applies the change:

```sh
mkdir -p desk/runs
mv screening/outputs/inbox desk/inbox
mv screening/outputs/desk/* desk/runs/
```

After moving, run `scripts/migrate_desk_layout.py` (dry run first, then `--apply`) to convert numbered runs and old upload folders.

If they were stored with Git LFS and appear as small text placeholders, run
`git lfs pull` on the old commit first, so the moved files are the real ones.

Tracked metadata (`papers.json`, `*.meta.json`) can show as changed after a run
on a fresh clone. That happens because the ignored `paper.md`/PDF files it points
to are not present, so retrieval prepares those papers again.
