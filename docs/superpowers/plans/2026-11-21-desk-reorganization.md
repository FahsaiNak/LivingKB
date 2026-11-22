# Desk Reorganization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give `desk/` one regenerated retrieval-status table, one `uploads/` folder for
the human-PDF loop, and runs whose entries are named by paper and whose reports live in
`reports/`. Migrate the existing desk without breaking any hash check.

**Architecture:** A new shared module `KB/opkc/desk_layout.py` owns every layout rule:
IDs, folder names and entry discovery. Retrieval, screening, action and the scripts all
import it (they already import `KB.opkc`). Positional `NNN` logic is replaced by
paper-ID matching. A standalone, idempotent migration script converts old desks.

**Tech Stack:** Python 3.13 (`.venv`), pytest, bash (HPC scripts). No new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-21-desk-reorganization-design.md`

## Global Constraints

- Paper ID = `paper_id_for(requested DOI)`, not the resolved `preparation.paper_id`.
  When the input is a queue folder, the ID is the queue file stem. Entries with only a
  URL get a stable URL slug.
- Accepted human PDFs: `inbox/<resolved_paper_id>/human/<sha16>.pdf`, where `sha16` is
  the first 16 hex characters of the sha256. `submission.source_pdf` is stored
  inbox-relative.
- Chapter cut-outs: `inbox/<resolved_paper_id>/human/<sha16>_p<a>-<b>.pdf`.
- Rejected snapshots: `uploads/rejected/<paper_id>-<sha16>.pdf`. Their
  `last_submission.source_pdf` is stored desk-relative (`uploads/rejected/...`).
- Accepted drops move to `uploads/done/<paper_id>.pdf`. They are never deleted.
- Requests: `uploads/open/<paper_id>.json` (status `awaiting_full_text`) and
  `uploads/done/<paper_id>.json` (status `resolved`).
- Run entries: `runs/<run>/<paper_id>.json`. Run-level files go in
  `runs/<run>/reports/`: `summary.json`, `run_configuration.json`, `index.csv`,
  `human_tasks.md`, `recovery_tasks.md`, `paper_status_index.json`, plus historical
  `index_with_human.csv`, `label_disagreements.md`, `evaluation.json` and
  `action_queue.txt`.
- `desk/status.csv` and `desk/status.md` are generated, Git-ignored, and never read runs.
- `status.csv` columns, in order: `paper_id, doi, title, stage, full_text_route,
  resolved_paper_id, request_file, reason, updated_at`. `stage` is one of
  `retrieved | awaiting_upload | not_retrieved`.
- The `NNN.pdf` / `--run-dir` hint is removed.
- Desk root = `inbox.parent`.
- `runs/legacy` is never migrated.
- Every agent suite and `KB/opkc` tests must pass before and after the change.
- Surgical changes only: no refactors beyond what each task names.

## Review Focus

1. **A human-PDF paper loaded after migration.** Expect a cache hit with no
   re-preparation and no `awaiting_full_text`. Task 6 tests `_cached` on every migrated
   human paper.
2. **A queue file added between a run and its resume.** Expect earlier papers to be kept
   and the new one processed. Task 3 has `test_resume_after_inserting_queue_file`.
3. **A preprint and its published version both queued.** Expect two distinct entries,
   with no overwrite. Task 3 has `test_preprint_and_published_entries_distinct`.
4. **Migration run twice, or on a checkout whose tracked files are already migrated
   (cluster after pull).** Expect the second run to be a no-op that reports "already
   migrated". Task 6 has `test_migration_idempotent_and_half_migrated`.
5. **A rejected PDF.** Expect the drop to stay in `uploads/`, a snapshot in
   `uploads/rejected/`, and no `inbox/<id>/human/` folder. Task 2 has
   `test_rejected_pdf_creates_no_inbox_folder`.

---

### Task 0: Baseline

- [ ] **Step 1: Run every suite and record results**

Run from the repo root:
`(cd agents/retrieval && ../../.venv/bin/python -m pytest -q) ; (cd agents/screening && ../../.venv/bin/python -m pytest -q) ; (cd agents/action && ../../.venv/bin/python -m pytest -q) ; .venv/bin/python -m pytest -q KB/opkc`

Expected: record the pass, fail and skip counts in the task notes. Any failure that
already exists here is not this work's to fix; list it and carry on.

- [ ] **Step 2: Create the branch**

```bash
git switch -c desk-reorg
```

---

### Task 1: Shared layout module

**Files:**
- Create: `KB/opkc/desk_layout.py`
- Test: `KB/opkc/tests/test_desk_layout.py`

**Interfaces:**
- Produces:
  - `paper_id_for(doi: str) -> str`: the same rule as
    `agents/retrieval/core/retrieve.py:27`. It strips `https://doi.org/` / `doi:` and
    lowercases first.
  - `url_slug(url: str) -> str`: `'url_' + sha256(url)[:16]`.
  - `entry_id(entry: dict, queue_name: str | None = None) -> str`: the queue file stem
    if `queue_name` is given, else `paper_id_for(entry['doi'])` if there is a DOI, else
    `url_slug(entry['url'])`.
  - `REPORTS = 'reports'`.
  - `reports_dir(run: Path) -> Path`: returns `run/'reports'`.
  - `entry_files(run: Path) -> list[Path]`: sorted `*.json` files in the run root, not
    starting with `.`.
  - `uploads_dir(inbox: Path) -> Path`: returns `Path(inbox).parent/'uploads'`.
  - `request_file(inbox: Path, paper_id: str, status: str) -> Path`: returns
    `uploads/open/<id>.json` for `awaiting_full_text` and `uploads/done/<id>.json`
    otherwise.
  - `find_request(inbox: Path, paper_id: str) -> Path | None`: looks in `open/` first,
    then `done/`.
  - `human_pdf_rel(paper_id: str, sha256_hex: str, pages: tuple[int, int] | None = None) -> str`:
    returns `'<id>/human/<sha16>.pdf'`, or `'<id>/human/<sha16>_p<a>-<b>.pdf'` when
    `pages` is given.

