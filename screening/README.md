# Screening-first workflow

Start with a paper desk, prepare validated full text, then run the screening agents. Retrieval is
called as a tool/subgraph; it does not decide which desk entries may be screened.

```mermaid
flowchart LR
    desk[Label-free paper desk] --> prepare[Required paper-preparation tool]
    prepare --> valid{Valid handoff?}
    valid -->|yes| screen[Screening graph]
    valid -->|full text unavailable| pending[Awaiting human PDF]
    pending --> upload[Validate supplied PDF]
    upload --> valid
    screen -->|data-related prediction| acquire[Required data-acquisition subgraph]
    screen -->|other prediction| save[Save result]
    acquire --> save
```

The default desk has 134 OPKC DOI/title entries. Human statuses are stored separately in
`fixtures/opkc/human_labels.json`; neither the models nor the retrieval tools receive that file.
The desk snapshot includes seven `IDED` statuses and one `MA`: preserve them, but exclude them
from label accuracy because this screener has no corresponding output label. `DIGESTED` maps
to `DE` only in post-hoc evaluation.

## Run the desk workflow

From the repository root, install both stages in the same environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r retrieval/requirements.lock -r screening/requirements.txt

# Prepare Markdown, metadata and papers.json without any model calls.
python screening/run_desk.py --prepare-only

# Screen prepared papers; requires the local Ollama models in screening/config.py.
python screening/run_desk.py

# Evaluate derived predictions after the run, without supplying reference labels to agents.
python screening/run_desk.py --reference-labels screening/fixtures/opkc/human_labels.json
```

Use `--desk /path/to/desk.json` to provide a smaller or different desk. The input shape is
`{"papers":[{"doi":"10.1126/science.abi5273","title":"Optional title"}]}`.
Entries may also supply `"url"` with a supported publisher's HTTPS article HTML URL,
with or without a DOI. For example:

```json
{"papers":[{"url":"https://www.nature.com/articles/s41467-023-41941-z"}]}
```

URL-only entries require readable article DOI metadata (`citation_doi`, `dc.identifier`,
`dc.identifier.doi`, or `prism.doi`). A supplied DOI must agree with that metadata when present.
The URL is preserved as `publisher_url` in metadata and `papers.json`, separate from the
actual full-text `source_url`. Acquisition inspects it for supplementary files and dataset
repository links, including relative links. This adds link discovery, not HTML-to-Markdown
full-text conversion; existing XML/PDF conversion and validation still apply. Existing public-host,
redirect and download limits apply; unsupported publishers and blocked pages are reported.
Extra desk fields are ignored. Duplicate identifiers and malformed DOIs are rejected.
`--inbox`, `--output` and `--cache-dir` select storage locations. `--offline` requires cached
network responses; it still uses Ollama unless combined with `--prepare-only`.

Paper preparation resolves PMC/Europe PMC full text, preprint XML or open publisher PDFs using
existing converters and checks. PubMed metadata alone is not full text. Valid cached papers are
reused; altered content is revalidated. Failed preparation never becomes a screening rejection
and never publishes acquisition-only, low-fidelity text as a screening handoff.

Exhausted full-text retrieval is saved as `awaiting_full_text`, with `record: null`,
a human question and a JSON request under `<inbox>/full_text_requests/`. The CLI
reports the pending count. List the requests and submit the requested PDF with
the retrieval tool:

```sh
python retrieval/tool.py requests --inbox /path/to/inbox
python retrieval/tool.py submit-pdf --doi 10.1093/aje/kwm375 \
  --pdf /path/to/paper.pdf --provided-by 'Your name' --version published \
  --inbox /path/to/inbox --offline
python screening/run_desk.py --desk /path/to/desk.json --inbox /path/to/inbox \
  --output /path/to/existing-run --resume
