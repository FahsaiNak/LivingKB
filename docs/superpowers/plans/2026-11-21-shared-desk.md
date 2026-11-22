# Shared Desk Folder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the queue, inbox, uploads and run results into a shared top-level `desk/` folder that every stage uses by default, with paper PDFs and text kept out of Git.

**Architecture:** `desk/` is a data folder only, with no code. Each entry point resolves its defaults from the repository root (`<root>/desk/...`). `load_desk` accepts a folder of one-file-per-paper JSON as well as the existing single file. Git ignore rules decide what is shared.

**Tech Stack:** Python 3, argparse, pytest, Git.

**Spec:** `docs/superpowers/specs/2026-11-21-shared-desk-design.md`

## Global Constraints

- Never track `*.pdf`, `paper.md`, `source.xml`, `source.html`, `data/` or `human_submissions/` under `desk/`.
- Tracked under `desk/`: `README.md`, `queue/*.json`, `inbox/papers.json`, `inbox/*/*.meta.json`, `inbox/full_text_requests/*.json`, `upload/.gitkeep`.
- `desk/runs/` is fully ignored.
- No Git history rewrite. Untrack with `git rm --cached` only; files stay on disk.
- No change to screening/action logic, record formats or `KB/`.
- No commits unless the user asks (repo rule).
- Python for tests: `/private/tmp/livingkb-action-verify/bin/python`.

## Review Focus

- A queue folder with a non-JSON file (`.DS_Store`, `README`) is ignored, not parsed. Pinned in Task 1.
- Two queue files with the same DOI fail with the existing duplicate error. Pinned in Task 1.
- An empty queue folder gives an empty desk, not an error. Pinned in Task 1.
- Running from a directory other than the repo root still resolves `desk/` correctly. Pinned in Task 2 (absolute defaults).
- After migration, nothing under `screening/outputs/` is left tracked, and no PDF under `desk/` is tracked. Pinned in Task 4's verification.

---

### Task 1: `load_desk` reads a queue folder

**Files:**
- Modify: `screening/desk.py` (`load_desk`)
- Test: `screening/tests/test_desk.py`

**Interfaces:**
- Produces: `load_desk(path) -> list[dict]`. Unchanged for a file. For a directory, reads every `*.json` (not hidden) sorted by filename; each file is one object `{"doi", "title"?, "url"?}`. The same validation and duplicate check apply across files.

- [ ] **Step 1: Write failing tests**

```python
def test_queue_folder_is_one_paper_per_file(tmp_path):
    q = tmp_path/'queue'; q.mkdir()
    (q/'10_1000_b.json').write_text(json.dumps({'doi': 'https://doi.org/10.1000/B', 'title': 'B'}))
    (q/'10_1000_a.json').write_text(json.dumps({'doi': '10.1000/a'}))
    (q/'.DS_Store').write_text('x'); (q/'README.md').write_text('notes')
    assert load_desk(q) == [{'doi': '10.1000/a', 'title': ''}, {'doi': '10.1000/b', 'title': 'B'}]

def test_queue_folder_rejects_duplicate_doi(tmp_path):
    q = tmp_path/'queue'; q.mkdir()
    (q/'a.json').write_text(json.dumps({'doi': '10.1000/a'})); (q/'b.json').write_text(json.dumps({'doi': '10.1000/A'}))
    with pytest.raises(ValueError, match='duplicate'):
        load_desk(q)

def test_empty_queue_folder_is_an_empty_desk(tmp_path):
    (tmp_path/'queue').mkdir()
    assert load_desk(tmp_path/'queue') == []
```

- [ ] **Step 2:** Run `cd screening && $PY -m pytest -q tests/test_desk.py -k queue_folder`. Expected: 3 FAIL.
- [ ] **Step 3:** In `load_desk`, when `Path(path).is_dir()`, set `rows` to the parsed objects of `sorted(p for p in path.glob('*.json') if not p.name.startswith('.'))`. Otherwise keep the current file parsing. The rest is unchanged.
- [ ] **Step 4:** Run the screening suite. Expected: all pass (292 + 3).

### Task 2: Every entry point defaults to `desk/`

**Files:**
- Modify: `screening/run_desk.py` (`--desk`, `--inbox`, `--output` defaults)
- Modify: `retrieval/tool.py` (`--inbox` default instead of required; `--dir` default `desk/upload` for `submit-dir`; drop `args.dir` from the submit-dir required check)
- Modify: `retrieval/run.py` (`--inbox` default)
- Modify: `action/tests/opkc_v3.py` (default run dir `../desk/runs/opkc_v3`)
- Test: `screening/tests/test_desk_layout.py` (new)

**Interfaces:**
- Defaults are absolute paths from each file's repo root: `DESK = Path(__file__).resolve().parents[1]/'desk'` (screening, retrieval). Queue `DESK/'queue'`, inbox `DESK/'inbox'`, runs `DESK/'runs'/<UTC timestamp>`, upload `DESK/'upload'`.

