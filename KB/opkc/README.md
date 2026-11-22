# Shared OPKC knowledge base

This folder is the default OPKC target for retrieval, screening and action.
It is outside the agent implementations so they inspect the same state.

| File | Role | Owner |
| --- | --- | --- |
| `opkc.csv` | Authoritative working measurement rows | Approved action applications or deliberate curator updates |
| `schema.json` | Canonical 41 columns, types, tiers and field vocabulary | Reviewed schema changes |
| `kb_index.csv` | Paper/study index derived from actual CSV rows | `store.py`; do not edit separately |
| `inspection/summary.json` | Row/study/DOI counts, missing values, type conflicts and hashes | `store.py`; do not edit separately |
| `handoff.py` | Portable hashed full-text and selected-source evidence bundles | Screening export and action intake |
| `interpretation.py` | Shared source/cohort contract and extraction-readiness checks; separate from measurement columns | Screening source reviews and action extraction |
| `store.py` | Shared paths, deterministic index/inspection generation and freshness checks | Reusable infrastructure, with no LLM or evaluation-label dependency |

From the repository root:

```sh
python KB/opkc/store.py
```

The utility can also run by absolute path from any directory. It never rewrites
`opkc.csv`. Generated metadata records source/schema/index SHA-256 hashes and UTC
generation time. Each index entry also includes its source CSV hash, so even a
measurement-only revision changes the index snapshot identity. Default retrieval/action index reads and the screening desk check
freshness; approved central action revisions refresh it immediately. A header-only
CSV produces an empty index. Missing/malformed headers or rows raise an error rather
than replacing a good index with partial results. Historical value conflicts are
reported, not silently converted. This does not replace scientific validation.

## Agent access

- Retrieval's OPKC domain defaults to this `kb_index.csv`; `--kb-index` can override it.
- Screening defaults to this index and loads `schema.json` for its essential-field
  meanings. `--creation` deliberately disables coverage checks and DAI; it is
  mutually exclusive with `--kb-index`.
- Action defaults to this `opkc.csv` and `schema.json`. `OPKC_KB_PATH` and
  `OPKC_SCHEMA_PATH` remain explicit overrides. Its default corpus lookup uses this
  derived index, not frozen reference labels. A custom CSV does not inherit this
  target's coverage; `OPKC_CORPUS_DIR` can explicitly select its own reference/index.

An `IN_KB` index entry means that measurement rows exist for the DOI/study. It does
not establish that every dataset or measurement from the paper is already included.
Titles/cohorts are left blank unless represented by a future explicit metadata
source; generation does not import held-out evaluation labels or invent metadata.

## Shared vocabulary and identifiers

`schema.json` follows upstream OPKC's 41-column `STANDARD_SCHEMA`. The nine fields
marked essential retain screening's evidence requirements, allowed derivations and
counterexamples. Screening checks this subset; action can look up every canonical
field. Agent message schemas remain separate because they represent different stages.

`IndivID` is study-local. Recruitment proposals derive
`GlobalIndivID = StudyID + "_" + IndivID` only when both inputs are available.
`GlobalInfectionID` is an infection counter within an individual, not a standalone
dataset-wide infection key. Existing source IDs and measurements are preserved.

`legacy_field_names` are proposal input compatibility mappings. Source aliases
such as a table's `DOI` meaning day of illness are vocabulary hints, not automatic
KB column mappings or observed data evidence.

## Storage boundaries

Raw papers, downloads, model traces, proposals and checkpoints belong in their run
folders. Frozen fixtures stay in their test/evaluation folders. Scratch demos use
copies. The original CSV bytes were preserved during centralization, then backed up in
`../backups/` before a deliberate curator reset. The active CSV now has zero data
rows and all 41 canonical headers; backups are not decision inputs. The unused
byte-identical action demo CSV was removed.

Source-backed action applications now use a locked journal with approved hashes,
before/after snapshots and immutable receipts in `.opkc.csv.applications/` beside
the CSV. A pending application blocks another action writer; recovery completes
CSV/derived metadata and can retry screening status. External edits must coordinate
with this advisory lock. Publication and automated rollback remain open work in the
[workflow audit](../../docs/unified-workflow-audit.md).

The shared schema's `ingestion_policy` defines canonical measurement identity,
identifier derivation, source time anchors, and new true/false/blank boolean values.
Schema version 2.4.0 also governs semantic aliases, metadata header names,
evidence-backed participant-ID annotation cleanup, missing observations and
identical-observation collapse. These rules change no measurement columns.
Original source terms, IDs and all contributing row references stay in provenance;
normalization does not authorize invented quotations or conflicting observations.
Historical `Detected`/`Unspecified` values are not silently migrated. Cell provenance
and transformation details belong to the extraction/application artifacts, rather
than new ad hoc measurement columns. See [action](../../agents/action/README.md).

## Shared release version

The `version` in `schema.json` is the shared release authority (currently
`2.4.0`). Screening derives new records' `schema_version` from it, and records
that same value in `schema_vocabulary.version` and accepted field mappings.
The published screening-record schema validates agreement, and action derives
its accepted versions from that schema. Historical `1.0`–`1.7` records remain
readable without rewriting their versions.

When releasing a new contract, update the KB version and the published
screening-record schema together, retaining the supported historical rules.
The producer/validator compatibility tests enforce that they agree.