- [ ] **Step 1: Write failing tests**

```python
def test_paper_id_matches_retrieval_rule():
    assert paper_id_for('https://doi.org/10.1038/S41564-022-01105-z') == '10_1038_s41564_022_01105_z'
def test_entry_id_prefers_queue_stem_then_doi_then_url():
    assert entry_id({'doi': '10.1/x'}, 'custom.json') == 'custom'
    assert entry_id({'doi': '10.1/x'}) == '10_1_x'
    assert entry_id({'doi': None, 'url': 'https://a.org/p'}).startswith('url_')
    assert entry_id({'doi': None, 'url': 'https://a.org/p'}) == entry_id({'doi': None, 'url': 'https://a.org/p'})
def test_request_file_locations(tmp_path):
    inbox = tmp_path/'desk'/'inbox'
    assert request_file(inbox, 'p', 'awaiting_full_text') == tmp_path/'desk/uploads/open/p.json'
    assert request_file(inbox, 'p', 'resolved') == tmp_path/'desk/uploads/done/p.json'
def test_find_request_prefers_open(tmp_path): ...  # both exist -> open/; only done -> done/; neither -> None
def test_human_pdf_rel():
    h = 'ab'*32
    assert human_pdf_rel('p', h) == 'p/human/abababababababab.pdf'
    assert human_pdf_rel('p', h, (3, 9)) == 'p/human/abababababababab_p3-9.pdf'
def test_entry_files_ignores_hidden_and_subdirs(tmp_path): ...  # reports/x.json and .tmp.json excluded
```

- [ ] **Step 2: Run, expect failure**

Run: `.venv/bin/python -m pytest -q KB/opkc/tests/test_desk_layout.py`
Expected: an ImportError on `KB.opkc.desk_layout`.

- [ ] **Step 3: Implement `KB/opkc/desk_layout.py` with the interfaces above**

- [ ] **Step 4: Run, expect pass** (same command)

- [ ] **Step 5: Commit**

```bash
git add KB/opkc/desk_layout.py KB/opkc/tests/test_desk_layout.py
git commit -m "Add shared desk layout rules"
```

---

### Task 2: Upload loop in retrieval