- [ ] **Step 1: Write failing tests.** Run each script's `--help` from `/tmp` with `subprocess` and assert the resolved defaults appear. For example, `str(ROOT/'desk'/'queue')` and `str(ROOT/'desk'/'inbox')` in `run_desk.py --help`, `str(ROOT/'desk'/'inbox')` in `retrieval/tool.py --help` and `retrieval/run.py --help`, and `str(ROOT/'desk'/'upload')` in `retrieval/tool.py --help`. Add `%(default)s` to those help strings where they're missing, so the test can see the defaults.
- [ ] **Step 2:** Run. Expected: FAIL (old defaults).
- [ ] **Step 3:** Change the defaults as listed. `screening/fixtures/opkc/desk.json` stays as an input that can still be passed with `--desk`.
- [ ] **Step 4:** Run all four suites. Expected: all pass. The opkc_v3 action tests skip when `desk/runs/opkc_v3` is absent, as before.

### Task 3: Ignore rules, `desk/README.md` and `upload/.gitkeep`

**Files:**
- Modify: `.gitignore`, `.gitattributes`
- Create: `desk/README.md`, `desk/upload/.gitkeep`, `desk/queue/.gitkeep`
- Test: `screening/tests/test_desk_layout.py`

- [ ] **Step 1: Write failing test** `test_git_ignores_paper_content_but_shares_metadata`. Run `git check-ignore -q --no-index <path>` from the repo root and assert it is ignored for `desk/inbox/p/paper.md`, `desk/inbox/p/source.pdf`, `desk/inbox/p/source.xml`, `desk/inbox/p/data/x.csv`, `desk/inbox/human_submissions/h/source.pdf`, `desk/upload/new.pdf` and `desk/runs/r/000.json`. Assert it is not ignored for `desk/queue/p.json`, `desk/inbox/papers.json`, `desk/inbox/p/p.meta.json`, `desk/inbox/full_text_requests/p.json` and `desk/upload/.gitkeep`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Add a `desk/` block to `.gitignore`: ignore `desk/runs/`, `desk/upload/*` with `!desk/upload/.gitkeep`, `desk/inbox/human_submissions/`, `desk/inbox/**/data/`, `desk/**/*.pdf`, `desk/**/*.PDF`, `desk/inbox/**/paper.md`, `desk/inbox/**/source.*`. Replace the `screening/outputs/...` LFS lines in `.gitattributes` with nothing; delete the file if it becomes empty. Write `desk/README.md`: a table of the four folders with columns *what goes here*, *who writes it*, *tracked?*, plus how a curator adds a paper (one JSON file in `queue/`) and supplies a PDF (drop it in `upload/`, then run `python retrieval/tool.py submit-dir --provided-by NAME --version published`).
- [ ] **Step 4:** Run. Expected: PASS.

### Task 4: Migrate existing files and untrack paper content

No new code. Run these from the repo root, in order.

- [ ] **Step 1:** `mkdir -p desk/runs && mv screening/outputs/inbox desk/inbox && mv screening/outputs/desk/* desk/runs/`. Move every remaining file under `screening/outputs/` (`paper_status_index.json`, `p*.json`, `eval*`) into `desk/runs/legacy/`, then `rmdir` the emptied folders.
- [ ] **Step 2:** `git rm -r --cached -q screening/outputs`. This untracks everything there; the files are already moved on disk.
- [ ] **Step 3:** Seed the queue. For each entry of `screening/fixtures/opkc/desk.json`, write `desk/queue/<paper_id>.json` with that entry, where `paper_id` comes from `retrieval/core/retrieve.py` `paper_id_for(doi)`. Check `len(load_desk('desk/queue')) == len(load_desk('screening/fixtures/opkc/desk.json'))`.
- [ ] **Step 4:** `git add desk`. Check that `git ls-files desk | grep -ciE '\.pdf$|paper\.md$|/data/|human_submissions|^desk/runs/'` prints `0`. Also check that `git ls-files screening/outputs` is empty.
- [ ] **Step 5:** Verify reuse without downloads, using a 2-paper desk with Ke2022 and 10.7554/elife.81849: run `python screening/run_desk.py --desk <tmp>/two.json --prepare-only --offline --creation --output <tmp>/run`. Expected: both entries `prepared` and `cached: true` in `<tmp>/run/summary.json`.

### Task 5: Update path references in docs

**Files:** `README.md`, `screening/README.md`, `retrieval/README.md`, `action/README.md`, `docs/screening-agent-workflow.md`, `action/run_demo.py` (docstring and help only)

- [ ] **Step 1:** Replace `screening/outputs/inbox`, `retrieval/outputs/inbox` and `outputs/inbox` with `desk/inbox`. Replace `screening/outputs/desk/<run>` with `desk/runs/<run>`. Add one line to the top-level README's "Shared KB location" section pointing to `desk/README.md`.
- [ ] **Step 2:** Check that `grep -rn "screening/outputs\|outputs/inbox" README.md docs/*.md */README.md action/run_demo.py` returns nothing, except deliberate historical mentions in `docs/evaluations/`.
- [ ] **Step 3:** Run all four suites. Expected: all pass.
