# KB Agent Recruit / Revise Failures Bugfix Design

## Overview

The OPKC maintenance agent fails on two reproducible real-KB runs (`gpt-4o-mini`,
provider `openai`, light single-call path). Both end `Status=failed` with zero cells
changed:

- **Failure 1 (RECRUIT):** a newly screened paper with a verified individual-level data
  source is dropped because the model attaches paper-quote evidence to per-row numeric
  fields (`TimeDays`, `BiomarkerQuantity`, `GlobalIndivID`). `quote_in_paper` cannot find
  those numbers in the prose, `prune_unverifiable_evidence` drops the changes, and
  `checks.validate` then warns "RECRUIT does not set essential column(s)". The recruit
  cannot proceed even though those per-row values are supposed to come from the screener's
  verified data table via `recruit.build_plan`, not from the proposal.
- **Failure 2 (NO_ACTION):** a paper whose DOI/StudyID already has 18,136 KB rows gets a
  malformed REVISE instead of NO_ACTION. The model proposes float-vs-int no-ops
  (`'0.0'`->`'0'`), identical old/new values, and single targets that select many rows
  holding different values. Every change is rejected and the agent retries the same broken
  shape until attempts run out.

Both failures are in the agent's reasoning and the guidance it is given, not in the
deterministic safety net. The fix is confined to `maintenance/agent/`. The strategy is:

1. **Prompt and tool-contract changes (primary fix)** in `prompts.py` and `light.py` so the
   model evidences per-row RECRUIT essentials with the verified data source's
   `tool_call_id` (which always verifies) instead of an un-findable paper quote, and so it
   prefers NO_ACTION when the KB already holds rows for the paper's DOI/StudyID.
2. **One narrow, justified relaxation** of the single over-strict RECRUIT-essentials
   warning in `checks.validate`, so a well-formed recruit (per-study constants evidenced +
   a verified tabular source present) is not warned for the per-row essentials that
   `recruit.build_plan` is the authority for, while a recruit with neither still blocks.
3. **A light-path schema addition** so the single-call path can actually express tool-call
   evidence, which it currently cannot.

The real KB CSV (`maintenance/data/kb/opkc.csv`) is never modified by this fix. Every
deterministic rejection rule in `checks.py` and `recruit.py` is preserved.

## Glossary

- **Bug_Condition (C)**: inputs that trigger either failure. Case A: a `DE` paper with a
  verified tabular source and zero existing KB rows for its DOI/StudyID. Case B: a paper
  whose DOI/StudyID already has rows in the KB.
- **Property (P)**: the desired behavior. Case A: produce an applicable recruit whose
  per-row essentials are sourced from the verified data table and whose per-study constants
  carry valid evidence. Case B: produce NO_ACTION, or a single-row REVISE whose every
  change genuinely differs from the stored string value.
- **Preservation**: all inputs outside C must behave exactly as before, and every
  deterministic rejection (evidence verification, no-op rejection, differing-value target
  rejection, duplicate warnings, essential-column blocking in `build_plan`) must stand.
- **Per-study constants**: columns the proposal must carry with evidence — `Pathogen`,
  `Biomarker`, `AssayType`, `Units`, `DOI`, `IndivSpecies` (and `StudyID`).
- **Per-row essentials**: columns `recruit.build_plan` fills from the verified data table —
  `TimeDays`, `BiomarkerQuantity`, `GlobalIndivID` (and `IndivID`), defined by
  `recruit.PER_ROW = {"IndivID", "GlobalIndivID", "TimeDays", "BiomarkerQuantity"}`.
- **Verified data source**: a screener data source with `status == "verified"` and a mapped
  `individual_id` / `time` / `measurement` column, surfaced by
  `tools.get_verified_data_source` and consumed by `recruit.tabular_series`.
- **`valid_tool_ids(record)`**: the upstream `tool_call_id`s from `record["tool_log"]` that
  exist and did not error; these always verify as evidence (`checks._evidence_ok`).
- **`values_equal(a, b, numeric=True)`**: numeric cells compare by value, so `'0'` equals
  `'0.0'` (`columns.values_equal`). A REVISE whose new value is numerically equal to the
  stored value is a no-op.

## Bug Details

### Bug Condition

Failure 1 manifests when a `DE` paper with a verified tabular data source and no existing KB
rows is recruited, and the model attaches paper-quote evidence to the per-row numeric fields
that are not present verbatim in the paper prose. The per-row changes are pruned, and the
recruit is then warned for missing essential columns that `build_plan` would have supplied
from the data table.