**Files:**
- Modify: `agents/retrieval/core/human_fulltext.py`: `request_path` (12-13),
  `request_pdf` (23-51), `ready_submission` (54-), `submit_pdf` (123-232), `_pending`
  (235-241), remove `_entry_doi` (244-247) and the `run_dir` branches in `filename_hint`
  (250-256) and `match_pdf` (322-382), `extract_chapter` output path (313), `submit_dir`
  (393-440).
- Modify: `agents/retrieval/core/preparation.py:178-196`: the URL lookup and the
  resolved-request update.
- Modify: `agents/retrieval/tool.py`: `--dir` default `DESK/'uploads'`, remove
  `--run-dir`, and make the `requests` action glob `uploads/open/`. There is no
  `--uploads` override: the uploads folder is always `inbox.parent/'uploads'`.
- Modify: `agents/retrieval/README.md` (upload sections).
- Test: `agents/retrieval/tests/test_human_fulltext.py`, `test_preparation.py`.

**Interfaces:**
- Consumes: `desk_layout.request_file`, `find_request`, `uploads_dir`, `human_pdf_rel`,
  `paper_id_for`.
- Produces:
  - `request_path(inbox, doi) -> Path` keeps its signature and returns
    `find_request(...)` or the `open/` path for new requests.
  - `_move_request(inbox, paper_id, task) -> Path` saves the task to the folder that
    matches `task['status']` and removes the copy in the other folder.
  - `submit_dir(deps, directory, provided_by, version, overrides=None, chapter_pages=None)`:
    `run_dir` is removed.
  - Every report's `human_request_file` points to the new path.

- [ ] **Step 1: Update existing tests to the new layout and add new ones** (all in `test_human_fulltext.py`)

```python
def test_request_created_in_open_and_moved_to_done_on_acceptance(...):
    # request_pdf -> uploads/open/<id>.json exists; after successful submit_pdf:
    assert not (uploads/'open'/f'{pid}.json').exists() and (uploads/'done'/f'{pid}.json').exists()
def test_accepted_pdf_stored_in_paper_folder(...):
    assert meta['retrieval']['human_submission']['source_pdf'] == f'{resolved}/human/{sha[:16]}.pdf'
    assert (inbox/meta['retrieval']['human_submission']['source_pdf']).exists()
def test_accepted_drop_moves_to_done(...):   # via submit_dir
    assert not (uploads/f'{pid}.pdf').exists() and (uploads/'done'/f'{pid}.pdf').exists()
def test_rejected_pdf_creates_no_inbox_folder(...):
    assert (uploads/f'{pid}.pdf').exists()                       # drop stays
    assert list((uploads/'rejected').glob(f'{pid}-*.pdf'))
    assert not (inbox/pid/'human').exists()
    assert task['last_submission']['source_pdf'].startswith('uploads/rejected/')
def test_paper_id_filename_hint_without_run_dir(...):   # replaces the NNN.pdf tests at :213-255, :370-399
    assert result['results'][0]['matched_by'] == 'filename'
def test_rerequest_moves_done_back_to_open_keeping_last_submission(...)
def test_chapter_cutout_in_paper_human_folder(...):
    assert re.fullmatch(rf'{resolved}/human/[0-9a-f]{{16}}_p\d+-\d+\.pdf', src)
```

Also remove the `'003.json'`/`'007.json'` run fixtures and the `{'003': ...}` override
keys from the existing tests. Overrides are keyed by paper-ID stem.

- [ ] **Step 2: Run, expect failures**

Run: `cd agents/retrieval && ../../.venv/bin/python -m pytest -q tests/test_human_fulltext.py tests/test_preparation.py`
Expected: failures on the new paths.

- [ ] **Step 3: Implement**

In `submit_pdf`, write the snapshot to `uploads/.staging/<sha>.pdf` and validate from
there. On acceptance, move it to `inbox/<pid>/human/<sha16>.pdf` *before*
`retrieve._write` and set `source_pdf` to that inbox-relative path. On rejection, move
it to `uploads/rejected/<requested_id>-<sha16>.pdf` and set `source_pdf` to that
desk-relative path. In `submit_dir`, move an accepted drop to `uploads/done/<id>.pdf`;
for chapters the whole book is the drop. Leave rejected and skipped drops where they
are. `extract_chapter` writes its cut-out to the staging folder, so it lands in the
paper's `human/` folder only on acceptance.

