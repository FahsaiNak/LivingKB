# Shared OPKC knowledge base

Retrieval, screening and action use this shared target so they inspect the same
KB and field vocabulary.

| File | Workflow role |
| --- | --- |
| [opkc-kb.csv](opkc-kb.csv) | The living KB: authoritative measurement rows the agents read and write. OPKC columns, then the workflow provenance columns |
| [import_report.json](import_report.json) | What the last OPKC import changed (counts and examples) |
| [studies.csv](studies.csv) | Curated study metadata: cohort names and aliases, collection period, related publications (`confirmed` yes/no) |
| `opkc.csv` | OPKC-format export of the living KB (`scripts/export_opkc.py`); generated, git-ignored |
| [schema.json](schema.json) | The 41 canonical columns, types, tiers, field guidance and ingestion policy; `workflow_fields` declares the living KB's provenance columns |
| [pathogens.json](pathogens.json) | Pathogen reference: background biology and name aliases (see below) |
| [kb_index.csv](kb_index.csv) | Derived paper/study coverage; do not edit separately |
| [inspection summary](inspection/summary.json) | Derived counts, missing values, type conflicts and content hashes |
| [store.py](store.py) | KB paths, index/inspection generation and freshness checks |

Code the agents share (configuration, desk layout, screening→action handoff,
source interpretation and table readers) lives in [agents/common](../../agents/common/README.md).

## The living KB

`opkc-kb.csv` starts from an OPKC release (`KB/opkc-og/`, never modified) and grows as
the action agent applies approved changes. Build it with:

```sh
python scripts/import_opkc.py            # refuses to replace an existing living KB
python scripts/import_opkc.py --force    # rebuild from the OPKC release (drops agent-added rows)
```

The import keeps every OPKC value and writes it the way the action agent writes
values, so the agent's duplicate detection and revisions recognise imported rows:
placeholder missing values (`<NA>`, `nan`) become blank, DOIs become bare lower-case
DOIs (a preprint `v1` suffix is removed), booleans become `true`/`false`, and numbers
use canonical text (`1.0` -> `1`). A sample ID that OPKC shares across specimens of
one individual gets a specimen-specific suffix, noted in that row's `ImportNote`. The
result must pass the action agent's admission check before it is written, and
`import_report.json` records every change.

Workflow columns (`schema.json` `workflow_fields`) follow the 41 OPKC columns:
`RecordOrigin` (`opkc_import` or `agent_recruit`), `OriginRelease`, `AddedAt`,
`ApplicationID`, `RevisedByApplicationID`, `ScreeningRecordID`, `SourceMappingID`,
`SourceSHA256`, `SourceDOI` and `ImportNote`. The action application fills them;
proposals cannot change them. `scripts/export_opkc.py` drops them to produce an
OPKC-format CSV. A CSV with only the OPKC columns (e.g. via `OPKC_KB_PATH`) still works.

## Study metadata and related publications

`studies.csv` has one row per KB study (StudyID + DOI): title, authors, year, `cohort`,
`cohort_aliases`, `setting`, collection period, `related_dois` (other publications whose
observations the study contains or that report the same cohort), `relation`, `evidence`
(exact quotes from the study's paper) and `confirmed`. The index carries them as
`cohort_aliases`, `collection_period`, `source_dois` (every listed link plus rows'
`SourceDOI`) and `confirmed_source_dois` (only `confirmed=yes` links).

- Screening treats `source_dois` as links to compare: a paper whose DOI is listed, or
  which names a cohort or alias, is compared with that study's `data_scope` rather than
  recorded as having no KB overlap. Cohort names alone never establish inclusion.
- The action agent sees a confirmed link as `IN_KB_RELATED` context (some of that
  publication's observations are in the study); full inclusion is screening's DAI decision.
- `confirmed` is `yes` (all related DOIs), `no`/blank (none), or the DOIs it confirms.
- When the action agent recruits a new study it appends that study's row, with the
  related publications from screening's provenance trace as unconfirmed candidates, and
  fills `SourceDOI` on the new rows when exactly one other publication is the source.
  Any other study first seen in the KB rows gets an unconfirmed stub. Existing rows are
  never changed by code: confirming a link is a curator's edit. Keep aliases
  distinctive: a generic phrase ("human challenge") makes unrelated papers candidates.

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

## Pathogen reference

[pathogens.json](pathogens.json) holds background biology for each pathogen:
`pathogen_type` (`virus`, `bacterium` or `parasite`), `family`, `genome`,
`aliases`, `hosts`/`incidental_hosts`, `reservoir`, `vectors`, `transmission`,
`specimens` and `subtypes`. It is read by
[agents/common/pathogens.py](../../agents/common/pathogens.py) and serves three
purposes:

- **Name normalization.** Every entry's name and aliases are merged into the
  `Pathogen` vocabulary ([agents/common/vocabulary.py](../../agents/common/vocabulary.py)),
  so a source term such as `DENV` or `influenza A virus` is recognized as the
  canonical `Dengue` or `Influenza`. `Pathogen` is a free-text schema field, so
  the reference does not restrict which values a row may hold; it decides which
  names are recognized.
- **Code rules.** An RNA `genome` makes a reported qPCR an RT-qPCR; listed
  `vectors` make pooled vector surveillance relevant; a host outside `hosts` and
  `incidental_hosts` raises a curator warning (never an error, since a new host
  can be the paper's finding).
- **Model context.** Short background lines are added to screening and action
  prompts.

It is never evidence for a paper's own values: `Pathogen`, `IndivSpecies`,
`SampleSource` and the rest still need the paper's quotes. Every entry is
`status: draft` until a curator confirms it, and listing a pathogen here does not
mean the KB holds data for it. `pathogen_type` is descriptive and not yet read by
code.

## Applied changes

Only approved, supported action plans update the CSV. The writer rechecks target,
schema and source hashes and creates a journal with before/after snapshots and
an immutable receipt. These application files are generated beside the target
CSV; they do not exist before an application. Interrupted applications can be
replayed with action's recovery command.

Paper text and downloaded data belong in the shared desk inbox; screening
results and selected evidence belong in their run folders. Action proposals and
checkpoints use its configured storage. See [the desk layout](../../desk/README.md#generated-workspace).
