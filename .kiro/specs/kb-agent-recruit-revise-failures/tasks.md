# Implementation Plan

All changes are confined to `maintenance/agent/`. The real KB CSV
(`maintenance/data/kb/opkc.csv`) is NEVER modified by any task. `recruit.py` is NOT
changed — `recruit.build_plan` remains the authority for per-row values.

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - RECRUIT per-row drop + essentials warning / light path cannot cite a tool id
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the two bugs exist
  - **Scoped PBT Approach**: These are deterministic defects; scope the property to the concrete failing cases below so the reproduction is stable
  - Add `maintenance/tests/test_bug_recruit_revise.py` (or extend the existing test module under `maintenance/`)
  - Case A (RECRUIT essentials): build a recruit `Proposal` whose per-row fields (`TimeDays`, `BiomarkerQuantity`, `GlobalIndivID`) carry only `quote_in_paper`-unfindable paper-quote evidence; run `checks.prune_unverifiable_evidence` then `checks.validate` and assert it warns `"RECRUIT does not set essential column(s): ... TimeDays, BiomarkerQuantity ..."` (reproduces design Bug Details / root cause 1-3)
  - Case B.1 (no-op reformat): build a REVISE targeting a row whose stored value is `'0.0'` with `new_value='0'`; assert `checks.validate` reports the no-op error (confirms `columns.values_equal` numeric `'0'=='0.0'`)
  - Case B.2 (differing-rows target): build a REVISE whose single target matches rows holding different values; assert `checks.validate` reports the "targeted rows hold different values / old_value does not match" error
  - Case A.2 (light schema gap): assert `light.LIGHT_SCHEMA` has no tool-id evidence field and `light.to_proposal` sets `tool_call_id=None` on all Evidence, so a data-source value can only become an unverifiable paper quote
  - Run on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS / reproduces the counterexamples (this is correct - it proves the bugs exist)
  - Document counterexamples found (per-row changes pruned then essentials warning; `'0.0'`->`'0'` no-op; differing-rows rejection; no tool-id field in light schema)
  - Mark task complete when test is written, run, and the failures/counterexamples are documented
  - _Requirements: 1.1, 1.2, 1.5, 1.6 (Expected: 2.1, 2.2, 2.3)_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Behavior outside the bug condition is unchanged
  - **IMPORTANT**: Follow observation-first methodology — run the UNFIXED code, record outputs, then assert them
  - Add to the same test module; property-based tests preferred (generate many `checks.validate` inputs) with concrete anchors
  - Preservation 1 (no verified source still warns): a recruit with per-study constants but NO verified tabular source (`recruit.tabular_series(record)` empty) still produces the essentials warning — observe on unfixed code, assert it holds (guards 3.3; the Area A relaxation must NOT apply here)
  - Preservation 2 (REVISE rejections stand): the no-op (`values_equal`) and "targeted rows hold different values" / "old_value does not match" / "no evidence_ids" errors in `checks.validate` still fire (observe unfixed, assert) (3.1, 3.2)
  - Preservation 3 (duplicate recruit still warned/blocked): a recruit for an existing DOI/StudyID still warns via `checks.validate` (`count_duplicates` / corpus `already_in_kb`) and `recruit.build_plan`/`apply_plan` still block (3.4)
  - Preservation 4 (legitimate single-row REVISE still accepted): a REVISE targeting one row with a genuinely differing string value and verifiable evidence (valid `tool_call_id` in `valid_tool_ids(record)` or a findable paper quote) still validates (3.6)
  - Property-based: generate recruit proposals with random subsets of per-study constants, with/without a verified source, asserting the essentials warning fires iff per-row essentials remain missing AND no verified source is present; generate random numeric string pairs asserting `values_equal`-equal pairs are always no-ops
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms the baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 3. Area A — RECRUIT sources per-row essentials from the verified data table

  - [x] 3.1 Split per-study vs per-row essentials in `prompts.py` SYSTEM_PROMPT (RECRUIT section)
    - File: `maintenance/agent/prompts.py`, function/constant `SYSTEM_PROMPT` (RECRUIT guidance)
    - Replace the single "set every essential column" instruction with: per-STUDY constants the proposal MUST carry with evidence (`Pathogen`, `Biomarker`, `AssayType`, `Units`, `DOI`, `IndivSpecies`, `StudyID`); per-ROW values (`TimeDays`, `BiomarkerQuantity`, `GlobalIndivID`, `IndivID`) that come from the screener's verified data source
    - Instruct the model to NOT invent example values or paper-quote the per-row fields; call `get_verified_data_source` and cite the upstream data-source `tool_call_id` (the `locator-*`/`reader-*` id from `tool_log`) as evidence for per-row backing, because that id always verifies
    - State that `recruit.build_plan` reads the per-row columns from the verified table via the screener's column mapping, so the proposal only needs the per-study constants plus `DOI`/`StudyID`
    - _Bug_Condition: isBugCondition(X) recruitCase — label DE, verified tabular source, kbRowsFor=0_
    - _Expected_Behavior: perRowEssentials_sourced_from_verified_data + perStudyConstants_have_valid_evidence (design Property 1)_
    - _Preservation: evidence verification (`quote_in_paper`, `valid_tool_ids`) unchanged_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.2 Add tool-id evidence to the light path in `light.py` (LIGHT_SCHEMA + to_proposal)
    - File: `maintenance/agent/light.py`, `LIGHT_SCHEMA` and `to_proposal`
    - Add an optional flat `evidence_tool_call_id` string to `LIGHT_SCHEMA` alongside `evidence_quote`
    - In `to_proposal`, build an Evidence item with `tool_call_id` set when the model supplies one (in addition to / instead of the quote-based Evidence); per-study constants may still use `evidence_quote`, per-row/data-source backing uses `evidence_tool_call_id`
    - No change needed in `checks.py` for this to verify: `checks.link_tool_evidence`/`_evidence_ok` already accept a `tool_call_id` in `valid_tool_ids(record)` from `record["tool_log"]`
    - _Bug_Condition: light single-call path structurally cannot cite a tool id (root cause 2)_
    - _Expected_Behavior: a data-source value can be evidenced by a verifying tool id, not an unfindable paper quote_
    - _Preservation: an unknown `evidence_tool_call_id` not in `valid_tool_ids(record)` still fails verification (3.1)_
    - _Requirements: 2.1, 2.2_

  - [x] 3.3 Update `light.py` SYSTEM and kb_context for the per-study/per-row split
    - File: `maintenance/agent/light.py`, `SYSTEM` and `kb_context`
    - `SYSTEM`: mirror 3.1 — per-study/per-row split and instruction to put a verified data-source `tool_call_id` in `evidence_tool_call_id` for the per-row essentials
    - `kb_context`: surface the upstream `tool_log` ids the model may cite (a short "UPSTREAM TOOL LOG (cite by id)" list, mirroring `screening_context`), so the light model knows which ids exist
    - _Bug_Condition: isBugCondition(X) recruitCase on the light path_
    - _Expected_Behavior: light model cites a verifying tool id for per-row essentials (design Property 1)_
    - _Preservation: behavior on non-bug inputs unchanged (3-series)_
    - _Requirements: 2.1, 2.2_

  - [x] 3.4 Narrowly relax the RECRUIT-essentials warning in `checks.py` validate
    - File: `maintenance/agent/checks.py`, `validate` (RECRUIT-essentials warning only)
    - Compute `missing` as today, then drop from `missing` any column in `recruit.PER_ROW` when a verified tabular source is present, i.e. `recruit.tabular_series(record)` returns at least one series AND the per-study constants survive as evidence-backed changes; warn only if what remains is non-empty, OR if there is neither a verified source nor the per-study constants
    - If `recruit.tabular_series(record)` returns no series, the warning behaves EXACTLY as today (pure narrowing)
    - Import `recruit` lazily inside `validate` (reference `recruit.PER_ROW` / `recruit.tabular_series`) to avoid a cycle; the `checks -> recruit` reference is one-way
    - Do NOT weaken any other check; `recruit.build_plan`'s "Essential column(s) with no value" remains the authoritative block
    - _Bug_Condition: isBugCondition(X) recruitCase — redundant over-strict warning (root cause 3)_
    - _Expected_Behavior: recruitPlanIsApplicable(result) / build_plan(result).ok (design Property 1)_
    - _Preservation: no verified source -> warning identical to today (3.3); build_plan still blocks truly-missing essentials (3.3)_
    - _Requirements: 2.3_

  - [x] 3.5 Confirm `recruit.py` is unchanged
    - File: `maintenance/agent/recruit.py` — NO code change
    - Verify `build_plan` remains the authority for per-row values: `_constants` already skips `PER_ROW`; `build_plan` fills `GlobalIndivID`, `TimeDays`, `BiomarkerQuantity`, `IndivID` from the verified table; `recruit.PER_ROW` and `recruit.tabular_series` are referenced (not modified) by task 3.4
    - _Preservation: recruit essentials authority and duplicate blocking unchanged (3.3, 3.4)_
    - _Requirements: 2.2, 3.3_