- [ ] **Step 4: Run the whole retrieval suite, expect pass**

Run: `cd agents/retrieval && ../../.venv/bin/python -m pytest -q`

- [ ] **Step 5: Commit**

```bash
git add agents/retrieval KB/opkc
git commit -m "Retrieval: move the human-upload loop into desk/uploads"
```

---

### Task 3: Run entries named by paper, resume by paper ID

**Files:**
- Modify: `agents/screening/desk.py` (`load_desk` adds `'paper_id'` to each entry via
  `desk_layout.entry_id`, passing the queue file name when reading a folder)
- Modify: `agents/screening/desk_graph.py`: `run_desk` (68-195). This covers the resume
  check (83-100), `--reuse-preparation` (keep matching by DOI/URL), and `persist`
  (writes `<paper_id>.json`, adds `'paper_id'` to the row, and writes
  `reports/summary.json` in desk order, merging this run's rows with previous rows by
  paper ID).
- Modify: `agents/screening/run_desk.py:59-65`: `reports/run_configuration.json`,
  creating `reports/`.
- Modify: `agents/screening/core/task_report.py`:
  - `SECTION_RE = re.compile(r'^## (\S+) · ')`
  - `human_tasks_md` / `recovery_tasks_md` use `row['paper_id']` (falling back to
    `f'{i:03d}'` only for rows without it)
  - `_header` link text becomes `` entry `{paper_id}.json` ``
  - `write_task_files` writes to `reports/`
  - `main` reads `desk_layout.entry_files(run)` and drops the contiguity check
- Modify: `agents/screening/README.md` (run tree).
- Test: `agents/screening/tests/test_desk.py`, `test_desk_layout.py`,
  `test_creation_mode.py`, `test_nvidia.py`.

**Interfaces:**
- Consumes: `desk_layout.entry_id`, `reports_dir`, `entry_files`.
- Produces:
  - Every row in `reports/summary.json` has key `paper_id`.
  - Entry files are `<run>/<paper_id>.json`.
  - Task-file anchors are `## <paper_id> · `.

- [ ] **Step 1: Update and add tests** (`test_desk.py`)

```python
def test_entry_written_by_paper_id(...):
    assert (out/'10_1_a.json').exists() and not (out/'000.json').exists()
    assert json.loads((out/'reports/summary.json').read_text())[0]['paper_id'] == '10_1_a'
def test_resume_after_inserting_queue_file(...):
    # run with queue {b}, then add queue file 'a' (sorts first), resume:
    # b is skipped (screen_fn not called for b), a is processed, summary order == desk order [a, b]
def test_preprint_and_published_entries_distinct(...):
    # queue preprint DOI and its published DOI; both prepare to the same resolved paper_id
    assert {p.name for p in entry_files(out)} == {f'{preprint_id}.json', f'{published_id}.json'}
def test_task_ticks_preserved_by_paper_id(...):   # replaces the '## 000 · ' assertions at :220-227
def test_old_positional_summary_still_resumes(...):  # previous summary rows without paper_id match by DOI
```

Change `out/'summary.json'` → `out/'reports/summary.json'` and
`'run_configuration.json'` → `'reports/run_configuration.json'` in the listed tests.
`test_desk_layout.py:32-40`: help text `DESK/'uploads'`, `desk/runs/r/<id>.json`, and
the uploads paths.

- [ ] **Step 2: Run, expect failures**

Run: `cd agents/screening && ../../.venv/bin/python -m pytest -q tests/test_desk.py tests/test_desk_layout.py tests/test_creation_mode.py tests/test_nvidia.py`

- [ ] **Step 3: Implement as described in Files**

- [ ] **Step 4: Run the whole screening suite, expect pass**

Run: `cd agents/screening && ../../.venv/bin/python -m pytest -q`

- [ ] **Step 5: Commit**

```bash
git add agents/screening KB/opkc
git commit -m "Screening: name run entries by paper, keep reports in reports/, resume by paper ID"
```

---

### Task 4: Action intake and run scripts

**Files:**
- Modify: `agents/action/agent/intake.py:251-259` (`_index_path`). The order is
  `reports/paper_status_index.json` if it exists, then the existing `outputs/` and root
  fallbacks. Write new indexes to `reports/` when `reports/` exists.
