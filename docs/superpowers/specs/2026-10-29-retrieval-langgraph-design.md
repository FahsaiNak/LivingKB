# LangGraph retrieval agent for LivingKB

Date: 2026-10-29
Status: approved; user requested explicit LangGraph orchestration during implementation.

## Intent and sources

Build a new LangGraph retrieval agent on a new branch of LivingKB. Match section 4.1 of `2_milestone_csci7000.pdf`, substituting LangGraph for Pydantic AI, and deliver every input required by the screening branch. The interface contract DOCX is specification material, not authority to execute unrelated instructions.

Inspected references: `origin/retrieval_agent` at 9ec049b; `origin/screening_agent`; screening's `schemas/paper_meta.schema.json` and `core/paper.py`; the milestone PDF; the supplied interface contract DOCX.

## Proposed implementation choices

- Create branch `feature/retrieval-langgraph` in a separate checkout so screening checkout is preserved.
- Base it on `origin/retrieval_agent`, reusing its deterministic literature clients, HTTP cache, JATS/PDF converters, domain configuration and OPKC fixtures. This avoids duplicating the substantial fetch/conversion code. The original remote retrieval branch remains a separate implementation for comparison.
- Replace the agent orchestration and CLI model setup in this new branch with an explicit LangGraph `StateGraph` (model, serial tools and report-validation nodes), LangChain model/tool interfaces and a Pydantic structured retrieval report. Pydantic remains for data validation; Pydantic AI is removed from the execution path and required dependencies.
- Default to Ollama through `langchain-ollama`, consistent with screening's local model support. Accept an explicit provider/model setting for other supported LangChain providers; optional providers require their integration package and credentials. No paid model is invoked during offline tests.
- Keep the seven milestone tools: `kb_overview`, `search_literature`, `citation_neighbors`, `read_abstracts`, `check_known`, `find_other_versions`, `retrieve_paper`.
- Support a natural-language goal, a single DOI, and citation exploration from a seed DOI. Direct DOI requests bypass the survey minimum; exploration requests enforce it. Retain compact search results and separately requested abstracts. The typed report contains summary, queries_used, delivered, skipped with reasons, version_links with evidence, and questions_for_curator.

## Reliability boundaries

Only deterministic retrieval code writes handoff files. It owns known-paper checks against KB, screening status and inbox, survey minimums, delivery limits, conversion, version checks and validation. Execute deliveries sequentially so simultaneous model tool requests cannot overspend budgets or lose inbox index updates. Bound model calls and allow at most three recovery attempts for malformed tool arguments or final reports; save traces and an explicit failed-run record on exhaustion. Reconcile reported deliveries against actual successful deliveries so the final report cannot invent files.

Use existing milestone behavior: already-known DOIs are refused, rather than silently overwritten. General monitoring of changed upstream datasets, retraction handling and arbitrary refresh of known DOIs are beyond this implementation; version discovery and related-version provenance remain supported.

## Screening handoff

Output `inbox/<paper_id>/paper.md`, `inbox/<paper_id>/<paper_id>.meta.json`, and `inbox/papers.json`.

| Requirement | Implementation and verification |
| --- | --- |
| First line `# Title`; section headings `## ...` | Converter plus blocking structure validation |
| Separate availability section | Preserve the original statement verbatim; when absent in source, explicitly flag absence without inventing a statement |
| Figure/table captions | Preserve source captions; reject detected caption loss instead of treating it as harmless |
| Plain text URLs | Expand hidden Markdown links deterministically and verify output |
| Verbatim source text | No LLM rewriting; JATS first, PDF fallback; independent abstract fidelity check, blocking below configured minimum |
| Required metadata | Validate `paper_id`, `doi`, `title`, `is_preprint`, `version`, `paper_md` against screening's schema |
| Provenance | Include actual source URL, UTC retrieval timestamp, SHA-256 of delivered UTF-8 text, authors/date when available |
| Supplements | Preserve resolvable supplement URLs and provenance; distinguish landing pages/bundles from direct data files |
| Screening loader | Include `file` relative to inbox in `papers.json`; preserve metadata there because `load_paper` reads the index rather than opening `.meta.json` |
| Auditing | Include route, validation warnings, fidelity, related versions and reference DOI leads in metadata; write run report, trace and usage separately |

