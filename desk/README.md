# Desk

The shared work area for papers moving through LivingKB. Retrieval, screening,
action and curators all default to these folders. The knowledge base itself is
in [`../KB/opkc/`](../KB/opkc/).

| Folder | What goes here | Who writes it | In Git? |
| --- | --- | --- | --- |
| `queue/` | One `<paper_id>.json` per paper to screen: `{"doi": "...", "title": "..."}` (`title` and `url` optional) | Curators, or any agent proposing papers | Yes |
| `inbox/` | Prepared papers: `papers.json`, `<paper_id>/<paper_id>.meta.json`, plus `paper.md`, `source.*` and `data/` | Retrieval | Metadata only |
| `inbox/full_text_requests/` | Open requests for a PDF that could not be retrieved automatically | Retrieval | Yes |
| `inbox/human_submissions/` | Curator PDFs after they are matched and checked | Retrieval `submit-dir` | No |
| `upload/` | PDFs curators drop in to answer a request | Curators | No |
| `runs/<run>/` | Screening results (`NNN.json`, `summary.json`), task reports and action status | Screening and action | No |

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

List open requests with `python agents/retrieval/tool.py requests`. Put the PDFs in
`upload/`, then run:

```sh
python agents/retrieval/tool.py submit-dir --provided-by "Your Name" --version published
```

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

If they were stored with Git LFS and appear as small text placeholders, run
`git lfs pull` on the old commit first, so the moved files are the real ones.

Tracked metadata (`papers.json`, `*.meta.json`) can show as changed after a run
on a fresh clone. That happens because the ignored `paper.md`/PDF files it points
to are not present, so retrieval prepares those papers again.