- Modify: `scripts/index_run.py:70-155`. Iterate `desk_layout.entry_files(run)`, replace
  column `entry` with `paper_id`, add `resolved_paper_id`, align with the desk by
  `entry_id` (not position), and write `reports/index.csv`. `--desk` still lists
  not-yet-started papers.
- Modify: `scripts/hpc/run_opkc_prepare.sbatch:45,53,58` and
  `run_opkc_screening.sbatch:52,55,103,117,132,137`. Use the `reports/` paths for
  `run_configuration.json` and `summary.json`, and replace the `[0-9][0-9][0-9].json`
  glob with `[!.]*.json` in the run root.
- Modify: `scripts/run_opkc_paper.sh`: `summary.json` → `reports/summary.json`,
  `action_queue.txt` → `reports/action_queue.txt`, and the `000.json` comment.
- Modify: `agents/action/README.md:52-56,72`.
- Test: `agents/action/tests/test_handoff_guards.py`, `test_intake.py`, `conftest.py`,
  `helpers.py`, `test_ingestion_flow.py`, `test_real_opkc_v3.py`. Rename the fixtures
  `tests/fixtures/screening_outputs/{000,001,006}.json` to their paper IDs.
- Test: new `scripts/tests/test_index_run.py` (create `scripts/tests/`).

**Interfaces:**
- Consumes: `desk_layout.entry_files`, `reports_dir`, `entry_id`.
- Produces: the `index.csv` column list starts with `paper_id`, not `entry`.

- [ ] **Step 1: Update and add tests**

```python
# agents/action/tests/test_intake.py
def test_status_index_found_in_reports(tmp_path):   # reports/paper_status_index.json is read and written
def test_old_outputs_index_still_found(tmp_path):   # back-compat
def test_paper_named_entries_load(tmp_path):        # <paper_id>.json loads; record_path == '<paper_id>.json'
# scripts/tests/test_index_run.py
def test_index_rows_by_paper_id(tmp_path):
    assert rows[0]['paper_id'] == '10_1_a' and 'entry' not in rows[0]
def test_not_started_desk_entry_listed(tmp_path):   # desk has a paper with no entry -> status not_started
```

- [ ] **Step 2: Run, expect failures**

Run: `cd agents/action && ../../.venv/bin/python -m pytest -q` and
`.venv/bin/python -m pytest -q scripts/tests`

- [ ] **Step 3: Implement as described in Files**

Check the sbatch edits with `bash -n` on each file.

- [ ] **Step 4: Run, expect pass** (same commands, plus `bash -n scripts/hpc/*.sbatch scripts/hpc/*.sh scripts/run_opkc_paper.sh`)

- [ ] **Step 5: Commit**

```bash
git add agents/action scripts
git commit -m "Action and run scripts: read paper-named entries and reports/"
```

---

### Task 5: Desk status report

**Files:**
- Create: `scripts/desk_status.py`
- Modify: `agents/screening/run_desk.py` (end of `main`) and `agents/retrieval/tool.py`
  (after `submit-dir`): call `write_status(desk_root)`. A failure prints a warning and
  never changes the exit code.
- Modify: `.gitignore`: add `desk/status.csv` and `desk/status.md`.
- Test: `scripts/tests/test_desk_status.py`

**Interfaces:**
- Consumes: `desk_layout.entry_id`, `uploads_dir`, `find_request`.
- Produces:
  - `build_status(desk: Path) -> list[dict]`, with the columns from Global Constraints.
  - `write_status(desk: Path) -> tuple[Path, Path]`.
  - The CLI is `python scripts/desk_status.py [--desk desk]`.

Stage rule:
- `retrieved` if `inbox/papers.json` has a row whose `doi` equals the requested DOI or
  whose `requested_doi` equals it, and its `file` exists.
- `awaiting_upload` if `uploads/open/<id>.json` exists.
- `not_retrieved` otherwise.

