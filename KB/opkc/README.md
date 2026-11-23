# Shared OPKC knowledge base

Retrieval, screening and action use this shared target so they inspect the same
KB and field vocabulary.

| File | Workflow role |
| --- | --- |
| [opkc.csv](opkc.csv) | Authoritative measurement rows; currently headers with no data rows |
| [schema.json](schema.json) | The 41 canonical columns, types, tiers, field guidance and ingestion policy |
| [kb_index.csv](kb_index.csv) | Derived paper/study coverage; do not edit separately |
| [inspection summary](inspection/summary.json) | Derived counts, missing values, type conflicts and content hashes |
| [store.py](store.py) | Shared paths, index/inspection generation and freshness checks |
| [handoff.py](handoff.py) | Hash-verified full text and selected source evidence |
| [interpretation.py](interpretation.py) | Source/cohort interpretation and extraction-readiness checks |
| [mappings.py](mappings.py) | Shared field-mapping validation |
| [desk_layout.py](desk_layout.py) | Shared workspace path rules |
| [runtime.py](runtime.py) | Validated settings from the root configuration, shared by all agents |
| [tables.py](tables.py) | Source-table readers shared by screening previews and action extraction (`.rds` data frames) |

## Refresh derived files

From the repository root:

```sh
python KB/opkc/store.py
```

The refresh never rewrites the authoritative CSV. It records hashes and generation
time, and raises errors for malformed inputs rather than publishing a partial
index. A header-only CSV produces an empty coverage index. Default runtime reads
check freshness, and an approved central action update refreshes the derived files.

## Agent access

- Retrieval uses the derived index to check known papers.
- Screening uses the index and shared field guidance. `--creation` disables KB
  coverage and DAI; `--kb-index PATH` selects a different index.
- Action uses the authoritative CSV and schema. `OPKC_KB_PATH` and
  `OPKC_SCHEMA_PATH` select custom targets. `OPKC_CORPUS_DIR` can explicitly select
  reference/index data for a custom target; a custom CSV does not inherit central coverage.

An index entry establishes existing measurement rows for a DOI/study, not complete
coverage of every dataset in a paper. Inspection reports structural issues; it
does not establish scientific correctness.

## Shared vocabulary

Screening checks evidence for nine essential fields: `Pathogen`, `TimeDays`,
`Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `DOI`, `IndivID` and
`IndivSpecies`. Action uses the full canonical measurement schema.

`IndivID` retains a study-local identity. Recruitment derives
`GlobalIndivID = StudyID + "_" + IndivID` when both values are available.
`GlobalInfectionID` is a counter within an individual, not an independent global key.
Vocabulary aliases guide source interpretation; they are not observed values or
automatic proof of a column mapping. Time anchors and units need source evidence.

The schema's `version` is the shared release authority, currently `2.4.0`.
New screening records use it for the report, vocabulary and accepted mappings.
[The screening-record contract](../../agents/schemas/screening_record.schema.json)
validates these fields; [action](../../agents/action/README.md) validates intake
before extracting rows.

## Applied changes

Only approved, supported action plans update the CSV. The writer rechecks target,
schema and source hashes and creates a journal with before/after snapshots and
an immutable receipt. These application files are generated beside the target
CSV; they do not exist before an application. Interrupted applications can be
replayed with action's recovery command.

Paper text and downloaded data belong in the shared desk inbox; screening
results and selected evidence belong in their run folders. Action proposals and
checkpoints use its configured storage. See [the desk layout](../../desk/README.md#generated-workspace).