```

`--resume` requires an existing run and the same ordered desk identifiers/URLs.
It preserves completed screening and pending scientific-review records, retries
unresolved preparation/screening entries, and can screen a previously prepare-only
run. Add `--prepare-only` to validate resumption without model calls. Human PDFs
must pass identity and content checks before screening; failed submissions stay
pending. Technical preparation failures remain separate from PDF requests.

The preparation inbox contains `papers.json`, `<paper_id>/paper.md` and
`<paper_id>/<paper_id>.meta.json`. Screening checks the content hash and metadata schema before
its first model call. Repository tooling uses real paper-linked acquisition and bounded CSV/TSV
or read-only XLSX previews; it does not fall back to simulated repository fixtures. XLS, RDS, PDF
and other acquired formats remain available for review, with an explicit unsupported-preview result.

The Locator may call acquisition while gathering evidence. After screening, predictions `DE`,
`DE-NEA`, `DME` and `DAI` require the data-acquisition subgraph. Its report remains separate from the scientific
prediction: a failed download does not automatically relabel the paper. Each paper has its own file/byte budget and data inbox.
The legacy `list_repo_files` tool returns acquired files across the paper's linked sources, with
that scope and per-file provenance stated explicitly.

Human review stays **pending** unless `--interactive` supplies a new human answer. Real desk
runs never use the synthetic demo's gold-answer curator. The default target is
`../KB/opkc/kb_index.csv`; `--kb-index` selects another versioned snapshot.
Explicit `--creation` enables **creation mode**:
KB lookup and the Librarian are skipped, DAI is disabled, and coverage is saved as
`not_assessed`, `kb_check=skipped`, `reason=no_kb_index_provided`. This does not assert
that observations are globally unique. Scientific eligibility, patient linkage,
source relevance, required fields and access evidence are still checked.

Providing an index enables **snapshot mode**. An invalid/unreadable supplied index
fails before preparation or model calls; it never falls back to creation mode.
A verified zero-row snapshot resolves coverage to `none` without requiring source
ancestry first. A no-match lookup in a nonempty snapshot does not prove it is empty.
Run configuration and the snapshot hash are saved in `run_configuration.json`;
resume requires that configuration to match. Historical runs without saved
configuration require a new output directory. KB results omit human screening statuses.

Each run saves `desk/runs/<run>/000.json` (repository root), subsequent per-entry files, and `summary.json`.
Each entry contains the preparation outcome, screening record, separate acquisition report and
errors. `pending_review` is distinct from `screened`; acquisition errors do not erase predictions.
The legacy demo's shared status index is not published by this new runner. Post-hoc evaluation
uses `label.derived`, so curator corrections cannot inflate accuracy; preparation and screening
failures remain in its end-to-end denominator.

See the [current workflow and limitations](../docs/screening-agent-workflow.md).

## Tests

Run the suites separately because the two existing stages use distinct top-level `core` packages:

```sh
.venv/bin/python -m pytest screening/tests -q
.venv/bin/python -m pytest retrieval/tests -q
```

The JSON subprocess boundary in `retrieval/tool.py` keeps those packages separate during actual
runs, too. It is a deterministic tool interface, not another model-driven agent.

## Synthetic demo

This demo screens papers for the Open Pathogen Kinetics Commons (OPKC) and records whether they contain useful individual-level pathogen kinetics data. It uses LangGraph to coordinate agents, with local Ollama models or scripted mock responses.

The first-demo goal is to exercise the complete screening process: gather evidence, check it, resolve disagreements, request review when needed, and save a decision. It includes five synthetic papers; downstream recruitment, revision, and publication workflows are not implemented yet.

## Screening process

1. **Route and plan.** The Router selects only the small or large model tier. Every paper then goes through the Planner and the full evidence-agent workflow; the Router supplies no screening facts or labels. `--router off` or `--no-tiers` in the demo skips tier selection and uses the configured fixed tier. The former confidence/vote shortcut modes are removed; old saved records remain readable.
2. **Gather evidence.** The Reader checks the study and data granularity, the Locator checks data existence and access, and the Librarian checks relationships to existing KB studies.
3. **Inspect, reconcile, and verify.** The harness inventories actual sources and previews them before verification. Source-study provenance and target-KB observation coverage are assessed separately. The Reader reconciles required fields against paper context and verified source headers. Code checks exact quotes and tool references, then applies label rules. Unsupported facts or missing fields trigger targeted retries, capped at two replans.
4. **Challenge.** The Critic reviews the label-deciding facts. Valid challenges return to their owners to defend or revise; invalid challenges remain unresolved for review.
5. **Decide review.** The gate accepts the screening decision automatically or asks the curator to review it. KB matches and unresolved issues require review. Auto-accepting an exclusion label accepts the exclusion decision.
6. **Save and hand off.** The final record is saved before its entry is updated in the shared paper-status index.

```mermaid
flowchart TD
    START([START]) --> router{router}
    router -- model tier only --> planner[planner]

    subgraph evidence[Evidence agents — selected agents run in parallel]
        reader[reader]
        locator[locator]
        librarian[librarian]
    end

    planner --> reader
    planner --> locator
    planner --> librarian
    reader -- extract --> inspect_data[inspect actual data sources]
    locator -- extract --> inspect_data
    librarian -- extract --> inspect_data
    inspect_data --> resolve_provenance[Trace sources and assess KB coverage]
    resolve_provenance --> reconcile_fields[Reader: reconcile required fields]
    reconcile_fields --> review_sources[Reader and Critic: source relevance]
    review_sources --> refresh_provenance[Refresh changed provenance or coverage]
    refresh_provenance --> verifier[verifier]

    verifier -- retry unsupported facts or missing fields --> planner
    verifier -- initial fact review --> critic[critic]
    critic -- challenge Reader --> reader
    critic -- challenge Locator --> locator
    critic -- challenge Librarian --> librarian
    reader -. defend .-> critic
    locator -. defend .-> critic
    librarian -. defend .-> critic
    critic -- review finished --> resolve_provenance

    verifier -- review complete or retries exhausted --> gate{gate}
    gate -- auto-accept --> finalize[finalize]
    gate -- review required --> curator[curator — interrupt and resume]
    curator --> finalize
    finalize --> END([END])
