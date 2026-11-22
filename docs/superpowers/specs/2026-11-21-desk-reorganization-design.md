# Desk reorganization (option B)

Date: 2026-11-21 · Status: draft for approval · Branch: `opkc_rec`

## Why

The curator finds `desk/` hard to work with, for three reasons:

1. **Paper status is spread out.** There is no single place that says which queued
   papers have full text, which still need retrieval, and which are waiting for a
   human PDF. Finding out means cross-checking `queue/`, `inbox/`, `inbox/papers.json`
   and `inbox/full_text_requests/`.
2. **The human-upload loop has four homes.** These are `inbox/full_text_requests/*.json`
   (requests, 21 open and 38 resolved, mixed together), `upload/` (the default drop
   folder), `inbox/full_text_requests/pdfs/` (the HPC drop folder, with PDFs named by
   entry number) and `inbox/human_submissions/<sha256>/source.pdf` (accepted PDFs,
   named by hash).
3. **Runs are messy.** Per-paper results are `000.json`…`133.json`, numbered by list
   position, so finding a paper means going through `index.csv`. Run-level reports sit
   in the same folder as the 134 entries.

"Already in", for the status view, means **full text retrieved** into the inbox. The
status view does not cover screening or KB state. That stays in the runs.

## Goals

- `desk/status.csv` gives one regenerated row per queued paper with its retrieval
  stage, plus a short summary for people.
- One `desk/uploads/` folder for everything waiting on the curator. Open and resolved
  requests are separated, and PDFs are dropped as `<paper_id>.pdf`.
- Accepted human PDFs are stored with their paper, not under a hash.
- In each run, per-paper entries are named `<paper_id>.json`, and run-level reports
  live in `reports/`.
- A one-time migration script converts the existing desk here and on the cluster.

## Non-goals

- Changing screening or action logic, the record schema or the KB.
- Status for screening or KB stages.
- Changing `queue/` or the inbox paper folders (`inbox/<paper_id>/`), apart from
  where accepted human PDFs live.
- Rewriting historical evaluation scripts or docs under `docs/evaluations/` and old
  `docs/superpowers/` specs.

## Anti-goals (a failure even if it "works")

- Any of the 35 human-PDF papers silently re-prepares or falls back to
  `awaiting_full_text` after migration. Hash verification must still pass.
- Folders that encode state by moving papers between them (such as
  `needs_retrieval/` → `retrieved/`). State stays in the files the agents already
  write. `status.csv` is derived and never edited.