- [x] 4. Area B — NO_ACTION / well-formed REVISE for an already-present paper

  - [x] 4.1 Strengthen the "already present" signal in `light.py` kb_context and SYSTEM
    - File: `maintenance/agent/light.py`, `kb_context` and `SYSTEM`
    - `kb_context`: when the DOI count > 0 (or a matched study has rows), add an explicit line, e.g. "This paper's DOI/StudyID ALREADY has N rows in the KB. The expected action is no_action unless the paper gives a specific corrected value that differs from a stored value."
    - `SYSTEM`: add the matching rule — when the KB already has rows for this DOI/StudyID, NO_ACTION is expected; only propose REVISE if a specific field's paper value differs from the stored value
    - _Bug_Condition: isBugCondition(X) alreadyPresentCase — kbRowsFor>0 (root cause 4)_
    - _Expected_Behavior: result.action = "no_action" (design Property 2)_
    - _Preservation: no-op/differing-value REVISE rejection unchanged (3.2)_
    - _Requirements: 2.4, 2.7_

  - [x] 4.2 Reinforce the REVISE contract in `light.py` SYSTEM
    - File: `maintenance/agent/light.py`, `SYSTEM` (REVISE contract)
    - Require targeting exactly ONE row by `StudyID` + `GlobalIndivID` + `TimeDays` (plus `InfectionID` if needed); set `old_value` to the KB's stored STRING value exactly (e.g. `'0.0'`, not `'0'`); never propose a reformat no-op
    - State that the KB stores numbers as strings and `'0'` and `'0.0'` are treated as equal, so a float/int reformat is not a valid revise
    - _Bug_Condition: isBugCondition(X) alreadyPresentCase — malformed REVISE (root causes 5, 6)_
    - _Expected_Behavior: targetsSingleRow + everyChangeDiffersFromStoredStringValue (design Property 3)_
    - _Preservation: `values_equal` no-op and differing-rows rejection unchanged (3.2, 3.6)_
    - _Requirements: 2.5, 2.6_

  - [x] 4.3 Mirror the contract for the full-graph path in `prompts.py`
    - File: `maintenance/agent/prompts.py`, `SYSTEM_PROMPT` (REVISE section) and `SCREENING_NOTE`
    - Add the string-storage note (`'0'` equals `'0.0'`, so a reformat is not a revise) and the single-row target rule tied to the "one old->new edit cannot apply to differing rows" validation
    - Add an instruction to call the duplicate-finding tool (`find_opkc_duplicates` / `get_opkc_record` / `lookup_corpus`) first and prefer `no_action` when the DOI/StudyID is already represented
    - _Bug_Condition: isBugCondition(X) alreadyPresentCase (full-graph path)_
    - _Expected_Behavior: no_action when present / well-formed single-row REVISE (design Properties 2, 3)_
    - _Preservation: deterministic REVISE rejection unchanged (3.2)_
    - _Requirements: 2.4, 2.5, 2.6, 2.7_

  - [x] 4.4 Add the "prefer no_action when present" line to `maintain_graph.py` agent_node
    - File: `maintenance/agent/maintain_graph.py`, `agent_node` initial human prompt
    - Add one line directing the model to check for existing rows for this DOI/StudyID (via its tools) and prefer `no_action` when the paper is already present; no graph-structure change
    - _Bug_Condition: isBugCondition(X) alreadyPresentCase (full-graph path)_
    - _Expected_Behavior: result.action = "no_action" (design Property 2)_
    - _Preservation: graph structure and deterministic checks unchanged (3-series)_
    - _Requirements: 2.4, 2.7_

  - [x] 4.5 Reinforce the verifier contract in `verifier.py` VERIFIER_PROMPT
    - File: `maintenance/agent/verifier.py`, `VERIFIER_PROMPT`
    - Add a check that when the current database records already represent the paper's DOI/StudyID and no field genuinely differs, the appropriate action is `no_action`; and that a REVISE must target a single row with a value that truly differs from the stored string. No deterministic-logic change
    - _Bug_Condition: isBugCondition(X) alreadyPresentCase_
    - _Expected_Behavior: no_action when present / single-differing-row REVISE (design Properties 2, 3)_
    - _Preservation: verifier makes no deterministic decision changes (3-series)_
    - _Requirements: 2.4, 2.5, 2.6, 2.7_