```

`finalize` builds the record. After the graph ends, `run_demo.py` saves it and updates the shared status index.

Labels are `DE`, `DE-NEA`, `DME`, `DAI`, `NA`, and `MO`. New records use
schema version 1.7; historical 1.0–1.6 records remain readable without relabeling.
`DME*` is retired. The rules live in [core/rules.py](core/rules.py).

| Label | Policy |
| --- | --- |
| DE | Scientifically eligible data are public; parsing tables/spreadsheets or digitizing figures does not downgrade access. |
| DE-NEA | Eligible data definitely exist; contacting authors/data holder is needed because no public route is established. |
| DME | Eligibility, existence, required fields, or deciding evidence remains uncertain; always curator review. |
| NA | Evidence confirms exclusion: outside domain, aggregate/single-timepoint only, or no usable data. |
| MO | Modeling only, including fitting models to published data. Secondary empirical analysis alone does not establish MO. |
| DAI | Relevant observations verified as already included, with source/KB scope evidence and independent Critic confirmation; curator review required. |

`reuses_others` is data-origin information, not an automatic MO or DME rule.
Empirical reused observations can proceed to DE/DE-NEA when scientific eligibility,
fields, target-KB coverage and access are established. `kb_relation` describes a
candidate relationship; it never establishes DAI by itself.

The shared [OPKC field contract](../KB/opkc/schema.json) defines each field,
alias candidates, allowed derivations, evidence requirements and counterexamples.
Reader, Locator and Critic use this guidance. Vocabulary tool results cannot be
cited as observational evidence. `Code`/`Ind` can identify individuals when linked
to samples; a `DOI` table column meaning day of illness cannot establish the
publication DOI. Accepted field mappings retain literal evidence, actual source
columns and the vocabulary version/hash.

After inspection, `resolve_provenance` traces at most four relevant original-study
DOIs/dataset identifiers. The model selects source keys and bounded evidence IDs;
the harness attaches exact source quotations and tool references. The Critic checks
whether the selected evidence actually supports source relationships, origin and
additional/no-additional observations. A real quote about assay development is
not sufficient evidence of no new observations. Conflicts with the Reader origin
fact are surfaced for semantic review. Rejected candidates retain specific
identifier/evidence/artifact/semantic reasons.

Context retrieval follows author/year, bracketed, parenthesized, inline and
superscript numeric citations around data-origin passages. Current-publication
metadata is a source candidate for primary observations; an earlier cohort or
assay citation alone does not establish reuse. The harness looks up current/source identifiers and cohort names
against one target snapshot, then Librarian and Critic compare specific observation
scopes. A second cached check after reconciliation/source review refreshes coverage
if deciding facts, verified sources or the snapshot changed.

`data_coverage` records `all`, `partial`, `none` or `unknown`, snapshot SHA256,
actual KB record IDs, source/KB quotes and lookup tool IDs. Complete coverage
requires every source covered and evidence of no additional observations. Partial
overlap requires distinguishable additional observations; public extraction
handoffs exclude fully included sources and retain the remaining observation
scope. Related-but-distinct observations can have no coverage only with supported
non-overlap comparisons. Missing scope metadata or unavailable/changed/truncated
snapshots remain unresolved rather than becoming DAI or a no-match claim in
snapshot mode. Creation mode never performs this duplicate assessment. Descriptive
provenance warnings alone do not escalate a creation-mode paper: consequential
measurement relevance and individual linkage remain enforced by source/access
verification. An invalid descriptive model response is retained as a warning;
a terminal inference-backend failure still stops execution.

Use `--kb-index /absolute/path/to/target_snapshot.csv`. The CSV must have `study_id`
and `doi`; optional `source_doi`, `dataset_id`, `cohort`, `title` and `data_scope`
permit richer matching. `data_scope` must describe actual included observations,
not the paper's screening label. DOI-only legacy rows are candidates, not proof of
complete inclusion. Do not construct this input from benchmark reference labels.
New records keep four checks under `check_results`: `opkc_compatibility`,
`screening_eligibility`, `database_coverage` and `access_policy`.

Schema 1.6 separates `proposed_label`, nullable `final_label`, `review_status`
(`pending`, `resolved`, `not_required`) and structured `review_reasons` with codes,
deciding facts and details. A supported proposed DE can still have pending visual
review; a decision with insufficient evidence has no forced proposed label.
`label.status`/`label.derived` retain the legacy DME view for existing consumers;
new consumers should use the separate decision/review fields. Accepting DME does
not create a finalized scientific label. Unsupported nondeciding access facts do
not escalate an otherwise supported NA/MO exclusion.

Confidence remains a diagnostic heuristic, explicitly `calibrated=false` and
`used_for_review=false`. No numerical confidence threshold was introduced without
calibration. Missing deciding evidence, consequential disagreement and visual
confirmation still trigger review. Source/study labels such as `original_study`
are rejected as individual identifiers.

The harness always runs `inspect_data` before the first verification, even when
Locator makes no inspection calls. `list_data_sources` inventories acquired files
and named paper tables/figures. Up to six previews are inspected, including up to
three actual worksheets per workbook; duplicate source hashes are skipped. A
bounded mapping call selects real source IDs and exact column names, with at most
two mapping attempts per inspection pass. The harness invokes `verify_data_access`;
the model cannot introduce a filename, URL, or worksheet through this mapping.
Retries can inspect up to four additional previews across the paper (two per
retry), prioritizing unvisited relevant worksheets and files. Inconclusive
longitudinal samples can use another 11-row window with the original header;
row offsets are capped at 500. Visited source/sheet/window identities are retained. Inventory statuses record unsupported, inaccessible, uncertain,
duplicate and budget-limited sources rather than implying exhaustive coverage.

The Reader then receives verified previews plus literal paper snippets and
reconsiders all nine OPKC essential fields. Each supported field must carry an
exact quote from the paper or a successful logged tool result in
`necessary_evidence`. Headers can establish units/IDs; clinical time anchors,
species and relevance still need interpretation. Rejected evidence leaves the
field missing. Scientific exclusions without verified previews skip reconciliation.
Missing fields trigger Reader retries even when no fact is otherwise unsupported.
Targeted context searches prioritize Methods, assay, supplement and data sections
for missing fields and inspect later keyword hits. After Critic review, fields
are reconciled again without silently reversing the defended scientific facts.
Newly exposed gaps can use remaining retries; each new extraction cycle resets
Critic state and scopes defenses to that cycle. The existing two-replan cap stays
in place. Recovery also stops when no new previews or paper-context hits are found.
Remaining gaps are named in the curator question. No field is promoted by a
header regex alone. Records retain `inspection` and `reconciliation` audits.

`verify_data_access` establishes **structure only**, not scientific relevance.
The mandatory `review_sources` step asks the Reader and the independent-family
Critic to assess each exact source, selected measurement and time/individual
linkage, including units and assay. Both select harness-supplied evidence IDs for all four dimensions. The harness
attaches exact quotes and original references; models cannot create new citation
text or redirect paper evidence to a spreadsheet call. Measurement evidence must
identify that source and selected column. Unknown evidence IDs fail validation.
Explicit milk colour/consistency, CMT and milk-weight fields are rejected as
pathogen-load proxies even if the models agree. Other ambiguous quantities still
require scientific interpretation; model agreement is not external adjudication.
Only sources with supported relevance enter public-data extraction handoffs.
Rejected or unsupported interpretations remain visible in `source_reviews`.

Duplicate structural calls share a review. There are at most twelve source-review
attempts per paper, in batches of up to three, using the existing model tiers.
Uncertain interpretations may retry with field-specific quote errors on the next
replan; exhausted or missing reviews cannot establish public relevant access.

Public access requires both structural evidence and supported source review. For
CSV/TSV/XLSX it maps exact individual-ID, time and measurement columns and checks
a bounded preview for repeated measurements. XLSX previews support a named sheet.
In-paper Markdown tables are scoped to their named caption. A file listing alone
cannot verify public relevant data. Verified public sources contradicting an
on-request claim trigger replanning; unresolved deciding evidence becomes DME.
Missing fields become DME, never an access downgrade to DE-NEA.

New records use the exact essential column names from the
[OPKC data standard](https://openpkcommons.org/charts/data_standard/) and
[ingestion schema](https://github.com/OpenPKCommons/OPKC/blob/main/code/ingest_studies/schema.py):

| Screening field | Meaning |
| --- | --- |
| `Pathogen` | Specific pathogen measured. |
| `TimeDays` | Sample time in days relative to a documented event; supported conversion is allowed. |
| `Biomarker` | What is measured, separate from the value. |
| `BiomarkerQuantity` | Value of that biomarker linked to individual and time. |
| `AssayType` | Assay used for that measurement. |
| `Units` | Units or scale, including Ct. |
| `DOI` | Source publication DOI. |
| `IndivID` | Individual identity or a supported identity-assignment plan. |
| `IndivSpecies` | Species, assessed separately from identity. |

Each status is `present`, `derivable` or `missing`. Only `IndivID` may also be
`assignable`: the paper must reliably distinguish individuals, and
`identifier_assignments.IndivID` must give an evidence-backed plan. Row order or
pooled samples cannot establish individual linkage. Ingestion assigns the final
IDs; screening does not fabricate them. `StudyID` is encouraged, not essential,
and may have an optional separate assignment plan. It never substitutes for DOI.
Metadata may be supported by paper text rather than raw-file columns.

`check_results` records three separate assessments:

- `opkc_compatibility`: essential-field readiness, missing fields and assignable
  IDs, at screening-evidence scope. This is not validation of an extracted OPKC
  measurement table.
- `screening_eligibility`: the existing scientific/KB inclusion rules, with
  unsupported scientific facts reported as uncertain. A compatible table may
  still be ineligible for this workflow's pathogen-kinetics scope.
- `access_policy`: public-access verification, contact basis and unresolved
  access evidence. An eligible, compatible dataset may still require contact.

The label policy composes these checks: MO remains modeling only; uncertainty
remains DME with curator review; eligible public data can be DE even when
extraction is needed. Non-pathogen biomarkers are represented in the field
contract without automatically broadening this workflow's inclusion policy.
Version 1.3 rejects legacy combined field names in new records; old records are
read without guessing species or biomarker identity from their combined statuses.

`data_access.sources` carries location, source hash/local path when available,
column mapping, recommended extraction method, method status and evidence call ID
for the next extraction agent. A figure caption verifies its paper location only:
`method_status=suggested`, `verification_scope=caption_only`, with human visual
confirmation requested. It does not pretend to inspect pixels, axes or points.
Public figures can remain DE when eligibility is established, with the visual
method review pending. CSV/XLSX/table previews use `preview_verified`; this does
not establish complete extraction or independently validate every scientific field.
Wide tables, formats without previews and inconclusive samples remain unverified.

Contact tasks distinguish an explicit author statement from
`no_public_route_established`; the latter does not claim authors promised access.
New records contain `human_tasks`, and desk runs write checkable `human_tasks.md`
for contact/review work, retaining checked items on resume. The existing full-text
PDF collection checklist remains separate. No author messages are sent automatically.
 The complete execution graph is in [screener_graph.py](screener_graph.py).

## Inputs and outputs

The demo reads paper text and metadata from `fixtures/`, along with simulated repository results and a read-only study KB index.

Each run produces:

- **`outputs/<paper>.json`:** the screening label, supporting facts and evidence, review decision, and execution trace. The format is defined by [the Screening Record schema](schemas/screening_record.schema.json).
- **`outputs/paper_status_index.json`:** the latest screening status and a link to each saved record, for other workflows to read. This is separate from the study KB: screening does not mean ingestion or publication.

The shared index supports sequential writers. Concurrent workflows would need locking or a database.

## Run the demo

From the LivingKB repository root:

```sh
cd screening
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

