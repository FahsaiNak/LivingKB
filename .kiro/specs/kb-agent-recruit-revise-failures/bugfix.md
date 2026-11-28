# Bugfix Requirements Document

## Introduction

The OPKC knowledge-base maintenance agent (`maintenance/agent/`) fails on two reproducible
scenarios when run against the real KB (89,721 rows) with provider `openai`, model
`gpt-4o-mini` for both the agent and the verifier. Both runs end with `Status=failed` and
the screening index marked `kb_agent_failed`, with zero cells changed.

1. **RECRUIT of a newly screened paper fails** because the model supplies paper-quote
   evidence for per-row numeric fields (TimeDays, BiomarkerQuantity, GlobalIndivID) that are
   not in the paper prose. The deterministic evidence check prunes those changes, and the
   recruit then fails the "RECRUIT does not set essential column(s)" check, even though those
   per-row essentials are supposed to come from the screener's verified data source (via
   `recruit.build_plan`), not from the proposal's example values.

2. **A paper already present in the KB produces a REVISE instead of NO_ACTION.** The KB
   already holds 18,136 rows for the paper's DOI/StudyID, so the correct action is
   `no_action`. Instead the model fabricates a malformed REVISE: float-vs-int no-ops
   (`'0.0'` -> `'0'`), identical old/new values, and single targets that select many rows
   holding different values. Validation rejects every change and the agent retries the same
   broken shape until it runs out of attempts.

Both failures are in the agent's reasoning, prompting, tool-contract guidance, and
supporting deterministic logic. The fix is confined to `maintenance/agent/` (`prompts.py`,
`light.py`, `checks.py`, `recruit.py`, `maintain_graph.py`, `verifier.py`). The real KB CSV
must not be changed, and the existing deterministic validation rules must remain as the
safety net.

### Environment

- Working tree: `maintenance/` package, code under `maintenance/agent/`.
- KB: the real OPKC CSV, 89,721 rows (`maintenance/data/kb/opkc.csv`). Must not be modified.
- Provider/model: `openai`, `gpt-4o-mini` for both agent (`KB_MODEL`) and verifier
  (`KB_VERIFIER_MODEL`).
- Run path: `--mode full --provider openai --interactive`, which uses the light single-call
  path (`agent/light.py` `run_light` -> `openai_ask` -> `checks.validate`).
- Both failures observed consistently across two separate runs.

### Reproduction — Failure 1 (RECRUIT)

```
python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 \
  --mode full --provider openai --interactive --paper 10.7554/elife.81849
```

- Screening label: `DE` (new data), review `auto_accepted`.
- Observed: `Status=failed`, `ACTION=recruit`, confidence 0.9. Surviving changes:
  Pathogen, Biomarker, AssayType, DOI, IndivSpecies. Dropped (unverifiable evidence):
  TimeDays, BiomarkerQuantity, Units, GlobalIndivID. Then "RECRUIT does not set essential
  column(s): TimeDays, BiomarkerQuantity, Units, GlobalIndivID." Verifier not approved.
  Net effect: 0 cells changed; index marked `kb_agent_failed`.

### Reproduction — Failure 2 (REVISE vs NO_ACTION)

```
python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 \
  --mode full --provider openai --interactive --paper 10.1126/science.abi5273
```

- Screening label: `DE` (new data), review `auto_accepted`. KB already contains 18,136 rows
  for this DOI/StudyID.
- Observed: `Status=failed`, `ACTION=revise`, confidence 0.9. Proposed changes are float/int
  no-ops (`'0.0'`->`'0'`), identical values, and single targets matching many rows with
  differing values. Validation errors ("Change has no evidence_ids", "No-op", "old_value does
  not match the KB value"); verifier flags 18,136 existing rows as potential duplicates.
  Net effect: 0 cells changed; index marked `kb_agent_failed`.

## Bug Analysis

### Current Behavior (Defect)

Failure 1 — RECRUIT drops essential per-row fields:

1.1 WHEN a newly screened paper (label DE) with a verified individual-level data source and
no existing KB rows is processed, AND the model attaches paper-"quote" evidence to per-row
fields (TimeDays, BiomarkerQuantity, GlobalIndivID), THEN `checks.prune_unverifiable_evidence`
drops those changes because `quote_in_paper` cannot find the numeric values in the paper prose.

1.2 WHEN those per-row changes are dropped, THEN `checks.validate` emits the warning "RECRUIT
does not set essential column(s): TimeDays, BiomarkerQuantity, Units, GlobalIndivID" and the
recruit cannot proceed, even though `recruit.build_plan` is designed to read those per-row
values from the screener's verified data source rather than from the proposal.

1.3 WHEN the recruit fails this way, THEN the run ends `Status=failed` with 0 cells changed
and the index marked `kb_agent_failed`, despite the paper being a valid new-data recruit.

Failure 2 — REVISE on an already-present paper:

1.4 WHEN a paper whose DOI/StudyID already has thousands of rows in the KB (18,136) is
processed, THEN the model proposes a REVISE instead of NO_ACTION, attempting to "do something"
rather than recognizing the paper is already represented.

1.5 WHEN the model proposes that REVISE, THEN it produces float-vs-int no-op changes (e.g.
`'0.0'` -> `'0'`) and identical old/new values that `values_equal`/`checks.validate` correctly
reject as no-ops, because the model treats KB numbers as values to reformat rather than
realizing the KB stores numbers as strings like `'0.0'`.

1.6 WHEN the model's REVISE target matches many rows that hold different values for a field,
THEN `checks.validate` reports "the targeted rows hold different values ... so one old->new
edit cannot apply" and "old_value does not match the KB value" for each affected change.

1.7 WHEN the proposal is rejected, THEN the agent retries the same malformed REVISE shape
until attempts are exhausted, ending `Status=failed` with 0 cells changed and the index
marked `kb_agent_failed`.

### Expected Behavior (Correct)

Failure 1 — RECRUIT succeeds using the verified data source for per-row essentials:

2.1 WHEN a newly screened paper (label DE) with a verified individual-level data source and no
existing KB rows is processed, THEN the system SHALL guide the model to evidence per-row
essential fields (TimeDays, BiomarkerQuantity, GlobalIndivID) with the upstream data-source
`tool_call_id` (which always verifies), not a paper quote, so those values are not pruned.

2.2 WHEN the proposal carries the per-study constants (Pathogen, Biomarker, AssayType, Units,
DOI, IndivSpecies) with paper or tool evidence, THEN the system SHALL NOT require the model to
enumerate every per-row value as a change, because `recruit.build_plan` reads per-row columns
(IndivID, GlobalIndivID, TimeDays, BiomarkerQuantity) from the verified data source via the
screener's column mapping.

2.3 WHEN per-row essentials are satisfied by the verified data source and per-study constants
carry valid evidence, THEN the system SHALL produce an applicable recruit plan and complete the
recruit instead of failing on "RECRUIT does not set essential column(s)".

Failure 2 — NO_ACTION for an already-present paper:

2.4 WHEN a paper whose DOI/StudyID already has rows in the KB is processed, THEN the system
SHALL give the model an early, strong signal that the paper is already represented so that it
returns NO_ACTION, which is treated as a success.

2.5 WHEN the model nonetheless considers a REVISE, THEN the system SHALL require it to target a
single row (StudyID + GlobalIndivID + TimeDays, plus InfectionID if needed) and propose a value
that genuinely differs from the stored string value.

2.6 WHEN a proposed change's new value equals the stored value after numeric comparison (e.g.
`'0'` versus `'0.0'`), THEN the system SHALL treat it as a no-op and SHALL NOT let the model
submit a float/int reformat as a revision; the model SHALL understand the KB stores numbers as
strings such as `'0.0'`.