- [x] 5. Add the deterministic unit tests from the design testing strategy
  - File: `maintenance/tests/test_bug_recruit_revise.py` (same module as tasks 1-2)
  - `checks.validate` RECRUIT-essentials relaxation: with a verified tabular source in the record AND per-study constants present, `recruit.PER_ROW` columns are NOT warned; with no verified source, they ARE warned as before (covers task 3.4)
  - `light.to_proposal` tool-id evidence: an `evidence_tool_call_id` produces an Evidence with that `tool_call_id`; an unknown id still fails `checks.validate` evidence verification (covers task 3.2)
  - `columns.values_equal` numeric equality: `'0'` equals `'0.0'` (guards the no-op rule used by tasks 4.2/4.3)
  - `recruit.build_plan` supplying per-row values: on a verified-source record with per-study constants in the proposal, `plan.ok` is true and per-row columns (`GlobalIndivID`, `TimeDays`, `BiomarkerQuantity`, `IndivID`) are filled from the table (covers task 3.5 authority)
  - These tests must not write the real KB CSV; use in-memory / fixture records only
  - _Requirements: 2.1, 2.2, 2.3, 2.6_

- [x] 6. Verify bug condition exploration test now passes
  - **Property 1: Expected Behavior** - RECRUIT sources per-row essentials from the verified data table
  - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
  - The test from task 1 encodes the expected behavior; when it passes it confirms the per-row essentials are no longer warned and the light path can cite a tool id
  - Run the exploration test from task 1 on the FIXED code
  - **EXPECTED OUTCOME**: Test PASSES (confirms bugs are fixed — no essentials warning when a verified source is present; `LIGHT_SCHEMA`/`to_proposal` carry a `tool_call_id`)
  - _Requirements: 2.1, 2.2, 2.3_

- [x] 7. Verify preservation tests still pass
  - **Property 2: Preservation** - Behavior outside the bug condition is unchanged
  - **IMPORTANT**: Re-run the SAME tests from task 2 and the unit tests from task 5 - do NOT write new tests
  - Run the preservation tests from task 2 on the FIXED code
  - **EXPECTED OUTCOME**: Tests PASS (no regressions — no-verified-source warning, REVISE rejections, duplicate blocking, and legitimate single-row REVISE all behave as before)
  - Confirm `maintenance/data/kb/opkc.csv` is unmodified
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [~] 8. Checkpoint — re-run the two reproduction commands and record expected outcomes
  - Run from `maintenance/` with provider `openai`, `gpt-4o-mini`, against the real KB
  - Failure 1 (RECRUIT):
    `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode full --provider openai --interactive --paper 10.7554/elife.81849`
    - **EXPECTED**: an applicable `ACTION=recruit` — or at minimum NO "RECRUIT does not set essential column(s)" block when a verified data source is present — with per-study constants carrying verifying evidence and `build_plan` returning an applicable plan; NOT `kb_agent_failed` on that cause
  - Failure 2 (NO_ACTION):
    `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode full --provider openai --interactive --paper 10.1126/science.abi5273`
    - **EXPECTED**: `ACTION=no_action` (treated as success, index status `kb_no_change`), NOT a fabricated/retried REVISE
  - Both runs MUST leave `maintenance/data/kb/opkc.csv` unmodified except through the approved, backed-up apply path
  - Ensure all unit, preservation, and integration checks pass; ask the user if questions arise
  - _Requirements: 2.3, 2.4, 2.7, 3.5_

- [x] 9. Fix the quote-as-value defect and strengthen per-study-constant guidance (full-graph path)
  - **Follow-up from task 8 live re-run**: command 2 (`10.1126/science.abi5273`) is FIXED (ACTION=no_action, `kb_no_change`, KB untouched); command 1 (`10.7554/elife.81849`) moved past the task-3.4 per-row relaxation and now fails on the two PER-STUDY constants `AssayType` and `Units` plus a quote-as-value defect
  - File: `maintenance/agent/prompts.py`, `SYSTEM_PROMPT` (RECRUIT + EVIDENCE guidance)
  - The `new_value` for a per-study constant MUST be a SHORT canonical CELL value (e.g. `Biomarker` -> `'CtT1'`, `AssayType` -> `'RT-qPCR'`, `Units` -> a schema/observed unit string), NEVER a sentence or definition; a quote belongs ONLY in an Evidence item, never in the cell value
  - If `get_field_evidence` returns a long/definition sentence (e.g. "Rebounds are defined here as any trajectory with an initial Ct value <30..."), do NOT paste it as the value: emit the short canonical value and attach the sentence (or a tool id) as evidence
  - Add explicit instruction: for `AssayType`/`Units`/`Biomarker`, read the verified data source's column mapping via `get_verified_data_source` to derive the short value (e.g. measurement column `CtT1` => `Biomarker` `'CtT1'`), and prefer a value already in the KB vocabulary (`observed_values` from `get_opkc_schema`)
  - _Bug_Condition: isBugCondition(X) recruitCase — screener necessary_evidence is a rebound-definition sentence; model copies the sentence into the Biomarker CELL value and leaves AssayType/Units unset after invalid quotes are pruned_
  - _Expected_Behavior: perStudyConstants carry SHORT canonical cell values with the sentence/tool-id as evidence only (design Property 1); no sentence appears in any cell_
  - _Preservation: quote/tool evidence verification (`quote_in_paper`, `valid_tool_ids`) unchanged; fabricated evidence still rejected (3.1)_
  - _Requirements: 2.1, 2.2, 2.3_

