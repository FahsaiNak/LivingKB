# Paper workspaces and run assessments

Requested layout:
- Reusable paper text, original sources, metadata and downloaded datasets live in
  `desk/inbox/<paper_id>/`, with raw data under `data/`.
- Each run stores `screening.json`, `acquisition.json` and portable `evidence/`
  in `desk/runs/<run>/<paper_id>/`. Run summaries and task lists stay in `reports/`.

Implementation order and checks:
1. Add shared path helpers and legacy readers; test flat and nested records.
2. Acquire into the shared inbox with per-paper limits and hash checks; test that
   the paper index is not duplicated or overwritten and cached acquisition is reused.
3. Write paper-scoped run results and evidence; test preparation, resume, action
   intake/approval, task reports and run indexing without live models.
4. Add a dry-run, collision-checked migration for existing workspaces. Preserve
   original screening bytes and source file hashes; keep legacy layouts readable.
5. Migrate local files only after tests pass, update docs, and verify paper counts,
   existing data hashes and the unchanged authoritative KB.

No scientific decisions, KB rows, model configuration or source measurements change.
