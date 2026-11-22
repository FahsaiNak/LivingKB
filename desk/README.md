# Desk

The shared work area for papers moving through LivingKB. Retrieval, screening,
action and curators all default to these folders. The knowledge base itself is
in [`../KB/opkc/`](../KB/opkc/).

| Folder | What goes here | Who writes it | In Git? |
| --- | --- | --- | --- |
| `queue/` | One `<paper_id>.json` per paper to screen: `{"doi": "...", "title": "..."}` (`title` and `url` optional) | Curators, or any agent proposing papers | Yes |
| `inbox/` | Prepared papers: `papers.json`, `<paper_id>/<paper_id>.meta.json`, plus `paper.md`, `source.*`, `data/` and accepted human PDFs in `human/<sha16>.pdf` | Retrieval | Metadata only |
| `uploads/` | PDFs curators drop in as `<paper_id>.pdf` (see its README) | Curators | No (PDFs) |
| `uploads/open/` | One request `<paper_id>.json` per paper still waiting for a PDF | Retrieval | Yes |
| `uploads/done/` | Resolved requests (and the original dropped PDF) | Retrieval `submit-dir` | Requests only |
| `uploads/rejected/` | Snapshots of submitted PDFs that failed validation | Retrieval `submit-dir` | No |
| `inbox/full_text_requests/` | Only two leftover PDFs (`008.pdf`, `091.pdf`, papers with no request) until the curator decides | Nobody | No |
| `status.csv`, `status.md` | Generated: one retrieval-status row per queued paper, and the list of PDFs still owed | `scripts/desk_status.py` | No |
| `runs/<run>/` | `<paper_id>.json` per paper, `data/`, `evidence/` and `reports/` (summary, index, task files) | Screening and action | No |

Paper PDFs, full text (`paper.md`, `source.*`), downloaded data and run results
stay on disk and are never committed.

## Add a paper

Create `queue/<paper_id>.json`, where `paper_id` is the lowercase DOI with each
run of other characters replaced by `_` (for example
`10_1038_s41564_022_01105_z.json`). Only the `doi` inside the file is used:

```json
{"doi": "10.1038/s41564-022-01105-z", "title": "Daily longitudinal sampling of SARS-CoV-2 infection"}
```

Then screen the whole queue from the repository root:

```sh
python agents/screening/run_desk.py
```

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