python run_demo.py --mode mock --verbose
python -m pytest -q
```

For a real-model run, start Ollama and pull the small-tier models:

```sh
ollama pull granite4.1:3b
ollama pull qwen3:4b
ollama pull gpt-oss:20b
ollama pull gemma4:12b
python run_demo.py --mode ollama --no-tiers --verbose
```

Use `--paper p2` to run one paper and `--interactive` to answer curator questions yourself. Model settings are in [config.py](config.py). `evaluate.py` compares tier selection with fixed large models; both use the full path.

### Hybrid Ollama and NVIDIA screening

Screening automatically loads `.env` from the **LivingKB repository root**,
regardless of the directory you launch it from. Exported environment variables
take precedence. Copy `.env.example` to `.env` if the local file does not exist,
then set `NVIDIA_API_KEY` in `.env`. The file is ignored by Git. Local Ollama
needs no key; `OLLAMA_HOST` optionally selects its server address.

Hybrid mode is opt-in; the default demo remains mock and the default desk remains
Ollama. The model assignments in both hybrid tiers are:

| Role | Provider | Model |
| --- | --- | --- |
| Reader, including source review and reconciliation | NVIDIA | `z-ai/glm-5.3-flash` |
| Critic, including source review and provenance | Ollama | `gpt-oss:20b` |
| Router, Planner, Librarian, Locator | Ollama | Existing tier-specific models in `config.py` |

Install into the repository's `.venv` and run from the repository root:

```sh
uv pip install --python .venv/bin/python -r screening/requirements.txt

