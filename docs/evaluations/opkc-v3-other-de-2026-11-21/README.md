# Additional screened DE papers: action benchmark

**The Ke2022 success does not generalize to this batch.** Eight additional `opkc_v3`
entries were tested without changing production code. Four reached the action
graph and four were blocked at intake. One candidate set passed both automatic
checks, but comparison found scientifically incorrect metadata. No additional
scientifically aligned end-to-end pass was demonstrated.

Every case used a separate empty private KB, local `qwen3:8b` for planning and
verification, reasoning off, 16,384 context tokens, a 2,304-token output limit and
three maximum planning attempts. There were ten model calls in total. All runs
stopped before human approval/application. The authoritative KB, all eight private
KBs and all original screening records are unchanged; all KBs have zero data rows.

## Reference and inputs

Seven entries match an OPKC ingestion script by case-insensitive DOI. Eales2025
is an additional base-DOI match requiring version review: screening uses an
unversioned preprint DOI, whereas the reference identifies v1. This is not a claim
to have tested every source cohort nested inside OPKC's aggregate studies.

OPKC references are pinned to commit
`1bf152ff24919fa46ece7b9bbaf1978ad8a34484`. Each inspected study formatter was
executed with its own reference inputs and the reference schema, redirecting file
reads to private copies. Formatter row counts include missing quantities; they
are not assumed to equal the final populated KB counts. The reference summaries
record both counts. OPKC reference tables were evaluation targets, never supplied
to the action model as extraction evidence.

All eight original paper hashes match. Four selected table artifacts were
reacquired from screening's existing URLs and matched their recorded SHA-256
hashes, including the exact selected Jones CSV member inside the Zenodo ZIP.
Kissler and Hakki inputs are byte-identical to OPKC's raw reference inputs.

## Results

| Screening file / study | Workflow outcome | Candidate rows | Reference comparison |
| --- | --- | ---: | --- |
| `001.json` / Kissler2023 | Failed validation | 0 | Conflicting measurement identities; infection/sample distinctions are missing from the plan. |
| `005.json` / Hakki2022 | Automatic validation and verification passed; paused for review | 752 | **False positive:** incorrect units, specimen and time-anchor metadata. |
| `010.json` / Jones2021 | Failed validation | 0 | Conflicting identities; the selected culture dataset differs from the script's main cohort. |
| `127.json` / Eales2025 | Failed time-evidence validation | 0 | Rejected plan also assigns Human to cattle and serum to a milk source; reference does not ingest this selected cohort. |
| `003.json` / Wagstaffe2024 | Blocked at intake | 0 | Screening's `method_status="visually_verified"` is rejected by the current record schema. |
| `007.json` / Waickman2022 | Blocked at intake | 0 | Same schema incompatibility. |
| `014.json` / Vuong2024 | Blocked at intake | 0 | Same schema incompatibility. |
| `002.json` / Russell2024 | Blocked at intake | 0 | `review_status=pending`; unresolved screening recovery correctly prevents action. |

All three schema-blocked records retain figure evidence rather than verified
table mappings. Extraction was never reached, so these are observed compatibility
failures, not measured figure-extraction failures. Resolving the enum mismatch
alone would not supply a complete table to the current table-only extractor.

## Hakki: automatic acceptance is scientifically wrong

The 752 candidate quantities all match their raw `copy` cells. Applying log10
**for evaluation only** matches all 752 corresponding reference quantities.
Keeping linear values can be scientifically valid if their units are correctly
reported; the reference's logarithmic representation is not mandatory.

The actual proposal is incorrect for other reasons:

- It labels the unchanged linear `copy` values as **Ct**. The paper describes
  conversion from Ct to genome copies, so the Ct mention does not establish that
  the selected `copy` column contains Ct values.
- It assigns **saliva** using a passage about a different study. The reference
  and current-study methods describe nose/throat samples.
- It reads **`days_since_peak`** but labels those values as relative to first
  positive PCR or symptom onset. OPKC uses `day`, a different raw time column.
  All 752 candidate time values differ from the reference, and the proposed
  anchor also contradicts the selected column's meaning.

The independent call used the same model and approved this proposal without
errors or warnings. These 752 rows must not be treated as a successful scientific
extraction or applied on the strength of that automated verdict.

## Other diagnoses

**Kissler:** 2,354 individual/time keys contain conflicting quantities. Including
`InfectionEvent` still leaves 2,075 conflicting individual/event/time keys. The
reference retains InfectionID, and raw RowID values are unique, but additional
source-backed sample/observation identity is needed. Adding InfectionID alone or
collapsing conflicting values cannot solve this. The schema must not invent
physical sample identities simply to make the rows fit.

**Jones:** screening selected `Culture_probability_data_wild_type_woelfel.csv`,
with 50 rows and fields such as `patient`, `sample_type`, `days_since_symptom` and
`log10_viral_load`. The ingestion script reads `jones2021.csv`, with 18,136 rows,
hashed individual IDs and dates requiring per-person onset/first-sample alignment.
The raw ID sets have no overlap. These are not directly comparable extraction
scopes; matching the paper DOI does not establish a matching cohort.

**Eales:** selected `Facciuolo4ce.csv` contains cow/udder measurements, while the
reference formatter combines Baker, Caserta and Halwe cohorts. Its screened
preprint version is unresolved relative to the reference. In the rejected plan,
Human is justified by a passage about human-to-human transmission risk and serum
by a general list of sample types. Neither describes the selected cow/milk data.

## Priorities exposed by the benchmark

1. **Bind scientific evidence to the selected dataset/cohort.** Global first-match
   quotations can describe background studies or a conversion's input units.
   Constraining output to those options forces incorrect choices. Permit an
   unresolved/manual outcome and discover supported source-specific choices.
2. **Check cross-field scientific consistency.** Quantity units, specimen and
   time anchor must agree with the selected column and current-study methods.
   Preserve measured values, but distinguish physical-unit compatibility from
   simple string equality with a reference representation.
3. **Strengthen verification independently.** A separate call to the same model
   did not detect Hakki's contradictions. Make this a negative regression case;
   retain human review and evaluate stronger or independent scientific review.
4. **Resolve identity requirements before bulk extraction.** Inspect repeated
   individual/event/time keys and request evidenced sample distinctions. Never
   fix conflicting observations with arbitrary IDs or silent aggregation.
5. **Align screening's emitted records and schema.** Specify the visual verification
   contract and supported version/migration before accepting those records. Then
   prefer available source tables or explicitly queue unsupported figure work.
6. **Track cohort, version and measurement coverage alongside DOI.** Resolve
   Jones/Eales source scope before asserting agreement with an ingestion script.

This evaluation made no production fixes. It exposes remaining generalization
failures rather than weakening validation or replacing source inputs with reference
tables to obtain passing results.

Evidence: [case results and model responses](results.json),
[quantitative comparisons](comparison.json), [reference counts](reference-summary.json),
[artifact reacquisition](acquisition.json), and [hash manifest](manifest.json).
Complete scripts, prompts, checkpoints, private candidate artifacts and pinned
reference inputs are under `/private/tmp/livingkb-de-benchmark/`.

Reference code:
[Kissler](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/kissler2023.py),
[Hakki](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/hakki2022.py),
[Jones](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/jones2021.py),
[Eales](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/eales2025.py),
[Wagstaffe](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/wagstaffe2024.py),
[Waickman](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/waickman2022.py),
[Vuong](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/vuong2024.py),
[Russell](https://github.com/OpenPKCommons/OPKC/blob/1bf152ff24919fa46ece7b9bbaf1978ad8a34484/code/ingest_studies/studies/russell2024.py).