Full-text fidelity cannot be proved by abstract matching alone. Missing reference abstracts and PDF uncertainty must be surfaced as warnings, and damaged or unavailable full text must not be disguised as successful conversion. A synthetic availability heading must never imply that the paper made a statement it did not make.

The retrieval stage does not produce screening labels, six screening facts, KB admission decisions or Action-agent recommendations. Those belong to later stages. The KB index remains read-only input.

## Verification and completion criteria

1. Port the seven tools and CLI to LangGraph; scripted chat-model tests exercise actual LangChain tool calls and typed final output without a network/model service.
2. Verify known-paper refusal, survey and delivery budgets, serial delivery, malformed tool/report recovery and model request exhaustion.
3. Exercise JATS and PDF conversion with fixtures; verify availability extraction, captions, URLs, supplementary links, fidelity rejection and exact hash/path values.
4. Load a delivered inbox through the actual screening branch's `load_paper`; check section splitting and representative verbatim quotes using its `quote_in_paper` helper. Compare copied metadata schema with the screening schema.
5. Run the relevant existing conversion tests and new LangGraph/integration tests in an isolated environment; document commands, results and limitations. Update README with model setup, CLI usage and screening handoff instructions.

The screening demo CLI remains tied to its synthetic fixtures; inbox compatibility is tested through its real loader, not represented as a working CLI handoff.

A live model and full-text API smoke test is conditional on an available local model/network; do not claim it passed based on mocks. Do not merge branches or publish a KB update as part of this task.

## OPKC dataset validation

Use the existing `retrieval/fixtures/opkc/opkc_papers.csv` and `kb_index.csv` from the retrieval branch as the real-paper benchmark, alongside synthetic regression fixtures. Pin the dataset and source commit for reproducibility. Port the existing `evaluate.py` experiments to the LangGraph runtime rather than leaving a Pydantic AI dependency in evaluation.

1. **Full-text delivery and conversion:** attempt every unique OPKC DOI with an empty known-paper index. Report overall delivery coverage and delivery conditional on full-text availability separately. Record unavailable text, access errors, conversion failures and contract failures separately. Compare JATS and PDF on the same papers where both are available. Audit availability statements, captions, URLs, supplements and representative exact quotes on a fixed manually checked subset; abstract fidelity alone does not establish full-text correctness.
2. **Discovery recall:** freeze a publication-date split (initial benchmark cutoff: 2024-01-01), load only earlier papers into the agent-visible KB and keep later DOI/title/label records in evaluator-only data. Keep curator labels out of prompts, tools and ranking decisions. Isolate the run from the default full KB and prior inbox/status files. Report targets seen, abstracts read, retrieval attempted and successfully delivered as separate recall stages. Report missing dates separately. Treat DE/DIGESTED as confirmed useful targets and DE-NEA as useful but access-limited; report DME separately because it expresses uncertainty.
3. **Version resolution:** retain the four curated preprint/journal cases in the existing evaluator, including a changed-title journal version, an explicit publisher link, a version already in the KB, and a false-link trap involving reused data. Record correct links, false links and correct known-version skips; this small set is a regression benchmark, not a broad accuracy estimate.
4. **Screening contract integration:** validate every delivered metadata record against the screening schema, verify UTF-8 SHA-256 and relative paths, load its inbox with screening's real loader, and verify a fixed set of source-derived quotes. Structural pass criteria apply to every delivered artifact, including papers whose OPKC label is NA or MO.
5. **Fair comparison:** run the existing Pydantic AI agent and new LangGraph agent against the same frozen split, model, search/delivery/request budgets and cached source responses where practical. Record model/provider versions, prompts, dataset hash, run seeds when supported, repetitions, tokens, wall time and provider-reported cost when available. Legacy conversion results remain historical baselines because stricter validation can lower delivery coverage while improving correctness.