- [x] 10. Narrow B — let a PER-STUDY essential be satisfied by the verified data source when paper prose lacks a clean value
  - File: `maintenance/agent/checks.py`, `validate` (RECRUIT-essentials warning), plus a tight guidance line if needed
  - Extend the task-3.4 relaxation so that `AssayType` and `Units` (per-study essentials this corpus often expresses only via the data file / measurement column, not prose) are NOT warned-as-missing WHEN (a) a verified tabular source is present (`recruit.tabular_series(record)` returns at least one series) AND (b) the proposal supplies the other per-study constants
  - Keep it NARROW: do NOT drop `Pathogen`/`Biomarker`/`DOI`/`IndivSpecies` from the warning — those must still be grounded in paper evidence
  - Document the rationale inline (why `AssayType`/`Units` are data-source-derivable for this corpus); `recruit.build_plan` remains the authoritative apply gate
  - Additionally/alternatively: allow a per-study constant change whose evidence is the verified data-source `tool_call_id` to count as grounded (mirror how per-row fields are treated in task 3.4), without weakening quote/tool verification for fabricated ids
  - _Bug_Condition: isBugCondition(X) recruitCase — AssayType/Units have no clean paper quote (only `'CtT1'`, len 4 < MIN_QUOTE_CHARS=12) so the essentials warning + verifier reject a valid plan_
  - _Expected_Behavior: recruitPlanIsApplicable(result) / `build_plan(result).ok` with no AssayType/Units essentials block when a verified source + other constants are present (design Property 1)_
  - _Preservation: no verified source => warning unchanged (3.3); fabricated evidence still rejected (3.1); Pathogen/Biomarker/DOI/IndivSpecies still warned-as-missing when ungrounded_
  - _Requirements: 2.1, 2.2, 2.3_

- [x] 11. Re-verify tasks 9-10 and re-run the RECRUIT reproduction
  - File: `maintenance/tests/test_bug_recruit_revise.py` (same module as tasks 1-2, 5); extend `tests/test_checks.py` and `tests/test_light.py` as needed
  - Add/extend deterministic unit tests for task 9: a long/definition sentence supplied for a per-study constant is rejected-as-value or the short canonical value is kept (no sentence lands in a cell)
  - Add/extend deterministic unit tests for task 10: `AssayType`/`Units` are NOT warned-as-missing when a verified tabular source AND the other per-study constants are present; they ARE still warned when there is no verified source; `Pathogen`/`Biomarker`/`DOI`/`IndivSpecies` remain warned-as-missing when ungrounded
  - Re-run the full test module: `tests/test_bug_recruit_revise.py`, `tests/test_checks.py`, `tests/test_light.py`; confirm the real KB CSV `maintenance/data/kb/opkc.csv` is unmodified
  - Then the user re-runs command 1 (`python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode full --provider openai --interactive --paper 10.7554/elife.81849`) and expects an applicable `ACTION=recruit` — no `AssayType`/`Units` essentials block, no sentence in any cell — NOT `kb_agent_failed`
  - These tests MUST NOT write the real KB CSV; use in-memory / fixture records only
  - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.3_

- [x] 12. Teach the verifier the RECRUIT contract (verifier.py VERIFIER_PROMPT)
  - **Follow-up from the latest live command-1 re-run** (`10.7554/elife.81849`, `--mode full`): the earlier blockers are FIXED — `checks.validate` passes (VALIDATION: True, no essentials warning) and the model emits short correct per-study values (`Biomarker 'CtT1'`, `AssayType 'RT-qPCR'`), so the quote-as-value defect (task 9) and the AssayType/Units essentials block (task 10) are gone. The ONLY remaining blocker is the independent LLM VERIFIER, which wrongly rejected a valid RECRUIT ("no target rows specified ... not appropriate for a recruitment action"; "evidence does not sufficiently support Biomarker/AssayType/IndivSpecies"; "changes are too broad / lack specificity regarding individual-level data")
  - File: `maintenance/agent/verifier.py`, `VERIFIER_PROMPT` only (prompt wording; NO deterministic logic change, NO change to `verify_proposal`)
  - Add explicit RECRUIT guidance: a RECRUIT adds NEW rows and therefore has NO `target_rows` and NO old values — do NOT reject a recruit for lacking target rows or old values (those apply ONLY to REVISE/RETIRE). The deterministic `checks.validate` correctly does NOT require `target_rows` for a recruit
  - State the RECRUIT approval contract: approve a recruit when (a) the per-study constants (`Pathogen`, `Biomarker`, `AssayType`, `Units`, `DOI`, `IndivSpecies`) carry evidence — an exact paper quote OR an upstream `tool_call_id` — AND (b) the screener has a verified individual-level data source supplying the per-row values (`TimeDays`, `BiomarkerQuantity`, `GlobalIndivID`); the verifier must NOT demand that the proposal enumerate per-row values or cite row-level evidence for them, because downstream `recruit.build_plan` fills those from the verified table
  - Clarify the existing REVISE-framed checklist items so they are conditioned on the action: the target-row / old-value / single-row checks ("Is the target row correct?", "Is the old value present?") apply to REVISE/RETIRE, NOT RECRUIT; "sample-level" and "not unnecessarily broad" must NOT be read as requiring a recruit to list individual rows or cite row-level evidence
  - Keep the Task 4.5 no_action/REVISE additions (items 10, 11) intact — do not remove or weaken them
  - Because the LLM verifier is non-deterministic and not unit-testable offline, verification of this task is the live command-1 re-run (user-run); any OPTIONAL offline test must assert only `VERIFIER_PROMPT` string content (e.g. that it mentions a recruit has no target rows / no old values and lists the per-study-constant + verified-source approval contract), NOT model output
  - _Bug_Condition: verifier rejects a valid RECRUIT for missing target_rows / demands row-level evidence_
  - _Expected_Behavior: verifier approves a well-formed recruit (per-study constants evidenced + verified data source) with no target_rows (design Property 1 / Requirement 2.1, 2.2, 2.3)_
  - _Preservation: no deterministic logic change; REVISE/no_action verifier guidance (Task 4.5) unchanged; evidence-missing rejection preserved for genuinely unsupported constants_
  - _Requirements: 2.1, 2.2, 2.3_