2.7 WHEN a paper is already fully represented and no field genuinely differs, THEN the system
SHALL settle on NO_ACTION rather than retrying a malformed REVISE until attempts are exhausted.

### Unchanged Behavior (Regression Prevention)

3.1 WHEN evidence is a paper quote that `quote_in_paper` cannot find or a `tool_call_id` that
is not a real upstream call, THEN the system SHALL CONTINUE TO reject or prune that evidence as
it does today (the deterministic safety net in `checks.py` is preserved).

3.2 WHEN a REVISE proposes a new value that already equals the KB value, references no
evidence, or targets rows holding differing values, THEN the system SHALL CONTINUE TO reject it
with the existing validation errors in `checks.validate`.

3.3 WHEN a RECRUIT genuinely lacks an essential value after per-row fields are sourced from the
verified data table, THEN the system SHALL CONTINUE TO block the recruit via
`recruit.build_plan`'s essential-column issue, so rows are never added without required values.

3.4 WHEN a recruit would duplicate a DOI/StudyID already present in the KB, THEN the system
SHALL CONTINUE TO raise the duplicate warning/issue in `checks.validate` and
`recruit.build_plan`/`apply_plan`, never adding duplicate rows.

3.5 WHEN the agent runs, THEN the system SHALL CONTINUE TO leave the real KB CSV
(`maintenance/data/kb/opkc.csv`) unmodified except through the approved, backed-up
`apply_plan`/`apply_proposal` path.

3.6 WHEN a legitimate REVISE targets a single row with a value that truly differs and carries
verifiable evidence, THEN the system SHALL CONTINUE TO accept and apply it.

## Bug Condition

**Definitions**
- **F**: the agent as it exists now (prompting, tool-contract guidance, and deterministic
  logic in `maintenance/agent/`).
- **F'**: the agent after the fix.

```pascal
FUNCTION isBugCondition(X)
  INPUT: X of type MaintenanceRun   // screened paper + current KB state
  OUTPUT: boolean

  // Case A: new-data recruit with a verified data source and no existing rows
  recruitCase := X.label = "DE"
                 AND hasVerifiedTabularSource(X)
                 AND kbRowsFor(X.doi, X.studyId) = 0

  // Case B: paper already fully represented in the KB
  alreadyPresentCase := kbRowsFor(X.doi, X.studyId) > 0

  RETURN recruitCase OR alreadyPresentCase
END FUNCTION
```

```pascal
// Property: Fix Checking — RECRUIT (Case A)
FOR ALL X WHERE isBugCondition(X) AND kbRowsFor(X.doi, X.studyId) = 0 DO
  result <- runAgent'(X)
  ASSERT result.action = "recruit"
     AND perRowEssentials_sourced_from_verified_data(result)
     AND perStudyConstants_have_valid_evidence(result)
     AND recruitPlanIsApplicable(result)
END FOR
```

```pascal
// Property: Fix Checking — NO_ACTION (Case B)
FOR ALL X WHERE isBugCondition(X) AND kbRowsFor(X.doi, X.studyId) > 0 DO
  result <- runAgent'(X)
  ASSERT result.action = "no_action"
     OR (result.action = "revise"
         AND targetsSingleRow(result)
         AND everyChangeDiffersFromStoredStringValue(result))
END FOR
```

```pascal
// Property: Preservation Checking
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT runAgent(X) = runAgent'(X)
END FOR
```