- Losing curator ticks in `human_tasks.md` / `recovery_tasks.md`.
- A cluster pull deleting untracked files (see `desk/README.md`'s existing warning).

## Approaches considered

- **A. Status report only.** A script writes `status.csv` and nothing moves. This is
  the cheapest option, but it leaves the four upload folders and the numbered runs.
  Rejected because it fixes only problem 1.
- **B. Status report, merged uploads and tidy runs. Chosen.** It fixes all three
  problems and keeps each run self-contained, which resume, `--reuse-preparation` and
  run comparison depend on.
- **C. Per-paper folders holding everything.** This scatters a run across 134
  folders and changes every agent's paths. Rejected.

## Design

### Target layout

```text
desk/
├── README.md
├── status.csv                     # generated: one row per queued paper (retrieval stage)
├── status.md                      # generated: counts + list of PDFs the curator owes
├── queue/<paper_id>.json          # unchanged
├── inbox/                         # unchanged, except accepted human PDFs
│   ├── papers.json
│   └── <paper_id>/
│       ├── <paper_id>.meta.json, paper.md, source.*, data/   # unchanged
│       └── human/<sha256-16>.pdf  # accepted human PDF (was inbox/human_submissions/<sha>/source.pdf)
├── uploads/
│   ├── README.md                  # "drop <paper_id>.pdf here; see open/ for what's needed"
│   ├── <paper_id>.pdf             # curator drop location (was upload/ and full_text_requests/pdfs/)
│   ├── open/<paper_id>.json       # requests with status awaiting_full_text
│   ├── done/<paper_id>.json       # resolved requests
│   ├── done/<paper_id>.pdf        # the original dropped file once accepted (e.g. a whole book for a chapter)
│   └── rejected/<paper_id>-<sha16>.pdf   # snapshots of submissions that failed validation
└── runs/<run>/
    ├── <paper_id>.json            # per-paper entry (was NNN.json)
    ├── data/<paper_id>/...        # unchanged
    ├── evidence/...               # unchanged (handoff bundle)
    └── reports/
        ├── summary.json, run_configuration.json, index.csv
        ├── human_tasks.md, recovery_tasks.md
        ├── paper_status_index.json    # action's status overlay
        └── (historical: index_with_human.csv, label_disagreements.md, evaluation.json, action_queue.txt)
```

### Identifiers

- **Paper ID = the ID of the requested DOI**, as used by the queue file name and the
  request file name (`paper_id_for(requested_doi)`). It is **not** the resolved
  `preparation.paper_id`. This avoids collisions when a preprint and its published
  version are both queued, which already happens in `opkc_v3` entries 014 and 022.
  For URL-only desk entries with no DOI, use a stable slug of the URL. When the input
  is a queue folder, use the queue file stem.
- `status.csv` and run entries both carry `paper_id` (requested) and `resolved_paper_id`.

### 1. `status.csv` / `status.md`

- New script `scripts/desk_status.py`. It only reads `queue/`, `inbox/papers.json`,
  `inbox/<id>/` and `uploads/{open,done}/`, and writes `desk/status.csv` and
  `desk/status.md`.
- Columns: `paper_id, doi, title, stage, full_text_route, resolved_paper_id,
  request_file, reason, updated_at`.
- `stage` takes one of these values:
  - `retrieved`: the inbox has validated full text.
  - `awaiting_upload`: there is an open request.
  - `not_retrieved`: queued, with no inbox text and no request. Either it was never
    attempted or preparation failed.
- `status.csv` never reads runs. `reason` comes only from the open request, and is empty
  for `not_retrieved`; the run's own reports keep preparation errors. `updated_at` is the
  inbox metadata's `retrieved_at` or the request's `updated_at`.
- `full_text_route` is `automatic`, `human_pdf` or empty.
- `status.md` lists the counts per stage and the `awaiting_upload` papers (DOI, title,
  expected drop name `<paper_id>.pdf`).
- It runs automatically at the end of `run_desk.py` and `tool.py submit-dir`, and on
  demand. It is not in Git; add both files to `.gitignore`.

### 2. Upload loop (`agents/retrieval/core/human_fulltext.py` and callers)

- `request_path()` returns `uploads/open/<id>.json`. On resolution the file moves to
  `uploads/done/<id>.json`. Re-requesting a paper that is in `done/` moves it back to
  `open/` and keeps `last_submission`, as happens in place today.
- All globs over `full_text_requests/*.json` change to read `uploads/open/` (pending) or
  both folders (resolved lookups): `human_fulltext._pending`, `ready_submission`,
  `preparation.py:178-196`, and `tool.py requests`.
- **Desk root.** Requests and drops move out of `inbox/`, so retrieval needs the desk
  root. My call: derive it as `inbox.parent` (the inbox is always `desk/inbox` today).
  There is no separate `--uploads` override, because nothing needs one yet.
- **Drop folder.** `tool.py submit-dir --dir` defaults to `desk/uploads/`, globbing only
  top-level `*.pdf`. Matching by `<paper_id>.pdf` already works. The **`NNN.pdf` /
  `--run-dir` entry-number hint is removed**, because entry numbers no longer exist.
  Title + DOI/first-author confirmation is unchanged.
- **After acceptance**, the dropped PDF moves to `uploads/done/<id>.pdf`. It is kept,
  not deleted, because for chapter requests it is the whole book and only the cut-out
  is kept in the inbox. The accepted bytes are at `inbox/<id>/human/<sha16>.pdf`.
- **Rejected submissions**: today `submit_pdf` writes the hash snapshot before
  validating. The snapshot now goes to a staging name under `uploads/` and is moved to
  `inbox/<id>/human/` only on acceptance. On rejection it goes to
  `uploads/rejected/<id>-<sha16>.pdf`, and `last_submission.source_pdf` records that
  desk-relative path. The dropped PDF stays in `uploads/` with its reason shown in
  `status.md`. So a rejected PDF never creates `inbox/<id>/human/` for a paper without
  full text.
- **Accepted PDF location.** This is `inbox/<resolved_paper_id>/human/<sha16>.pdf`,
  which is inside the inbox, so the containment checks in `preparation.py:33-36` and
  `screening/core/figures.py:62-67` still pass unchanged. `submission.source_pdf`
  stores this inbox-relative path. Chapter cut-outs go to
  `inbox/<id>/human/<sha16>_p<a>-<b>.pdf`.
- HPC: `scripts/hpc/resume_opkc.sh` and `run_opkc_submit_pdfs.sbatch` default `PDF_DIR`
  to `desk/uploads` and drop `--run-dir`. `--version-override` / chapter keys accept the
  `<paper_id>` stem or a DOI. They no longer accept `NNN`.

### 3. Run layout (`agents/screening`, `agents/action`, `scripts/`)

- `desk_graph.py` writes `<paper_id>.json` and writes `summary.json` and the task files
  into `reports/`. `run_desk.py` writes and checks `reports/run_configuration.json`.
- **Resume and summary match by paper ID, not position.** `summary.json` becomes a list
  of rows that each carry `paper_id`. Resume looks up a desk entry's previous row by
  `paper_id` (DOI/URL as fallback). Adding a queue file no longer invalidates a run.
- **Task reports** (`task_report.py`): section anchors become `## <paper_id> · …`, and
  tick preservation keys on `(paper_id, text)`. `main()` globs `*.json` entries that
  are screening entries, not `[0-9]{3}.json`, and drops the contiguity check.
- **`scripts/index_run.py`**: reads entries by paper ID, writes `reports/index.csv`,
  replaces the `entry` column with `paper_id`, and stops aligning with the desk file by
  position.
- **sbatch heredocs**: replace the `[0-9][0-9][0-9].json` globs, and point
  `run_configuration.json` / `summary.json` checks to `reports/`.
- **Action intake** (`intake.py`): `_index_path` looks in `reports/` first, then the
  existing `outputs/` and root fallbacks, so old runs still load. Entry discovery
  already ignores file names, so nothing changes there. Handoff root (`record_path.parent`)
  stays the run root because entries stay at the root.
- **`scripts/run_opkc_paper.sh`** (untracked, from this session): update the
  `summary.json` and `action_queue.txt` paths to `reports/`, and the comment.

### 4. Migration (`scripts/migrate_desk_layout.py`)

The script is idempotent and does a dry run by default (`--apply` to write). It prints
every move and rewrite.

1. **Requests**: `inbox/full_text_requests/*.json` go to `uploads/open/` or
   `uploads/done/` by `status`.
2. **Accepted PDFs**: each `inbox/human_submissions/<sha>/source.pdf` goes to
   `inbox/<resolved_id>/human/<sha16>.pdf`. Then rewrite `human_submission.source_pdf`
   in the paper's `*.meta.json` **and** the matching `inbox/papers.json` row, keeping
   them equal, plus `last_submission.source_pdf` in the request. Chapter cut-outs are
   handled the same way. Afterwards, re-run the cache check (`_cached`) on every
   human-PDF paper and **abort if any fails**.
   **Rejected/unused snapshots**: `human_submissions/<sha>/` folders that no paper's
   metadata references go to `uploads/rejected/<paper_id>-<sha16>.pdf`, using the
   request whose `last_submission` points at them; a snapshot nothing references goes
   to `uploads/rejected/<sha16>.pdf`. Rewrite those `last_submission.source_pdf`
   values. Today that is 7 folders.
3. **Drops**: `upload/*.pdf` go to `uploads/`. Each
   `inbox/full_text_requests/pdfs/NNN.pdf` is mapped to its requested-DOI ID through
   the entry order of `scripts/hpc/opkc_desk.json` (the same order used by `opkc_v3`
   and the cluster's `opkc_all`). It goes to `uploads/done/<id>.pdf` if that request
   is resolved, and to `uploads/<id>.pdf` if it is open. Unmapped files are reported
   and left alone. Today that is 37 resolved, 4 open and 2 unmapped.
4. **Runs**: for each run folder that has `NNN.json` entries, rename them to
   `<paper_id>.json` (requested-DOI ID; refuse on collision) and move run-level files
   into `reports/`. Rewrite `## NNN` anchors in the task files to `## <paper_id>`.
   Rewrite `summary.json` rows to include `paper_id`. If the run has a
   `paper_status_index.json`, rewrite each row's `record_path` and `file_path` to the
   new entry name, because the stored row overrides the fresh one in `intake.load_index`.
   **Refuse** if any row is `kb_review_pending`, because approval plans embed absolute
   entry paths and hashes. `runs/legacy` (old `p1`–`p5` format) is left untouched.
5. Remove the now-empty `upload/`, `inbox/full_text_requests/` and
   `inbox/human_submissions/`. Regenerate `status.csv`.

**Decided order (cluster confirmed in sync with this checkout on 2026-11-21):**

1. Here: land the code, run `migrate_desk_layout.py --apply`, and commit the code
   together with the migrated **tracked** files: request JSONs moved to
   `uploads/open|done/`, rewritten `*.meta.json` and `inbox/papers.json`, `.gitignore`,
   and docs.
2. Cluster: `git pull`, which brings the tracked moves and rewrites. Then run
   `migrate_desk_layout.py --apply` there. Because it is idempotent, it skips steps
   already reflected in tracked files and moves only the cluster's untracked files:
   accepted PDFs into `inbox/<id>/human/`, drops, rejected snapshots, and runs such as
   `opkc_all`.
3. Between pull and migration the cluster's metadata points at PDFs it has not moved
   yet. So the migration's final step re-verifies every human-PDF paper's hash. **No
   cluster job may run between the pull and the migration**, and the README states
   this.

The migration therefore has to handle a "tracked half already migrated" state. Its
idempotence check works per file: whether the target exists with the right hash, and
whether the metadata path already uses the new form.

### 5. Git-tracked files

Today `inbox/full_text_requests/*.json` and `.../pdfs/` are tracked. After the change,
`uploads/open/` and `uploads/done/` request JSONs are tracked, and drop PDFs are not
(all desk PDFs stay ignored). `desk/upload/.gitkeep` is replaced by
`desk/uploads/README.md`. `.gitignore` adds `desk/status.*` and drops the
`human_submissions/` line, because those PDFs now sit inside inbox paper folders and are
covered by the existing PDF ignore.

### 6. Tests and docs

- Update the tests that hard-code the old layout (listed in the recon):
  - retrieval: `test_human_fulltext.py`
  - screening: `test_desk_layout.py`, `test_desk.py`, `test_creation_mode.py`, `test_nvidia.py`
  - action: `test_handoff_guards.py`, `test_intake.py`, `conftest.py`, `helpers.py`,
    `test_ingestion_flow.py`, `test_real_opkc_v3.py`, plus the fixtures
    `tests/fixtures/screening_outputs/{000,001,006}.json`, renamed
- New tests:
  - `desk_status.py` stages
  - resume by paper ID after inserting a queue file
  - submit-dir with `<paper_id>.pdf` and drop removal
  - migration dry-run/apply on a fixture desk, including the human-PDF cache check
    and the pending-approval refusal
- Update the docs that describe the live layout: `desk/README.md`,
  `agents/README.md`, `agents/retrieval/README.md`, `agents/screening/README.md`,
  `agents/action/README.md`, the root `README.md` and `docs/screening-agent-workflow.md`.
  Historical docs are left as they are.

## Constraints

- Every agent suite and `KB/opkc` tests pass before and after the change.
- `desk/runs/ke2022-debug` is in use by a parallel debugging session. Migrate runs only
  when no screening process is running. The migration checks for a running
  `run_desk.py` and stops if it finds one.
- Follow the repo's surgical-change rule: no unrelated refactors.

## Left to the builder

- Exact column order and wording in `status.md`.
- The URL-slug function for URL-only entries.
- How to structure the migration script internally, and its output format.
- Ordering of implementation tasks, as long as the migration lands with or after the code
  that reads the new layout.

## My calls (please check)

1. Paper ID = requested-DOI ID, not resolved, for entry and request names.
2. Accepted human PDFs live at `inbox/<id>/human/<sha16>.pdf` (inside the inbox, so
   hash/containment checks need no change).
3. Dropped PDFs move to `uploads/done/` once accepted, and are not deleted. Rejected
   snapshots go to `uploads/rejected/`.
8. `status.csv` never reads runs, so `reason` is empty for `not_retrieved` papers.
4. The `NNN.pdf` / `--run-dir` hint is removed outright, with no compatibility mode.
5. `status.csv` and `status.md` are generated, Git-ignored, and refreshed at the end of
   `run_desk.py` and `submit-dir`.
6. `runs/legacy` is not migrated.
7. Resume matches by paper ID, so a run can grow when the queue grows.