Failure 2 manifests when a paper whose DOI/StudyID already has rows in the KB is processed,
and the model proposes a REVISE (to "do something") whose changes are float/int no-ops,
identical old/new values, or single targets matching many differing rows.

**Formal Specification:**
```
FUNCTION isBugCondition(X)
  INPUT: X of type MaintenanceRun   // screened paper + current KB state
  OUTPUT: boolean

  recruitCase := X.label = "DE"
                 AND hasVerifiedTabularSource(X)
                 AND kbRowsFor(X.doi, X.studyId) = 0

  alreadyPresentCase := kbRowsFor(X.doi, X.studyId) > 0

  RETURN recruitCase OR alreadyPresentCase
END FUNCTION
```

### Examples

- **`10.7554/elife.81849` (Case A, Failure 1):** label `DE`, verified data source present,
  no KB rows. Surviving changes after pruning: `Pathogen`, `Biomarker`, `AssayType`, `DOI`,
  `IndivSpecies`. Dropped as unverifiable: `TimeDays`, `BiomarkerQuantity`, `Units`,
  `GlobalIndivID`. Then "RECRUIT does not set essential column(s): TimeDays,
  BiomarkerQuantity, Units, GlobalIndivID". Expected: an applicable recruit; per-row values
  come from the verified table, `Units` is a per-study constant the model should evidence
  with a tool id.
- **`10.1126/science.abi5273` (Case B, Failure 2):** 18,136 KB rows already exist for the
  DOI/StudyID. Model proposes REVISE with `'0.0'`->`'0'` (a no-op under `values_equal`),
  identical old/new values, and a single target matching many rows with differing values.
  Expected: NO_ACTION.
- **Edge case:** a recruit with per-study constants evidenced but **no** verified tabular
  source. Expected: still blocked (the per-row essentials genuinely cannot be filled).
- **Edge case:** an already-present paper that supplies a genuinely corrected value for one
  identified row. Expected: a single-row REVISE whose `old_value` matches the stored string
  and whose `new_value` truly differs is still accepted.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Evidence that is a paper quote `quote_in_paper` cannot find, or a `tool_call_id` not in
  `valid_tool_ids(record)`, is still pruned/rejected (`checks.prune_unverifiable_evidence`,
  `checks._evidence_ok`).
- A REVISE whose new value already equals the stored value (numerically, via
  `values_equal`), references no evidence, or targets rows holding differing values is still
  rejected by `checks.validate` with the existing messages.
- A recruit whose per-row essentials genuinely cannot be sourced is still blocked by
  `recruit.build_plan` ("Essential column(s) with no value ..."), and a recruit that would
  duplicate an existing DOI/StudyID is still blocked by `build_plan`/`apply_plan` and warned
  by `checks.validate` (`count_duplicates`, corpus `already_in_kb`).
- The real KB CSV is only ever changed through the approved, backed-up
  `apply_plan`/`apply_proposal` path.
- A legitimate single-row REVISE with a truly differing value and verifiable evidence is
  still accepted and applied.

**Scope:**
All inputs where `isBugCondition` is false must behave identically to the current agent
(`runAgent(X) = runAgent'(X)`). This includes `DAI` revises/retires, schema gaps, recruits
with no verified source, and any proposal already rejected or accepted by the current rules.

**Note:** the expected correct behavior for buggy inputs is defined in Correctness
Properties (Property 1 for Case A, Properties 2 and 3 for Case B). This section fixes what must
not change.

## Hypothesized Root Cause

### Failure 1 — RECRUIT per-row essentials

1. **Prompt tells the model to treat all essentials the same.** `prompts.SYSTEM_PROMPT`
   says "A RECRUIT must set every essential column (Pathogen, TimeDays, BiomarkerQuantity,
   Biomarker, AssayType, Units, DOI, GlobalIndivID, IndivSpecies) with real values from the
   paper or an upstream tool result." It does not distinguish per-study constants (which the
   proposal must carry) from per-row values (which `build_plan` reads from the data table),
   so the model invents `TimeDays`/`BiomarkerQuantity`/`GlobalIndivID` example values and
   quotes the paper for them.