`full_text_route` comes from the row's `retrieval.route`: `human_pdf` stays `human_pdf`,
and any other route becomes `automatic`. `reason` is the open request's `reason`.
`updated_at` is the row's `retrieved_at` or the request's `updated_at`. `status.md`
gives the counts per stage, then a table of `awaiting_upload` papers (DOI, title, drop
name `<paper_id>.pdf`), then rejected drops still in `uploads/` with the reason taken
from `last_submission.validation_issues`.

- [ ] **Step 1: Write failing tests**

```python
def test_three_stages(tmp_path):   # fixture desk: one retrieved, one with open request, one bare
    assert [r['stage'] for r in rows] == ['retrieved', 'awaiting_upload', 'not_retrieved']
def test_resolved_preprint_counts_as_retrieved(tmp_path):   # papers.json row has requested_doi == queued DOI
    assert rows[0]['stage'] == 'retrieved' and rows[0]['resolved_paper_id'] != rows[0]['paper_id']
def test_status_md_lists_owed_pdfs(tmp_path):
    assert f'{pid}.pdf' in md and '1 awaiting_upload' in md
def test_does_not_read_runs(tmp_path):   # a desk with runs/ present but unreadable gives the same rows
```

- [ ] **Step 2: Run, expect failure**

Run: `.venv/bin/python -m pytest -q scripts/tests/test_desk_status.py`

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run, expect pass**

Run the test, then `.venv/bin/python scripts/desk_status.py` on the real desk (read-only
except the two outputs). Expect counts that match today's `retrieved=113,
awaiting_upload=21`, give or take the 3 inbox folders without text.

- [ ] **Step 5: Commit**

```bash
git add scripts/desk_status.py scripts/tests/test_desk_status.py agents/screening/run_desk.py agents/retrieval/tool.py .gitignore
git commit -m "Add desk/status.csv retrieval status report"
```

---

### Task 6: Migration script

**Files:**
- Create: `scripts/migrate_desk_layout.py`
- Test: `scripts/tests/test_migrate_desk_layout.py`, with a fixture desk built in
  `tmp_path` that mirrors the real old layout: a resolved and an open request, one
  accepted hash folder referenced by meta and papers.json, one rejected snapshot
  referenced only by `last_submission`, one unreferenced snapshot, a chapter cut-out,
  `full_text_requests/pdfs/000.pdf` + `001.pdf` mapped through a 2-entry desk JSON, and
  a run with `000.json`/`001.json`, `summary.json`, task files with ticked `## 000 · `
  sections, and a `paper_status_index.json`.

**Interfaces:**
- Consumes: everything in `desk_layout`, and
  `agents/retrieval/core/preparation._cached`, imported by adding `agents/retrieval` to
  `sys.path`, used for the final verification.
- Produces: the CLI
  `python scripts/migrate_desk_layout.py [--desk desk] [--desk-order scripts/hpc/opkc_desk.json] [--apply]`.
  It prints one line per action (`MOVE a -> b`, `REWRITE file key`, `SKIP (already
  migrated) ...`, `REFUSE ...`) and exits non-zero on any REFUSE or failed verification.

The steps, in order, follow spec §4:
1. Requests.
2. Accepted PDFs, with meta, `papers.json` and request rewrites, and rejected/unused
   snapshots.
3. Drops, mapped through `--desk-order`.
4. Runs: every folder with `[0-9][0-9][0-9].json` except `legacy`. Rename entries to
   the requested-DOI ID from `preparation.requested_doi` or `doi`. Move reports. Rewrite
   anchors and summary rows. Rewrite `paper_status_index.json` `record_path` and
   `file_path`. REFUSE on `kb_review_pending` or on an ID collision.
5. Remove empty old folders and run `write_status`.

Before step 1, REFUSE if `pgrep -f run_desk.py` finds a process. Idempotence works per
file: skip a move whose target exists with the same sha256, and skip a rewrite whose
value is already in the new form.

- [ ] **Step 1: Write failing tests**

