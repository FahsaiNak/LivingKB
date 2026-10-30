# Full OPKC screening baseline — 2026-10-30

The real-model run attempted all **134 OPKC desk entries** and finished in **100.7 minutes**.
It produced **37 screening records**, of which **36 pass the Screening Record schema**.
The baseline exposes substantial preparation and model-output reliability gaps; completion
of the benchmark does not mean the screening workflow passed its scientific evaluation.

## Outcomes

| Outcome | Papers |
| --- | ---: |
| Automatically screened records | 30 |
| Records pending human review | 7 |
| Paper preparation failed; no scientific label assigned | 79 |
| Screening failed after preparation | 18 |
| Total attempted | 134 |

Of the 55 prepared papers, 37 produced records and 18 failed in the model stage.
One of the seven pending-review records violates the output schema. Thus 36/134 entries
(26.9%) produced schema-valid records, including six still pending human review.
All curator answers remained null; no human reference decision was used to finalize a record.
All produced-record content hashes were rechecked against saved Markdown.

## Agreement with mapped OPKC statuses

Reference labels were read only after predictions were saved. The existing mapping was
preserved: `DIGESTED → DE`; seven `IDED` entries and one `MA` entry remain unmapped.
This measures agreement with mapped human workflow statuses, not independent validation
of scientific correctness or equivalence of the underlying taxonomies.

| Measure | Matches / denominator | Agreement |
| --- | ---: | ---: |
| Existing runner score among comparable produced records | 13 / 34 | 38.2% |
| Existing runner score across every mapped target | 13 / 126 | 10.3% |
| Comparable **schema-valid** records | 12 / 33 | 36.4% |
| **Schema-valid** matches across every mapped target | 12 / 126 | 9.5% |

The existing runner scores the label of a schema-invalid record as a match. The additional
schema-valid scores above exclude that record from valid predictions and retain the full
126-target denominator for end-to-end coverage. They do not change any prediction, label
mapping, or baseline score. Three produced predictions have unmapped `IDED` references.
Pending-review records are evaluated by their derived predictions, not treated as finalized
human decisions.

The largest observed confusion was eight mapped `DE` references predicted as `DE-NEA`.
The compact JSON contains the full confusion counts and every produced prediction.
The `DIGESTED → DE` assumption should be considered when reviewing these disagreements;
original source-data readiness and a completed human digestion workflow can differ.

## Failures and limitations

**Preparation:** 25 papers had no supported open-full-text route identified. Another 54
exhausted their available routes. That latter message can cover fetch/conversion failures
as well as validation failures; it does not prove that published full text is unavailable.
Among failed-preparation papers, 45 had an explicit route fetch/conversion error, 19 had
caption-preservation errors, 17 had abstract-fidelity errors, and seven rejected an incorrect
paper version. These groups overlap. The checks were not relaxed for this benchmark.

**Model output:** nine papers failed on truncated JSON and nine on empty model responses.
Seventeen paper failures occurred in the Router and one in the Reader. There were 19 failed
high-level model invocations because the Reader and Locator both failed on one paper.
Empty responses lacked completion/token metadata; the run does not establish their cause.
The existing retry behavior was retained, including a 4096-token response budget after
an initial length-limited response where applicable.

**Output contract:** DOI `10.21203/rs.3.rs-6900680/v1` produced a pending-review `DME` record
with an empty `facts.granularity.evidence` list where non-empty evidence is required.
Its label matches the mapped reference but it is not a schema-valid handoff.

**Tools:** 95 screening-tool invocations returned errors. These include 43 unsuccessful
paper searches, so the total is not a count of harness defects. Other examples include
seven unsupported table previews, source-authorization mismatches, missing section names,
and four `peek_table` calls missing the required `file` argument.

## Usage