2. **The light path cannot cite a tool id at all.** `light.LIGHT_SCHEMA` offers only
   `evidence_quote`; `light.to_proposal` builds Evidence solely from that quote and sets
   `tool_call_id=None`. So even when the model knows a value came from the verified data
   source, it has no field to cite `locator-*`/`reader-*` ids — it is forced into a paper
   quote that `quote_in_paper` cannot verify for a bare number.

3. **The RECRUIT-essentials check is unaware of the data-source path.** `checks.validate`
   computes `missing = essential - {change.field}` and warns for every essential not present
   as a change. It never considers that the per-row essentials are supplied by
   `build_plan` from a verified tabular source, so a well-formed recruit is warned (and, in
   the light path, that warning blocks the NO_ACTION shortcut and the run fails).

### Failure 2 — REVISE on an already-present paper

4. **No early, strong "already present" signal.** `light.kb_context` does compute
   "Rows already in the KB with this paper's DOI" and matched-study rows, but the prompt
   does not tell the model that a non-zero count means NO_ACTION is expected. The model
   defaults to "do something" and fabricates a REVISE.

5. **The model treats KB numbers as values to reformat.** It does not know the KB stores
   numbers as strings like `'0.0'`, so it proposes `'0.0'`->`'0'`, which `values_equal`
   (numeric) correctly rejects as a no-op. The REVISE contract in the prompt does not
   mention the string-exact `old_value` requirement or the numeric-equality rule.

6. **The model targets many rows with one edit.** It does not consistently build a single
   row from `StudyID + GlobalIndivID + TimeDays`, so the target matches thousands of rows
   holding different values, which `checks.validate` rejects per change. The prompt mentions
   identifying a row but does not tie it to the "one old->new edit cannot apply to differing
   rows" rule, so the model repeats the broken shape on retry.

## Correctness Properties

Property 1: Bug Condition — RECRUIT sources per-row essentials from the verified data table

_For any_ input where the bug condition holds and the KB has zero rows for the paper's
DOI/StudyID (`isBugCondition(X)` and `kbRowsFor(X.doi, X.studyId) = 0`), the fixed agent
SHALL produce `action = "recruit"` in which the per-row essentials (`TimeDays`,
`BiomarkerQuantity`, `GlobalIndivID`) are sourced from the verified data table rather than
enumerated as paper-quoted changes, the per-study constants (`Pathogen`, `Biomarker`,
`AssayType`, `Units`, `DOI`, `IndivSpecies`) carry evidence that verifies (a paper quote or
a valid upstream `tool_call_id`), and `recruit.build_plan` returns an applicable plan
(`plan.ok`).

**Validates: Requirements 2.1, 2.2, 2.3**

Property 2: Bug Condition — NO_ACTION for an already-present paper

_For any_ input where the bug condition holds because the KB already has rows for the
paper's DOI/StudyID (`isBugCondition(X)` and `kbRowsFor(X.doi, X.studyId) > 0`) and no field
genuinely differs from the stored value, the fixed agent SHALL produce `action = "no_action"`,
which is treated as a success.

**Validates: Requirements 2.4, 2.7**

Property 3: Bug Condition — a REVISE on an already-present paper is well-formed

_For any_ input where the bug condition holds for an already-present paper and the model
still proposes a REVISE, the proposal SHALL target a single row (`StudyID` + `GlobalIndivID`
+ `TimeDays`, plus `InfectionID` if needed) and every change's `new_value` SHALL genuinely
differ from the stored string value under `values_equal`, so no float/int reformat no-op is
submitted.

**Validates: Requirements 2.5, 2.6**

Property 4: Preservation — behavior outside the bug condition is unchanged

_For any_ input where the bug condition does NOT hold (`NOT isBugCondition(X)`), the fixed
agent SHALL produce the same result as the original agent, and in all cases the deterministic
safety net (evidence verification, no-op rejection, differing-value target rejection,
duplicate warnings, `build_plan` essential-column blocking, KB-write path) SHALL continue to
reject or accept exactly as before.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

## Fix Implementation

### Area A — RECRUIT per-row essentials

**A1. `maintenance/agent/prompts.py` — `SYSTEM_PROMPT`, RECRUIT section.**
Replace the single "set every essential column" instruction with the per-study /
per-row split:

- Per-STUDY constants the proposal MUST carry, each with evidence: `Pathogen`, `Biomarker`,
  `AssayType`, `Units`, `DOI`, `IndivSpecies` (and `StudyID`).