```python
def test_dry_run_changes_nothing(fixture_desk):
    assert snapshot(fixture_desk) == before
def test_apply_produces_target_layout(fixture_desk):
    assert (desk/'uploads/open'/f'{open_id}.json').exists() and (desk/'uploads/done'/f'{done_id}.json').exists()
    assert (desk/'uploads/done'/f'{done_id}.pdf').exists() and (desk/'uploads'/f'{open_id}.pdf').exists()
    assert list((desk/'uploads/rejected').glob('*.pdf')) and not (desk/'inbox/human_submissions').exists()
    assert (run/f'{pid0}.json').exists() and (run/'reports/summary.json').exists()
    assert '- [x]' in (run/'reports/human_tasks.md').read_text() and f'## {pid0} · ' in (run/'reports/human_tasks.md').read_text()
    assert json.loads((run/'reports/paper_status_index.json').read_text())[key]['record_path'] == f'{pid0}.json'
def test_human_pdf_cache_check_passes_after_migration(fixture_desk):
    _cached(inbox, pid, papers[pid], doi)   # no exception, for every human-PDF paper
def test_migration_idempotent_and_half_migrated(fixture_desk):
    # second --apply: exit 0, only SKIP lines; and a desk where requests/meta are already
    # migrated but human_submissions/ still holds the PDFs (cluster after pull) migrates cleanly
def test_refuses_pending_approval(fixture_desk):   # paper_status_index row kb_review_pending -> exit != 0, nothing moved
def test_refuses_id_collision(fixture_desk)
def test_legacy_run_untouched(fixture_desk)
```

- [ ] **Step 2: Run, expect failure**

Run: `.venv/bin/python -m pytest -q scripts/tests/test_migrate_desk_layout.py`

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Dry-run on the real desk and review the output with the user**

Run: `.venv/bin/python scripts/migrate_desk_layout.py`
Expected:
- 59 request moves (21 open, 38 done)
- 35 accepted-PDF moves with meta and `papers.json` rewrites, plus chapter cut-outs
- 7 rejected/unused snapshots
- 44 drop PDFs (37 done, 4 open, 2 reported as unmapped and left)
- runs `opkc_v3`, `ke2022-local` and `ke2022-debug` migrated, and `legacy` skipped

**Stop here and show the user before applying.**

- [ ] **Step 6: Commit the script**

```bash
git add scripts/migrate_desk_layout.py scripts/tests/test_migrate_desk_layout.py
git commit -m "Add idempotent desk layout migration"
```

---

### Task 7: Apply the migration here, docs, final check

**Files:**
- Modify: `desk/README.md` (new folder table, the "Supply a PDF" section, and the cluster
  order from spec §4: commit here → cluster `git pull` → cluster
  `migrate_desk_layout.py --apply` → no jobs in between).
- Create: `desk/uploads/README.md` (drop `<paper_id>.pdf` here; `open/` lists what's
  needed; `status.md` has the summary). Delete `desk/upload/.gitkeep`.
- Modify: `agents/README.md:15,38,44`, the root `README.md:49,148,154-156,164,226`, and
  `docs/screening-agent-workflow.md:20,60,64,183-186,200-206,216-218,263`. In the last
  one, also drop the references to the deleted `label_disagreements.py`.
- Modify: `.gitignore:19-21`: replace `desk/upload/*` and its `.gitkeep` exception with
  `desk/uploads/*.pdf`, `desk/uploads/done/*.pdf`, `desk/uploads/rejected/` and
  `desk/uploads/.staging/`, and drop the `desk/inbox/human_submissions/` line.

- [ ] **Step 1: Apply the migration** (only after the user approved the Task 6 dry run)

Run: `.venv/bin/python scripts/migrate_desk_layout.py --apply`
Expected: exit 0, and the final verification reports every human-PDF paper OK.

- [ ] **Step 2: Check the result**

Run: `.venv/bin/python scripts/desk_status.py && head -5 desk/status.md && git status --short desk | head -20`
Expected:
- the status counts match the dry run
- Git shows the request JSONs renamed under `desk/uploads/`, and the 35 meta files and
  `papers.json` modified
- no PDFs are tracked

- [ ] **Step 3: Update the docs and `.gitignore` as listed**

- [ ] **Step 4: Run every suite (the Task 0 command) and compare with the baseline**

Expected: no new failures.

- [ ] **Step 5: Commit**

```bash
git add -A desk/README.md desk/uploads desk/inbox desk/upload .gitignore agents/README.md README.md docs/screening-agent-workflow.md
git commit -m "Migrate desk to uploads/ and paper-named runs; update docs"
```