| Measurement | Count |
| --- | ---: |
| High-level model invocations | 984 |
| Recorded Ollama responses, including retries and empty responses | 1,005 |
| Recorded prompt tokens | 1,966,881 |
| Recorded output tokens | 203,506 |
| Reader/Locator/Librarian screening-tool invocations | 482 |
| Paper-preparation tool invocations | 134 |
| Mandatory acquisition graph steps | 19 |

These are different boundaries: screening-tool calls include inexpensive local reads and
failed calls. Acquisition graph steps may reuse data already acquired by the Locator.
Underlying HTTP requests and internal acquisition functions are not counted as screening
tools. Of the 19 mandatory acquisition steps, three reported `acquired`, fourteen `partial`,
and two `resource_limited`. An `acquired` status describes discovered-candidate downloads,
not independently verified empirical completeness. Model-response totals are not a count of every rejected HTTP attempt; empty responses
with missing token metadata contribute zero to the recorded token totals.

| Model | Recorded responses |
| --- | ---: |
| granite4.1:3b | 322 |
| qwen3:4b | 141 |
| gemma4:12b | 279 |
| qwen3:8b | 230 |
| gpt-oss:20b | 33 |

All 37 produced records ended on the full evidence path: 11 used the small tier and 26 the
large tier. These are counts among completed records; the JSON/event logs also retain
usage for failed papers. Model digests are included in the compact results.

## Provenance and reproduction

- Baseline code: `2ea68e9`, branch `feature/retrieval-langgraph`.
- Configuration: unchanged defaults in `screening/config.py`; captured config, prompt,
  rules, desk, and schema hashes still match the files after the run.
- Models: real Ollama models; no mock responses used in the benchmark.
- Inputs: the 134-entry label-free desk; 55 validated paper handoffs seeded from the earlier
  live acquisition results. Remaining preparation attempts used the same live-response
  cache and could fetch uncached public sources online.
- KB: empty for screening, to avoid benchmark papers matching themselves in OPKC.
- Curator: noninteractive; review decisions stay pending rather than copying human labels.
- Preflight: all 65 screening unit tests passed. No implementation, prompt, model setting,
  validation rule, or reference-label mapping was changed during this run.

Local evidence is retained under ignored `screening/outputs/opkc-full-20261030/`:

- `run/summary.json` and numbered JSON files: all 134 outcomes and full records.
- `run/evaluation.json`: the unchanged runner's post-hoc score.
- `events.jsonl` and `console.log`: observed model/tool events, including failed papers.
- `evaluation-detailed.json`: post-hoc record/schema checks and usage aggregation.
- `model-versions.json`, `run-provenance.json`, `observed_run.py`, and `analyze.py`:
  model digests, hashes, the observation wrapper and the post-hoc analysis helper.

The observation wrapper logged calls around the existing production runner; it did not
change model arguments, prompts, responses, or tool behavior. The source summary SHA-256
is `ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.

A comparable new run can reuse the validated inbox/cache with a **new output directory**:

```sh
.venv/bin/python screening/run_desk.py \
  --desk screening/fixtures/opkc/desk.json \
  --inbox screening/outputs/opkc-full-20261030/inbox \
  --output /tmp/opkc-screening-new-run \
  --cache-dir retrieval/outputs/live-opkc-20261030/corpus-http-cache \
  --reference-labels screening/fixtures/opkc/human_labels.json
```

The compact committed evidence is
[2026-10-30-full-opkc-screening.summary.json](2026-10-30-full-opkc-screening.summary.json).
Large records, downloaded data, caches and logs remain local.

## Next work indicated by this baseline

1. Address Router truncation and empty-response handling before increasing model complexity.
2. Investigate failed source/conversion routes while preserving the full-text quality checks.
3. Enforce schema validation at the record boundary, including pending-review records.
4. Review `DE` versus `DE-NEA` disagreements and table-tool evidence against original sources
   and the intended human-status mapping. Do not silently merge labels to improve the score.

These are follow-up findings; no benchmark outcomes were repaired or rerun in this report.