# Small-tier local models used in hybrid mode:
ollama pull granite4.1:3b
ollama pull qwen3:4b
ollama pull gpt-oss:20b

.venv/bin/python screening/run_demo.py --mode hybrid --paper p1 --no-tiers --interactive

# Real desk; requires qwen3:8b too when the Router chooses the large tier:
ollama pull qwen3:8b
.venv/bin/python screening/run_desk.py --mode hybrid --desk screening/fixtures/opkc/desk.json
```

Start the Ollama server before these runs. Hybrid mode sends Reader
prompts and evidence to NVIDIA. `--offline` on the desk restricts acquisition
to cached responses; NVIDIA inference still requires internet. `--prepare-only`
does not instantiate inference clients or require an NVIDIA key.

The NVIDIA adapter uses the hosted chat endpoint documented for
[GLM](https://build.nvidia.com/z-ai/glm-5-3-flash/build). It requests constrained
JSON actions and validates each response against the harness schema. Tool
execution stays in the existing local harness. The schema and evidence/review
gates still apply. All Critic stages use local `gpt-oss:20b`; hybrid screening
does not call DeepSeek. Local Critic calls use `critic_num_ctx=65536` because
they include the full paper and evidence. The prior 16384 setting truncated a
real 31,204-token review and produced an empty final answer; the identical request
succeeded with the larger context. Other local roles retain `num_ctx=16384`.

NVIDIA requests share one process-wide gate, spaced at least two seconds apart.
Rate limits and temporary service failures receive bounded
backoff; a completion has at most three attempts. This pacing does not guarantee
account quota availability and does not coordinate other running processes.
Calls (including failed attempts), tokens and time are tallied without saving
the API key. GLM uses `glm_reasoning_effort='low'` by default; the initial full-paper
pilot with unspecified effort failed during extraction after repeated API attempts.
Higher effort can be selected in `config.py` but needs a fresh reliability evaluation.
`nvidia_max_tokens` in `config.py` defaults to 8192 to allow reasoning;
truncated responses can retry with twice that limit. Local Ollama token limits
and the harness's tool/replan limits are unchanged. The Reader and Critic models
stay fixed across hybrid tiers; the other local roles use their tier-specific models.

## Demo limits

Mock responses test workflow paths, not model accuracy. Real models can misinterpret evidence, and the verifier checks citation validity rather than proving every interpretation.

Without `--interactive`, curator questions are answered automatically using the expected fixture label. These decisions are marked `demo_auto_curator` in the shared index. Use `label.derived` to assess the agents before curator correction; `label.status` is the final recorded decision.

### Local model memory and service failures

Local Ollama calls are serialized within the screening process and use
`keep_alive=0`, unloading each model after its response. This avoids retaining
several model/context caches between owner calls, at the cost of reload latency.
It does not constrain other processes using Ollama or other local applications.
Models, prompt/schema inputs and token budgets are unchanged.

An empty response without completion metadata or an Ollama service error gets
one explicit model unload and bounded retry. Only an explicit unsupported
thinking-option error uses the compatibility fallback. If backend recovery fails,
the client is quarantined and the desk saves the failed entry plus completed
records, then stops before attempting more papers. A stopped summary can contain
fewer rows than the desk; check its final error before resuming. Normal malformed
JSON retains the existing bounded retry and truncation handling.

Required-field reconciliation selects field-specific evidence IDs and attaches
original source quotes/references in the harness. This reduces citation-format
failures; source relevance and identity linkage still require verification.
New records expose `verification_resolution.route`: `resolved`,
`recovery_needed`, or `human_review`. Technical-only gaps remain unfinalized,
bypass the curator interrupt, and appear as desk status `pending_recovery` with
queued work in `recovery_tasks.md`. Conflicts/KB-review cases remain in
`human_tasks.md`; mixed cases may also have recovery tasks. This queue does not
execute recovery. Resume preserves pending recovery records. Use `final_label`
and resolution status for reporting; legacy `label.status` is compatibility data.

Critic/verifier recovery now uses the existing Planner and evidence owners.
Unresolved Critic facts join missing-field/unsupported-fact requests, with exact
reasons and relevant tools. Attempts share the existing two-replan and inspection
budgets. Successful tool-content signatures stop retries without new evidence;
new call IDs and failed calls do not count as progress. Outstanding disputes
remain pending until a fresh Critic review resolves them. Records include
`recovery.attempts` and `recovery.stop_reason`. The post-screening queue remains
a handoff; there is no separate recovery worker or automated figure viewer.


### Central target KB

The desk runner now defaults to `../KB/opkc/kb_index.csv`, derived from the central
working CSV and refreshed when its content hash changes. Use `--creation` to
explicitly skip KB coverage checks; use `--kb-index PATH` for another declared
snapshot. These options are mutually exclusive. When resuming a historical
creation-mode run, include `--creation` to retain its saved configuration.
The field contract is `../KB/opkc/schema.json`. Regression demos continue to use
their own synthetic fixture indexes.


### Portable action handoff

Desk outputs now include a `handoff` manifest and an `evidence/` directory with the
hashed full paper and selected verified artifacts. Copy both together. Export
preserves screening identity and uses relative paths; unavailable source bytes
are recorded as unresolved tasks. This retains source material without asking
screening to extract every observation. Action performs complete table extraction,
row validation and human-reviewed application separately. Existing ready records
can be exported using [action's export command](../action/README.md#source-backed-table-ingestion)
with their original prepared inbox and acquired files; no new model run is required.

Record version 1.7 separates literature eligibility from extraction readiness.
Existing Reader/Critic source reviews retain a shared source/cohort interpretation
contract, using `KB/opkc/interpretation.py`: publication lineage, evidence ownership,
specimen, assay, raw units/scale and time basis. Agreement compares meaning rather
than quote wording; disagreements and unknowns become targeted mapping tasks.
Duplicate artifact mappings share a review. Reviews run one source per model
response to keep the expanded interpretation within the output budget.

`visually_verified` describes a retained verified figure inspection only; it does
not mean numerical rows were extracted. Such sources have `needs_digitization`
readiness and queue work for action. Existing DE labels remain eligibility decisions.