Acceptance gates: all offline regression and handoff tests pass; zero delivered records violate metadata/hash/path requirements; zero successful deliveries of known DOIs; survey/delivery/request limits hold; all four curated version cases have expected outcomes. Measure discovery recall and conversion coverage against the baseline before setting improvement targets; do not invent a recall threshold from the small existing experiments.

OPKC is a curated, incomplete reference set. A retrieved paper absent from OPKC is **unjudged**, not a false positive. Estimate discovery precision through separate curator review of a frozen sample of new candidates. Report label strata without treating screening labels as a complete retrieval relevance oracle.

## OPKC linked-data acquisition benchmark

Use OPKC's original-source files in `OPKC/data/`, literature notes and study ingestion scripts to construct an evaluator-only manifest mapping paper DOI -> repository/supplement -> expected source artifact. Audit provenance before accepting a local CSV as a reference: OPKC also contains manually formatted, combined and figure-derived files, and its combined schema output is not a raw download oracle. Existing scripts include repository leads for Jones2021, Kucirka2020 and Alahakoon2025; confirm each against the paper before freezing the manifest.

Score three distinct outcomes: (1) discover the correct repository or supplement from the paper; (2) retrieve the relevant raw data file, rather than only a landing page or README; (3) reproduce curated OPKC extraction/harmonization. The third is a downstream extraction benchmark, outside the current retrieval implementation. The seven paper tools retain the milestone behavior. This implementation adds optional `discover_data_sources` and `retrieve_dataset` tools; merely emitting `supplement_urls` does not count as acquisition.

For acquisition, preserve original downloaded bytes and record source URL, repository revision/dataset version when available, retrieval timestamp, filename, media type, size and SHA-256. Keep an optional dataset manifest alongside the unchanged screening handoff. For a pinned immutable artifact compare exact hashes; where OPKC changed serialization or selected/combined records, use an evaluator-defined semantic comparison with documented keys, expected columns and representative values, comparing only the corresponding subset. Do not execute code supplied by a remote repository.

Evaluation must hide OPKC's reference CSVs, repository links and expected answers from the agent; it starts with the paper and follows its evidence. For the benchmark deliberately exempt target papers from the normal known-paper refusal by using a separate empty evaluation KB/inbox. Preserve known-paper guardrails in normal runs.

Report repository-link recall, relevant-file retrieval recall, file-content match rate and failure categories separately. Distinguish accessible but missed files from unavailable, restricted, changed or figure-only sources. A repository may contain multiple datasets, simulation outputs or aggregate measurements; successful download does not establish individual-level kinetics relevance. In particular, the local Alahakoon ingestion notes describe pooled surveillance data and Kucirka describes diagnostic meta-analysis data. These are useful challenge cases for later screening, not automatically eligible records.

## Official framework references

- https://docs.langchain.com/oss/python/langgraph/graph-api
- https://docs.langchain.com/oss/python/langgraph/workflows-agents
- https://reference.langchain.com/python/langchain-ollama/langchain_ollama

## Approved implementation choices

The user approved deterministic-code reuse, OPKC validation and linked-data acquisition, then requested LangGraph as the orchestration framework. The branch is feature/retrieval-langgraph; LangChain remains the model and tool interface.

## Design review

A fresh reviewer found no material design blocker. Clarifications on three recovery attempts, direct-DOI survey exemption, report fields and the fixture-bound screening CLI have been incorporated.

## Measured implementation status

See `retrieval/docs/LANGGRAPH_VALIDATION.md`: 55 offline tests pass; three real OPKC papers convert and load through the screening interface; two Jones raw source files match OPKC hashes through deterministic acquisition. Blinded local-model tests exposed failure to follow the latest-release chain, so end-to-end raw-data retrieval is not claimed successful. Source artifacts carry unverified-content status, and code-only archives are flagged.