- Per-ROW values that come from the screener's verified data source: `TimeDays`,
  `BiomarkerQuantity`, `GlobalIndivID` (and `IndivID`). The model must NOT invent example
  values or paper-quote these; it should call `get_verified_data_source` and cite the
  upstream data-source `tool_call_id` (the `locator-*`/`reader-*` id from `tool_log`) as the
  evidence, because that id always verifies. State that `recruit.build_plan` reads the
  per-row columns from the verified table through the screener's column mapping, so the
  proposal only needs to carry the per-study constants plus `DOI`/`StudyID`.

Why: this directly removes the behavior in root cause 1 and 2 — the model stops quoting the
paper for bare numbers and instead cites a verifying tool id, so `prune_unverifiable_evidence`
no longer drops the per-study constants, and the per-row values are left to `build_plan`.

**A2. `maintenance/agent/light.py` — `LIGHT_SCHEMA` and `to_proposal`.**
The light single-call path cannot currently express tool-call evidence. Add an optional
`evidence_tool_call_id` string to `LIGHT_SCHEMA` (kept flat, alongside `evidence_quote`),
and in `to_proposal` build an Evidence item with `tool_call_id` set when the model supplies
one (in addition to, or instead of, the quote-based Evidence). The per-study constants can
still use `evidence_quote`; the per-row / data-source backing uses
`evidence_tool_call_id`. `checks.link_tool_evidence` and `_evidence_ok` already accept a
`tool_call_id` in `valid_tool_ids(record)` (populated from `record["tool_log"]`, which the
demo records carry), so no checks change is needed for this to verify.