- [x] 13. Make the full-graph proposal node resilient to malformed structured output
  - **Follow-up from the latest live command-1 re-run** (`10.7554/elife.81849`, `--mode full`, `gpt-4o-mini`): all logic/contract bugs are now FIXED (validation passes, `build_plan` works, the verifier understands recruit — proven across runs). The ONLY remaining failure is LLM structured-output RELIABILITY, not logic: the run reported `Status: failed / ACTION: no_action / REASONING: model output did not parse` with `ERROR: Your response did not match the required format ... reasoning_summary: Field required; confidence: Field required`. `gpt-4o-mini` intermittently emits a malformed `KBChangeProposal` (missing required `reasoning_summary`/`confidence`); the ~1,500-word `SYSTEM_PROMPT` raises the parse-failure rate. The proposal node calls `proposal_llm.invoke(prompt)` exactly once with no try/except and no retry, so a transient parse failure becomes a failed run; the existing (unused) `AgentState.proposal_parse_errors` field is intended for exactly this
  - File: `maintenance/agent/maintain_graph.py`, `proposal_node` (and only minimal supporting wiring); real KB CSV `maintenance/data/kb/opkc.csv` MUST NEVER be modified

  - [x] 13.1 Add retry-with-nudge around the structured proposal call, and guard the None path
    - Wrap the `proposal_llm.invoke(...)` structured call in a try/except that catches a parse/validation failure (e.g. pydantic `ValidationError`, or a `None`/malformed return from `with_structured_output`)
    - On failure, RETRY the structured call up to N times (N=2) within the node, appending a short, explicit nudge to the prompt: "Your previous response was missing required fields or was not valid JSON. Return the COMPLETE proposal as one object with ALL required fields: action, reasoning_summary, confidence, evidence, changes."
    - If all retries still fail to parse, set state `proposal_parse_errors` (the existing `AgentState` field) to a clear message and route so the graph counts it as a failed attempt: reuse the existing attempt/`max_attempts` + `route_after_validation` path when the proposal is clean, or fall through to the `failed` node otherwise
    - Guard the `proposal.model_copy(update=update)` call so a `None`/parse-failed proposal does NOT throw (the current code would raise on `None`); still increment `attempt` so `_out_of_attempts` / `route_after_validation` can end the run cleanly
    - Keep temperature/structured method as-is (`llm.py` uses `function_calling` for openai); do NOT change the `KBChangeProposal` schema or other nodes beyond what is needed to carry `proposal_parse_errors` into a clean failure (e.g. a minimal touch in `validation_node`/`route_after_validation` so a parse-failed proposal fails validation instead of crashing)
    - _Bug_Condition: isBugCondition(X) — gpt-4o-mini returns a structured proposal missing required fields; the single-shot `proposal_node` turns it into a failed run_
    - _Expected_Behavior: a transient malformed structured response is retried and usually recovers; a persistent parse failure fails cleanly without a crash (design Property 1 reliability; Requirement 2.1)_
    - _Preservation: a well-formed proposal is produced and processed exactly as today on the first try (no behavior change when parsing succeeds); deterministic validation/verification unchanged_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 13.2 Add an offline unit test for the retry/guard behavior (fake LLM only)
    - File: `maintenance/tests/` (same test package as the existing bugfix tests); assert on NODE behavior with a fake LLM, NOT on a real model
    - Monkeypatch `proposal_llm` (or the structured invoke) so it: (a) raises/returns malformed ONCE then succeeds -> assert `proposal_node` returns a valid proposal (retry worked) and does not set `proposal_parse_errors`
    - (b) ALWAYS fails -> assert `proposal_node` sets `proposal_parse_errors` to a clear message and does NOT raise (no crash on the `None` `model_copy` path), and that `attempt` is incremented so the graph can route to a clean failure
    - These tests MUST NOT write the real KB CSV; use in-memory / fixture state only
    - Then the user re-runs command 1 live: `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode full --provider openai --interactive --paper 10.7554/elife.81849`
    - _Requirements: 2.1, 2.2, 2.3_
