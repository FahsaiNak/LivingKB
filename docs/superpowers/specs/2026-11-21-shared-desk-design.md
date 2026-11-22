# Shared desk folder

Date: 2026-11-21. Size: small change. Status: awaiting approval.

## Intent

Today the papers to screen, the prepared papers and the curator uploads sit
inside `screening/`. Move them to a top-level `desk/` folder next to `KB/`, so
retrieval, screening, action and people all use one visible place. Do this
without keeping two copies of anything, and keep paper PDFs and full text out
of Git.

## Goals

- One shared location for the queue, inbox, uploads and run results, with
  every stage defaulting to it.
- One queue file per paper (DOI), which people and agents can add.
- Track the small, non-copyrighted files in Git; never track paper PDFs or
  paper text.

## Non-goals

- No queue lifecycle such as moving files to `done/` (approach B was not
  chosen). Whether a paper is done is read from run results.
- No change to screening or action logic, record formats or the KB.
- No rewrite of Git history (see the open decision below).

## Anti-goals

- Two live inboxes or run folders after the move.
- PDFs, `paper.md` or downloaded data newly committed.

## Approaches

- **A, chosen: shared `desk/` folder, queue read as a directory.** Small
  change; keeps existing commands working.
- B: like A, plus moving files between `queue/`, `done/` and `failed/`. More
  machinery, and that state can drift from the actual results.
- C: move folders and pass flags every time. Nothing enforces the defaults, so
  stray copies reappear.

## Design

```
desk/
  README.md                      tracked: what goes where, who writes it
  queue/<paper_id>.json          tracked: {"doi", "title"?, "url"?}, one per paper
  inbox/papers.json              tracked
  inbox/<paper_id>/*.meta.json   tracked
  inbox/<paper_id>/paper.md, source.pdf, source.xml, source.html, data/   ignored
  inbox/full_text_requests/*.json   tracked (open PDF requests for curators)
  inbox/human_submissions/       ignored (curator PDFs after submission)
  upload/                        ignored, except .gitkeep (curators drop PDFs here)
  runs/<run>/                    ignored (screening results, action status)
```

Code changes:

- `screening/desk.py` `load_desk`: accept a directory as well as today's
  single file, reading each `*.json` sorted by filename. Validation is
  unchanged (DOI format, HTTPS URL, no duplicates).
- Defaults: `run_desk.py` uses `--desk desk/queue`, `--inbox desk/inbox` and
  `--output desk/runs/<timestamp>`. `retrieval/run.py` and `retrieval/tool.py`
  use `--inbox desk/inbox`. `tool.py submit-dir` defaults `--dir` to
  `desk/upload`. Action keeps its explicit `--screening-dir`, and examples
  point to `desk/runs/<run>`.
- `.gitignore`: the rules above. `.gitattributes`: remove the LFS rules for
  the old paths and add none, since nothing large is tracked in `desk/`.

Migration (my calls):

- Move `screening/outputs/inbox` to `desk/inbox`, and
  `screening/outputs/desk/*` to `desk/runs/`, on disk. Files stay on the
  machine.
- Untrack the PDFs, `paper.md` and data files in a new commit
  (`git rm --cached`), keeping the tracked metadata listed above.
  `screening/outputs/` is then empty and removed.
- Seed `desk/queue/` with one file per paper from
  `screening/fixtures/opkc/desk.json`. That fixture stays, because the
  evaluation tests use it.
- Update README, stage READMEs and `docs/screening-agent-workflow.md` paths.

Verification: all four test suites pass; a `--prepare-only` desk run against
`desk/queue` reuses the moved inbox without new downloads; `git ls-files desk`
contains no `.pdf` or `paper.md`.

## Open decision (yours, outside this change)

The PDFs and paper texts already in commits are pushed to
`origin/screening_output` (via Git LFS). Untracking stops new copies, but
history keeps the old ones. Removing them from history means rewriting pushed
branches and deleting LFS objects on GitHub, which affects anyone who has
pulled. This design leaves history unchanged unless you decide otherwise.

## Left to the builder

The `desk/README.md` wording, exact ignore patterns, and test names.