Also update `light.SYSTEM` (the light path's own system prompt) with the same per-study /
per-row split and an instruction to put a verified data-source `tool_call_id` in
`evidence_tool_call_id` for the per-row essentials, mirroring A1. `light.kb_context` already
lists the verified data source is available; extend it to surface the upstream `tool_log`
ids the model may cite (a short list, like `screening_context` does with
"UPSTREAM TOOL LOG (cite by id)"), so the light model knows which ids exist.

Why: without a tool-id field the light model is structurally forced into an unverifiable
paper quote (root cause 2). This is the minimal addition that lets the light path express
the evidence the full-graph path already can via `get_verified_data_source`.

**A3. `maintenance/agent/checks.py` — `validate`, RECRUIT-essentials check only.**
Relax the single over-strict warning. Today:

```python
missing = [c for c in needed if c not in {ch.field for ch in proposal.changes}]
if missing:
    warnings.append("RECRUIT does not set essential column(s): " + ", ".join(missing) + ...)
```

Change so that the per-row essentials (`recruit.PER_ROW`) are not counted as missing when
the recruit will be backed by `build_plan` from a verified tabular source, i.e. when BOTH:

1. the per-study constants are present as evidence-backed changes (after pruning,
   `validate` sees the surviving changes), AND
2. a verified tabular source exists for this record
   (`recruit.tabular_series(record)` returns at least one series).

Concretely: compute `missing` as today, then drop from `missing` any column in
`recruit.PER_ROW` when a verified tabular source is present; only warn if what remains is
non-empty, OR if there is neither a verified source nor the per-study constants. A recruit
with neither the constants nor a data source still warns exactly as before.

This is the **least-invasive** relaxation: it narrows one warning in one safe case and
changes nothing else. It does NOT weaken `recruit.build_plan`, which independently re-checks
every essential column against the actual rows it builds ("Essential column(s) with no
value ...") and blocks a recruit that truly lacks a value. So the deterministic guarantee
that rows are never added without essentials is unchanged — the warning was redundant with,
and stricter than, `build_plan`'s authoritative check.

Justification against the constraint: the constraint allows relaxing "the single over-strict
RECRUIT-essentials gate in the specific, safe case". The safe case is precisely
"per-study constants evidenced + a verified data source present", and `build_plan` remains
the real gate. Import `recruit` lazily inside `validate` (or reference `recruit.PER_ROW` /
`recruit.tabular_series`) to avoid a module cycle; `recruit` already imports from `columns`
and `database`, not `checks`, so a one-way `checks -> recruit` reference is safe.

**A4. `recruit.py` — no logic change.** `build_plan` stays the authority for per-row values.
The design only ensures the proposal carries what `build_plan` needs: per-study constants
plus `DOI`/`StudyID`. `_constants` already skips `PER_ROW` fields and takes per-study values
from the proposal's changes; `build_plan` already fills `GlobalIndivID`, `TimeDays`,
`BiomarkerQuantity`, `IndivID` from the verified table. No duplication is introduced.

### Area B — NO_ACTION for already-present papers

**B1. `maintenance/agent/light.py` — `kb_context` and `SYSTEM`.**
`kb_context` already computes rows-with-this-DOI and matched-study rows. Strengthen the
signal: when the DOI count is greater than zero (or a matched study has rows), add an
explicit line such as "This paper's DOI/StudyID ALREADY has N rows in the KB. The expected
action is no_action unless the paper gives a specific corrected value that differs from a
stored value." Add a matching rule to `light.SYSTEM`: when the KB already has rows for this
DOI/StudyID, NO_ACTION is expected; only propose REVISE if a specific field's paper value
differs from the stored value.

Why: this gives the early, strong signal that root cause 4 is missing, steering Case B to
NO_ACTION (Property 2a).

**B2. `maintenance/agent/light.py` — `SYSTEM`, REVISE contract.**
Reinforce the REVISE contract: target exactly ONE row by `StudyID` + `GlobalIndivID` +
`TimeDays` (plus `InfectionID` if needed); set `old_value` to the KB's stored STRING value
exactly (e.g. `'0.0'`, not `'0'`); never propose a reformat no-op. State that the KB stores
numbers as strings and that `'0'` and `'0.0'` are treated as equal, so a float/int reformat
is not a valid revise.

Why: addresses root causes 5 and 6 so a REVISE the model does propose is well-formed
(Property 2b), and discourages the reformat no-op that the deterministic check would reject.

**B3. `maintenance/agent/prompts.py` — `SYSTEM_PROMPT` REVISE section, and `SCREENING_NOTE`.**
Mirror B1/B2 for the full-graph path. The REVISE section already says "A revise is only
valid when the paper's value DIFFERS from what the KB currently stores" and "set old_value
to that row's CURRENT value exactly as the KB shows it"; add the explicit string-storage
note (`'0'` equals `'0.0'`, so a reformat is not a revise) and the single-row target rule
tied to the "one old->new edit cannot apply to differing rows" validation. Add an
instruction to call the duplicate-finding tool (`find_opkc_duplicates` /
`get_opkc_record` / `lookup_corpus`) first and prefer `no_action` when the DOI/StudyID is
already represented.

**B4. `maintenance/agent/maintain_graph.py` — `agent_node` initial prompt.**
The full-graph agent already has duplicate-finding tools and receives `SCREENING_NOTE` +
`screening_context`. Add one line to the initial human prompt directing the model to check
for existing rows for this DOI/StudyID (via its tools) and prefer `no_action` when the paper
is already present. No graph-structure change.

**B5. `maintenance/agent/verifier.py` — `VERIFIER_PROMPT`.**
Add a check that, when the current database records already represent the paper's
DOI/StudyID and no field genuinely differs, the appropriate action is `no_action`, and that
a REVISE must target a single row with a value that truly differs from the stored string.
This reinforces the contract on the independent verifier without changing deterministic
logic.

### Files and functions touched

| File | Symbol | Change |
| --- | --- | --- |
| `prompts.py` | `SYSTEM_PROMPT` (RECRUIT) | per-study vs per-row essentials split; cite data-source tool id for per-row |
| `prompts.py` | `SYSTEM_PROMPT` (REVISE), `SCREENING_NOTE` | string-exact `old_value`, `'0'`=`'0.0'` note, single-row target, prefer no_action when present |
| `light.py` | `LIGHT_SCHEMA`, `to_proposal` | add optional `evidence_tool_call_id`; build tool-id Evidence |
| `light.py` | `SYSTEM` | per-study/per-row split, tool-id for per-row, NO_ACTION-when-present, REVISE contract |
| `light.py` | `kb_context` | explicit "already has N rows -> expect no_action" line; list citable tool_log ids |
| `checks.py` | `validate` (RECRUIT-essentials warning) | do not count `recruit.PER_ROW` as missing when a verified tabular source is present |
| `maintain_graph.py` | `agent_node` initial prompt | check duplicates and prefer no_action when present |
| `verifier.py` | `VERIFIER_PROMPT` | no_action-when-present and single-differing-row REVISE check |
| `recruit.py` | — | no change (remains authority for per-row values) |

## How the fix satisfies the bug-condition and fix-checking properties

- **Property 1 (Case A recruit):** A1+A2 make the model carry the per-study constants with
  verifying evidence and cite the verified data-source `tool_call_id` for the per-row
  essentials instead of a paper quote; `prune_unverifiable_evidence` no longer drops the
  constants. A3 stops `validate` warning for the per-row essentials when a verified tabular
  source is present, so the light-path NO_ACTION/essentials block no longer fails the run.
  `recruit.build_plan` then fills `TimeDays`/`BiomarkerQuantity`/`GlobalIndivID`/`IndivID`
  from the verified table and returns an applicable plan (`plan.ok`). This yields
  `action = "recruit"`, per-row essentials sourced from verified data, per-study constants
  with valid evidence, and an applicable plan — exactly the Fix-Checking Case A property.
- **Property 2/3 (Case B):** B1/B3/B4 give the model the early, strong "already present"
  signal so it returns NO_ACTION (Property 2). When it still proposes a REVISE, B2/B3 make it
  a single-row target with a genuinely differing string value (Property 3). Where no field differs,
  the deterministic no-op/differing-value/target checks in `checks.validate` still reject a
  malformed REVISE, and with the clearer prompt the model settles on NO_ACTION rather than
  retrying the broken shape.
- **Property 4 (Preservation):** Only prompts, the light schema, and one narrowly scoped
  warning change. The relaxed warning is redundant with `build_plan`'s authoritative
  essential-column block, so no recruit is applied without essentials. All evidence,
  no-op, differing-value, duplicate, and KB-write rules are untouched, so `runAgent` and
  `runAgent'` agree for every input outside the bug condition.

## Regression Prevention

The following must remain true after the fix (map to Requirements 3.1–3.6):

- **3.1 Evidence integrity:** `quote_in_paper` and `_evidence_ok`/`valid_tool_ids` unchanged;
  a fabricated quote or a non-existent `tool_call_id` is still pruned/rejected. The new
  `evidence_tool_call_id` only lets the model *name* an id — a name not in
  `valid_tool_ids(record)` still fails verification.
- **3.2 REVISE rejection:** the no-op (`values_equal`), "old_value does not match", and
  "targeted rows hold different values" errors in `checks.validate` are unchanged and still
  fire.
- **3.3 Recruit essentials:** `recruit.build_plan`'s "Essential column(s) with no value"
  issue remains the authoritative block; the relaxed `validate` warning cannot cause rows to
  be added without essentials because `build_plan` re-checks against the actual rows.
- **3.4 Duplicate protection:** `count_duplicates`/corpus `already_in_kb` warnings in
  `validate`, and the DOI/StudyID duplicate issue in `build_plan`/`apply_plan`, are
  unchanged.
- **3.5 KB CSV safety:** no change to `apply_plan`/`apply_proposal`; the CSV is only written
  through the approved, backed-up path.
- **3.6 Legitimate REVISE:** a single-row REVISE with a truly differing value and verifiable
  evidence is still accepted and applied.

The `validate` change is guarded so it is a pure narrowing: if `recruit.tabular_series`
returns no series, the warning behaves exactly as today. The import of `recruit` into
`checks` is one-way (`recruit` does not import `checks`), so no cycle is introduced.

## Testing Strategy

### Validation Approach

Two phases: first surface the two counterexamples on the unfixed code (the reproduction
runs), then verify the fix produces an applicable recruit and a NO_ACTION, and that the
deterministic safety net still rejects malformed proposals. Deterministic changes
(`checks.validate`, `light.to_proposal`, `light.LIGHT_SCHEMA`) get unit tests; prompt-only
changes are exercised through the reproduction runs and a scripted-model unit test.

### Exploratory Bug Condition Checking

**Goal:** confirm the root causes on the unfixed code before changing it.

**Test Plan:** run the two reproduction commands on the current code and observe the failure
signatures; add deterministic unit tests that reproduce the two check behaviors without an
LLM.

**Test Cases:**
1. **RECRUIT drop + essentials warning (unfixed):** build a recruit proposal whose per-row
   fields carry only paper-quote evidence that is not in the paper text; assert
   `checks.validate` warns "RECRUIT does not set essential column(s): ... TimeDays,
   BiomarkerQuantity ..." after pruning (will reproduce on unfixed code).
2. **REVISE no-op `'0.0'`->`'0'` (unfixed):** build a REVISE targeting a row whose stored
   value is `'0.0'` with `new_value='0'`; assert `checks.validate` reports the no-op error
   (confirms `values_equal` numeric behavior).
3. **REVISE differing-rows (unfixed):** build a REVISE whose target matches rows holding
   different values; assert the "targeted rows hold different values" error.
4. **Light path cannot cite a tool id (unfixed):** assert `LIGHT_SCHEMA` has no tool-id
   field and `to_proposal` sets `tool_call_id=None` on all Evidence, so a data-source value
   can only be a paper quote.

**Expected Counterexamples:** per-row recruit changes pruned then the essentials warning;
no-op and differing-value REVISE errors; no tool-id field in the light schema.

### Fix Checking

**Goal:** for all inputs where the bug condition holds, the fixed code produces the expected
behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) AND kbRowsFor(input.doi, input.studyId) = 0 DO
  result := runAgent_fixed(input)
  ASSERT result.action = "recruit"
     AND perRowEssentials_sourced_from_verified_data(result)
     AND perStudyConstants_have_valid_evidence(result)
     AND build_plan(result).ok
END FOR

FOR ALL input WHERE isBugCondition(input) AND kbRowsFor(input.doi, input.studyId) > 0 DO
  result := runAgent_fixed(input)
  ASSERT result.action = "no_action"
     OR (result.action = "revise"
         AND targetsSingleRow(result)
         AND everyChangeDiffersFromStoredStringValue(result))
END FOR
```

### Preservation Checking

**Goal:** for all inputs where the bug condition does NOT hold, the fixed code produces the
same result as the original.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT runAgent_original(input) = runAgent_fixed(input)
END FOR
```

**Testing Approach:** property-based testing is preferred for preservation because it covers
many `checks.validate` inputs automatically and catches edge cases a few unit tests would
miss. Observe behavior on the current code first, then assert the fixed code matches.

**Test Cases:**
1. **No verified source still warns:** a recruit with per-study constants but no verified
   tabular source still produces the essentials warning (the relaxation does not apply).
2. **No-op / differing-value REVISE still rejected:** the Phase-1 cases 2 and 3 still error
   after the fix.
3. **Duplicate recruit still warned:** a recruit for an existing DOI/StudyID still warns and
   `build_plan`/`apply_plan` still block.
4. **Legitimate single-row REVISE still accepted:** a REVISE with a truly differing value
   and verifiable evidence still validates.

### Unit Tests

- `checks.validate` RECRUIT-essentials relaxation: with a verified tabular source in the
  record and per-study constants present, `recruit.PER_ROW` columns are not warned; with no
  verified source, they are warned as before.
- `light.to_proposal`: an `evidence_tool_call_id` produces an Evidence with that
  `tool_call_id`; an unknown id still fails `checks.validate` evidence verification.
- `columns.values_equal` numeric equality for `'0'`/`'0.0'` (guards the no-op rule).
- `recruit.build_plan` on a verified-source record yields `plan.ok` with per-row columns
  filled from the table, given per-study constants in the proposal.

### Property-Based Tests

- Generate recruit proposals with random subsets of per-study constants, with and without a
  verified tabular source, and assert the warning fires iff per-row essentials remain
  missing AND no verified source is present.
- Generate REVISE proposals with random numeric string pairs and assert `values_equal`-equal
  pairs are always rejected as no-ops.

### Integration Tests — re-run the two reproduction commands

Run from `maintenance/` with provider `openai`, `gpt-4o-mini`, against the real KB:

- **Failure 1 (RECRUIT):**
  ```
  python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 \
    --mode full --provider openai --interactive --paper 10.7554/elife.81849
  ```
  Expect: `ACTION=recruit` whose per-row essentials come from the verified table, per-study
  constants carry verifying evidence, `build_plan` returns an applicable plan, and the run no
  longer fails on "RECRUIT does not set essential column(s)". The KB CSV is written only via
  the approved, backed-up path (or left unchanged if the reviewer rejects).
- **Failure 2 (NO_ACTION):**
  ```
  python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 \
    --mode full --provider openai --interactive --paper 10.1126/science.abi5273
  ```
  Expect: `ACTION=no_action` (treated as success, index status `kb_no_change`), with no
  malformed REVISE retried to exhaustion.

Both runs must leave `maintenance/data/kb/opkc.csv` unmodified except through the approved,
backed-up apply path.