- [ ] 14. Stop over-relying on the LLM for facts the code already holds; converge deterministically after verification

  **Follow-up from the latest live command-1 run** (`10.7554/elife.81849`, `--mode full`, `gpt-4o-mini`): tasks 1-13 fixed the documented bugs, but the live RECRUIT still fails run-to-run because the pipeline leans on the LLM to supply values the code already knows and then gives up after verification. Observed in the latest run: the model proposed `Biomarker 'Rebounds'` (should be `'CtT1'`, the measurement-column short name), `IndivSpecies 'Homo sapiens'` (KB vocabulary is `'Human'`), and OMITTED `DOI` entirely -> `"RECRUIT does not set essential column(s): DOI"` even though `proposal_links(record)` already stamps `source_doi` from `record['paper']['doi']` and `recruit.build_plan` already defaults `DOI`/`StudyID` from the paper. A prior run produced `Biomarker 'CtT1'` + `DOI`; the next did not — this is a design flaw (LLM-supplied determinism), not a single reproducible bug.

  Architectural facts honored by this group (verified in code): the LIVE graph module is the TOP-LEVEL `maintenance/maintain_graph.py` (NOT `maintenance/agent/maintain_graph.py`, a stale unimported copy — leave it alone). `maintain_graph.proposal_node` already runs `repair_proposal -> normalize_proposal -> model_copy(proposal_links(record))`; `proposal_links` (`agent/intake.py`) sets `source_doi` from the paper and `study_id` from `kb_match`. `checks.validate`'s RECRUIT-essentials check requires `DOI`/`Pathogen`/`Biomarker`/`IndivSpecies` as model-supplied changes (per-row + `AssayType`/`Units` already relaxed when a verified source is present). `recruit.build_plan` (`agent/recruit.py`) is the authoritative apply gate; it already defaults `DOI`/`StudyID` from the paper and fills per-row columns from the verified data table; `_constants` reads per-study constants from the proposal changes. `columns.py` provides `SCHEMA_TO_CSV`, `observed_values` (via `annotate_schema`), `resolve_column`, `values_equal`; the schema's `observed_values` are the KB vocabulary. `get_verified_data_source` / `get_field_evidence` are tools in `agent/tools.py`; `tabular_series(record)` gives the mapped measurement/time/id columns and the measurement column name (e.g. `CtT1`) is the `Biomarker` short name. The retry infra (`_feedback`/`retry_node`/`retry_verification_node`, `MAX_FEEDBACK_ITEMS`, `max_attempts` default 3) already dedupes/caps feedback and loops back to the agent.

  ALL changes are confined to `maintenance/agent/` and the `maintenance/` top-level agent modules (`maintenance/maintain_graph.py`) plus `maintenance/tests/`. The real KB CSV (`maintenance/data/kb/opkc.csv`) is NEVER modified by any task.

  - [x] 14.1 Inject deterministic DOI/StudyID so the LLM is never failed for omitting them
    - File: `maintenance/agent/checks.py`, `validate` (RECRUIT-essentials check only)
    - In the RECRUIT-essentials check, treat `DOI` (and `StudyID` if essential) as SATISFIED when the record/paper deterministically provides it: `record['paper']['doi']`, `proposal.source_doi`, or `proposal.study_id`. Drop `DOI`/`StudyID` from `missing` when any of these is present, because `proposal_links` + `build_plan` supply the value deterministically. Do NOT warn `"missing DOI"` when it is deterministically available; still warn when it is TRULY unknown (no record/paper DOI and no `source_doi`)
    - Optionally, in `maintain_graph.proposal_node`, after `model_copy(proposal_links(record))`, also ensure a deterministic `DOI` change exists (add a `DOI` change backed by the paper/record) so `build_plan` and downstream see it — but PREFER the validate-side relaxation as the minimal change. If a `DOI` change is injected, coordinate so `build_plan` does not then block on an empty `DOI` cell (confirm `build_plan` already defaults `DOI` from the paper so an injected change is consistent)
    - Keep this NARROW: do not drop `Pathogen`/`Biomarker`/`IndivSpecies` from the warning here (14.2/14.3 handle those); do not weaken any other check; `recruit.build_plan` remains the authoritative apply gate
    - _Bug_Condition: isBugCondition(X) recruitCase — model OMITS `DOI` so `checks.validate` warns `"RECRUIT does not set essential column(s): DOI"` even though `record['paper']['doi']`/`source_doi` is present and `build_plan` defaults it_
    - _Expected_Behavior: `DOI`/`StudyID` are NOT warned-as-missing when deterministically available from the record/paper/proposal; `recruitPlanIsApplicable(result)` / `build_plan(result).ok` (design Property 1)_
    - _Preservation: still warns when `DOI` is genuinely unknown (no record and no `source_doi`); `build_plan` authority intact; `Pathogen`/`Biomarker`/`IndivSpecies` warning behavior unchanged by this sub-task_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 14.2 Normalize categorical values to the KB vocabulary (e.g. `'Homo sapiens'` -> `'Human'`, case variants)
    - File: `maintenance/agent/checks.py` (`repair_proposal`) OR a new helper in `maintenance/agent/` that `maintain_graph.proposal_node` calls; use `columns.observed_values`/`resolve_column`/`values_equal`
    - Add a DETERMINISTIC normalization step that maps a proposed categorical value to the closest EXISTING KB `observed_value` for columns like `IndivSpecies`, `AssayType`, `Units`, `Biomarker`, `Pathogen`, when there is an UNAMBIGUOUS match: exact case-insensitive match to an `observed_value`, OR a known synonym map (e.g. `'Homo sapiens'`/`'human'` -> `'Human'`)
    - If there is NO safe/unambiguous match, LEAVE the value unchanged and add a warning naming the expected vocabulary (the column's `observed_values`). NEVER silently change a value to a wrong one; only normalize safe/unambiguous cases
    - Run this before/within the existing `repair_proposal -> normalize_proposal` chain so downstream (`checks.validate`, `build_plan`, verifier) sees canonical values
    - _Bug_Condition: isBugCondition(X) recruitCase — model proposes `IndivSpecies 'Homo sapiens'` but the KB vocabulary is `'Human'`, so the value does not match `observed_values` and the proposal is rejected/non-applicable_
    - _Expected_Behavior: an unambiguous categorical value is normalized to its KB `observed_value` (`'Homo sapiens'` -> `'Human'`, case variants folded) so the proposal matches the KB vocabulary (design Property 1)_
    - _Preservation: values that already exactly match an `observed_value` are unchanged; ambiguous/unknown values are LEFT AS-IS and warned (naming the expected vocabulary), never corrupted to a wrong value_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 14.3 Fall back to the verified data-source mapping for `Biomarker`/`AssayType`/`Units` when the model's value is missing or unverifiable
    - File: `maintenance/agent/recruit.py` OR a helper in `maintenance/agent/` that `maintain_graph.proposal_node` calls (deterministic code, NOT more prompt text)
    - When a verified tabular source exists (`recruit.tabular_series(record)` returns at least one series) AND the model did NOT supply a usable `Biomarker`/`AssayType`/`Units`, derive a candidate from the data-source column mapping: measurement column NAME -> `Biomarker` short value (e.g. `CtT1`); map the measurement TYPE -> `AssayType`/`Units` using the KB vocabulary (`observed_values`). Attach the data-source `tool_call_id` (from `get_verified_data_source` / `tool_log`) as the Evidence so it verifies via `valid_tool_ids(record)`
    - HONEST derivation only — from the mapping / KB vocabulary, NEVER fabricated. Prefer KB `observed_values` for the derived value. Do nothing when there is no verified source
    - _Bug_Condition: isBugCondition(X) recruitCase — model proposes `Biomarker 'Rebounds'` (a definition label) instead of the measurement-column short name `'CtT1'`, or leaves `AssayType`/`Units` unset, even though the verified data source's column mapping deterministically gives them_
    - _Expected_Behavior: when the model's value is missing/unverifiable, `Biomarker`/`AssayType`/`Units` are derived from the verified data-source column mapping + KB vocabulary with the data-source `tool_call_id` as evidence; `build_plan(result).ok` (design Property 1)_
    - _Preservation: when the model supplies a valid value it is KEPT (no override); no change when there is no verified tabular source; evidence verification (`valid_tool_ids`) unchanged; no fabricated values_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 14.4 Post-verification convergence — deterministic repair THEN re-verify, instead of only re-prompting
    - File: `maintenance/maintain_graph.py` (the LIVE top-level module), `retry_verification_node` / `route_after_verification` path
    - On a failed verification (`route_after_verification` -> retry_verification), run a DETERMINISTIC repair pass that applies the 14.1-14.3 fills + normalization to the current proposal BEFORE/instead of blindly re-prompting, so retries CONVERGE. Feed the verifier's concrete errors PLUS the now-known deterministic values into the feedback (keep the existing dedupe/cap via `_feedback`/`MAX_FEEDBACK_ITEMS`)
    - Consider raising `max_attempts` modestly (e.g. 3 -> 4) ONLY if justified by the repair-then-reverify loop. Do NOT loop infinitely; respect `_out_of_attempts` and the existing attempt accounting so a persistently failing proposal still ends cleanly
    - Do not change terminal nodes (`apply`/`no_action`/`failed`) beyond wiring the deterministic repair into the existing retry path
    - _Bug_Condition: isBugCondition(X) — a verification failure only re-prompts the LLM, which is inconsistent run-to-run, so the run gives up (`kb_agent_failed`) instead of using the deterministic values the code already holds_
    - _Expected_Behavior: a failed verification triggers a deterministic repair (14.1-14.3) then a re-verify, so the retry converges to an applicable `ACTION=recruit` within `max_attempts` (design Property 1)_
    - _Preservation: a clean first-pass proposal still goes straight through (no repair triggered); `_out_of_attempts` still ends a persistently failing run cleanly; dedupe/cap feedback behavior and terminal nodes unchanged_
    - _Requirements: 2.1, 2.2, 2.3_

  - [~] 14.5 (OPTIONAL — if cheap) Improve the evidence tool so the model can COPY rather than infer
    - File: `maintenance/agent/tools.py`, `get_verified_data_source` (or a new sibling tool)
    - Upgrade the tool to return, per essential field, a READY-TO-USE short value plus a citable `tool_call_id` derived from the verified data source + KB vocabulary (e.g. `Biomarker` -> `'CtT1'` with the data-source id; `IndivSpecies` -> `'Human'`), so the model COPIES values instead of guessing
    - Keep HONEST — no fabricated values; only values present in the verified source / KB vocabulary. This is a redundant convenience on top of the deterministic fills in 14.1-14.3 (which are the real fix), so mark OPTIONAL
    - _Bug_Condition: isBugCondition(X) recruitCase — the model guesses per-study values because the evidence tool returns prose/definitions rather than ready-to-copy short values_
    - _Expected_Behavior: the model can copy a ready-to-use short value + citable `tool_call_id` per essential field instead of inferring (design Property 1)_
    - _Preservation: existing `get_verified_data_source` callers still work; no fabricated values; deterministic fills remain the authority_
    - _Requirements: 2.1, 2.2_

  - [x] 14.6 Tests + re-verify
    - Files: deterministic unit tests in `maintenance/tests/` (same package as the existing bugfix tests); assert on deterministic code / NODE behavior with a FAKE verifier/LLM, NOT a real model
    - 14.1: `checks.validate` does NOT warn `DOI` when `record['paper']['doi']`/`source_doi`/`study_id` is present; STILL warns when `DOI` is truly absent (no record and no `source_doi`)
    - 14.2: `'Homo sapiens'` -> `'Human'` and case-variant normalization to the KB `observed_value`; an ambiguous/unknown value is LEFT unchanged AND warned (naming the expected vocabulary), never corrupted
    - 14.3: `Biomarker`/`AssayType`/`Units` are DERIVED from a verified-source column mapping with the data-source `tool_call_id` as evidence when the model's value is missing/unverifiable; a model-supplied valid value is KEPT; AND a full `recruit.build_plan` `plan.ok` path with ALL essentials present (per-study constants + deterministic `DOI`/`StudyID` + per-row from the table)
    - 14.4: a failed-verification state CONVERGES after the deterministic repair pass (use a fake verifier/LLM that fails once then the repair fills the known values; assert the run reaches an applicable recruit and respects `_out_of_attempts` when the failure is persistent) — NO real model
    - Re-run the full suite: `tests/test_bug_recruit_revise.py`, `tests/test_checks.py`, `tests/test_light.py`, `tests/test_graph_flow.py`, `tests/test_proposal_retry.py`; confirm the real KB CSV `maintenance/data/kb/opkc.csv` is UNMODIFIED
    - These tests MUST NOT write the real KB CSV; use in-memory / fixture records and state only
    - Then the user re-runs command 1 live: `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode full --provider openai --interactive --paper 10.7554/elife.81849` and expects an applicable `ACTION=recruit` (deterministic `DOI`/`StudyID`, normalized `IndivSpecies 'Human'`, data-source-derived `Biomarker 'CtT1'`), NOT `kb_agent_failed`
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.3_

  - [x] 14.7 Fix case-duplicate ambiguity in `checks.normalize_categorical` / `_normalized_match`
    - **Follow-up from live testing 14.1-14.3 on the real paper** (`10.7554/elife.81849`) with the actual KB vocabulary inspected: the 14.2 `'Homo sapiens'` -> `'Human'` normalization did NOT fire because the KB's `IndivSpecies` `observed_values` contain BOTH `'Human'` and `'human'` (case-variant duplicates). `checks._normalized_match` requires EXACTLY ONE matching observed value, so the two case-variant candidates are treated as ambiguous and no rewrite happens
    - File: `maintenance/agent/checks.py`, `normalize_categorical` / `_normalized_match`
    - When the observed KB values contain case-variant duplicates (e.g. `'Human'` and `'human'`), FOLD them for the ambiguity check and pick a single canonical spelling: prefer the most frequent spelling in the KB; if counts are unavailable, prefer Titlecase (else the first observed). So `'Homo sapiens'` (synonym) and `'human'` (case variant) both normalize to the canonical `'Human'` WITHOUT being rejected as ambiguous
    - Do NOT change behavior for genuinely distinct candidates (two unrelated observed values that are not case variants of each other) — those stay ambiguous -> leave value unchanged + warn (naming the expected vocabulary)
    - _Bug_Condition: isBugCondition(X) recruitCase — `IndivSpecies` `observed_values` contain both `'Human'` and `'human'`; `_normalized_match`'s "exactly one match" rule sees two case variants as ambiguous, so `'Homo sapiens'`/`'human'` are never normalized to `'Human'`_
    - _Expected_Behavior: case-variant observed values are folded to one canonical spelling (most frequent, else Titlecase/first) so an unambiguous categorical value normalizes to the canonical KB spelling (design Property 1)_
    - _Preservation: distinct-candidate ambiguity still left-unchanged + warned; values that already exactly match an observed value are unchanged_
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 14.8 Correct the data-source derivation to the KB's real `Biomarker` vocabulary and add a documented Ct->assay/units map
    - **Follow-up from live testing 14.1-14.3 on the real paper** (`10.7554/elife.81849`) with the real KB read directly. The KB vocabulary is NOT what the earlier derivation assumed: `Biomarker` is ALWAYS `'pathogen load'` (89,721 rows) — NOT `'CtT1'`. The measurement column name `'CtT1'` is a COLUMN NAME, not a KB `Biomarker` value. For Ct-type measurements the KB row is unambiguously `Biomarker='pathogen load'`, `AssayType='RT-qPCR'`, `Units='Ct'` (that exact combo appears 27,017 times). `recruit.build_plan` (the authoritative apply gate, `recruit.py`, unchanged) refuses rows with empty `AssayType`/`Units`, so the recruit stays BLOCKED even though `checks.validate` passes (task 10 only relaxed the validate warning)
    - File: `maintenance/agent/checks.py` (the `derive_from_data_source` helper from 14.3)
    - `Biomarker`: a Ct-type measurement MUST derive `Biomarker='pathogen load'` (the KB's actual value), NOT the measurement column name `'CtT1'`. Generally: derive the `Biomarker` from the KB vocabulary, not the raw column name. If the KB has a single dominant `Biomarker` (`'pathogen load'`), use it; keep the measurement column name only as evidence/context, NEVER as the `Biomarker` value
    - Add a tiny, DOCUMENTED `MEASUREMENT -> (AssayType, Units)` map grounded in KB observed values: a Ct-type measurement (measurement column/type indicating Ct, e.g. name contains `'Ct'` or values are Ct-scale) => `AssayType='RT-qPCR'`, `Units='Ct'` (using the KB's exact observed spellings). This is a documented domain mapping tied to values already dominant in the KB, not a free guess
    - Fill `AssayType`/`Units` ONLY when (a) they are MISSING in the proposal, (b) a verified source + a valid data-source `tool_call_id` exist, and (c) the target value is an observed KB value for that column. Cite the data-source `tool_call_id` as evidence. If the measurement type is NOT in the map, LEAVE the fields unset + warn — do NOT fabricate for unknown measurement types
    - Net effect: for `10.7554/elife.81849`, the repair fills `Biomarker='pathogen load'`, `AssayType='RT-qPCR'`, `Units='Ct'` from the verified Ct source, so `recruit.build_plan` produces applicable rows. `recruit.py` stays UNCHANGED
    - **Test scope note**: 14.6's test scope now ALSO covers 14.7 (case-dup normalization folds `'Human'`/`'human'` so `'Homo sapiens'`/`'human'` -> `'Human'`) and 14.8 (`Biomarker='pathogen load'`; a Ct-type measurement derives `AssayType='RT-qPCR'`/`Units='Ct'`; a full `recruit.build_plan` `plan.ok` path with all essentials present). The tester MUST extend 14.6 accordingly
    - _Bug_Condition: isBugCondition(X) recruitCase — the data-source derivation set `Biomarker='CtT1'` (a column name, not a KB value) and left `AssayType`/`Units` unset, so `recruit.build_plan` refuses the rows for empty `AssayType`/`Units` even though `checks.validate` passes_
    - _Expected_Behavior: a Ct-type verified measurement derives `Biomarker='pathogen load'` + `AssayType='RT-qPCR'` + `Units='Ct'` (KB observed spellings) with the data-source `tool_call_id` as evidence, so `build_plan(result).ok` (design Property 1)_
    - _Preservation: no verified source OR an unknown measurement type => no fill (unset + warn, never fabricated); a model-supplied valid value is KEPT; only KB-observed values are ever used; `recruit.py` unchanged_
    - _Requirements: 2.1, 2.2, 2.3_
