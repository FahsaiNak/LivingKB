# Librarian kb_lookup Default DOI Bugfix Design

## Overview

The KB Librarian grounds the `kb_relation` fact by calling the `kb_lookup` tool, which takes a single `query` argument (the paper DOI). In the librarian ReAct loop (`_react` in `agents/screening/core/steps.py`), gpt-4o-mini repeatedly chooses the `kb_lookup` action with empty args `{}`. Since the `screener-tool-arg-error-nudge` fix, each empty call returns an argument-nudge error, so the lookup never runs, `kb_relation` is never backed by a valid tool reference, and the paper escalates to `pending_recovery`.

The DOI is already known to the system: `owner_step` builds the librarian task string from `p['meta']['doi']`, and the provenance path (`resolve_provenance` in `core/provenance.py`) calls the identical tool successfully with `kb.call('kb_lookup', {'query': paper['meta']['doi']})`.

The fix (option b from the approved `bugfix.md`) is the narrowest viable change: inside `ToolBox.call` dispatch, when the caller is the librarian and the `kb_lookup` `query` argument is missing or empty, default `query` to the paper's DOI (`self.paper['meta']['doi']`) so the lookup executes, exactly mirroring the provenance path. Every other tool, role, and the existing nudge-on-error behavior stay unchanged. The deciding call now runs; nothing else about relation or label derivation changes.

## Glossary

- **Bug_Condition (C)**: A tool dispatch where `agent == "librarian"` AND `tool == "kb_lookup"` AND the `query` argument is absent or blank after trimming. See `isBugCondition` below.
- **Property (P)**: For a buggy dispatch, the lookup executes against `self.paper['meta']['doi']` and returns the same result the provenance path obtains for that DOI (no argument-nudge error).
- **Preservation**: For every non-buggy dispatch, `ToolBox.call` behaves exactly as before: the argument-nudge for other tools/roles, the provenance `kb_lookup` path that always supplies a non-empty `query`, and `kb_relation`/label derivation are all unchanged.
- **ToolBox.call**: The dispatch in `agents/screening/core/tools.py` (~lines 64–96). It resolves `_t_<name>`, enforces `ROLE_TOOLS`, invokes the tool, and on a missing-argument `TypeError` emits the nudge via `missing_required`. It already holds `self.paper` and `self.agent`.
- **_t_kb_lookup(self, query)**: The KB tool (`tools.py` ~line 207) that requires exactly one argument `query`; offline it calls `kb.lookup(self.fixtures / 'kb_index.csv', query)`, with a backend it delegates to `self.backend.kb_lookup(query)`.
- **resolve_provenance**: The working provenance path (`core/provenance.py`) that calls `kb.call('kb_lookup', {'query': paper['meta']['doi']})` using `ToolBox(paper, 'librarian', ...)`; the same role and the same DOI a default would supply.
- **_react / owner_step**: The librarian ReAct loop and owner setup (`core/steps.py` ~lines 148–213). `_react`'s loop guard keys on `(action, json.dumps(args))`; the model's emitted `args` are unchanged by this fix.

## Bug Details

### Bug Condition

The bug manifests when the librarian's ReAct loop dispatches `kb_lookup` with no usable `query` argument. gpt-4o-mini emits `args: {}`, so `_t_kb_lookup(self, query)` is called with no `query`, raising a missing-argument `TypeError`, which the nudge branch converts into an error result. The lookup never runs even though the paper DOI is in `self.paper['meta']['doi']`.

**Formal Specification:**
```
FUNCTION isBugCondition(X)
  INPUT: X of type ToolCall  // a dispatch inside ToolBox.call
  OUTPUT: boolean

  RETURN X.agent = "librarian"
         AND X.tool  = "kb_lookup"
         AND (X.args.query is ABSENT OR trim(X.args.query) = "")
END FUNCTION
```

### Examples

Captured run: `desk/runs/test2/10_1038_s41564_022_01105_z/screening.json`.

- `librarian-0-1` — `args: {}` → `{"error": "kb_lookup requires \`query\`: retry the kb_lookup call supplying a value for \`query\`."}` (expected: run the lookup for `10.1038/s41564-022-01105-z` and return `record_count`).
- `librarian-1-1` and `librarian-2-1` — same empty args, same nudge error across recovery re-plans; `kb_relation` is cited to the failed `librarian-2-1` and reported `unknown`.
- Same run, provenance path: `librarian-provenance-2-34-1` — `args: {"query": "10.1038/s41564-022-01105-z"}` → succeeds (`record_count` present, relation resolves to `new`). The fixed dispatch for `librarian-2-1` must equal this successful result.
- Edge case: if `self.paper['meta']['doi']` were itself absent or blank, no default applies and the existing missing-argument nudge must still fire (the lookup must never run with an empty `query`).

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- The argument-nudge error introduced by `screener-tool-arg-error-nudge` must still fire for any non-librarian tool, any tool other than `kb_lookup`, and any case where the DOI default does not apply (missing/blank DOI).
- The provenance `kb_lookup` path, which always supplies a non-empty `query`, must return exactly the same result as today.
- `kb_relation` value and the paper label must be derived from the `kb_lookup` result exactly as today (e.g. `record_count == 0` → `new`); only the deciding call now actually executes.
- Model selection (gpt-4o vs gpt-4o-mini) and the `IndivSpecies` necessary-field handling are out of scope and unchanged.
- `self.calls` logging (id `{agent}-{attempt}-{n}`, keys `agent/tool/args/result`) is unchanged; the fix only affects the `query` value passed into `_t_kb_lookup`.

**Scope:**
All dispatches that do NOT satisfy `isBugCondition` must be completely unaffected. This includes:
- Any dispatch where `agent != "librarian"`.
- Any librarian dispatch where `tool != "kb_lookup"` (e.g. `schema_vocabulary`).
- Any `kb_lookup` dispatch that already carries a non-empty `query` (including every provenance call).
- Any librarian `kb_lookup` where the paper DOI is itself missing or blank.

The actual expected correct behavior for buggy inputs is defined in Property 1 below.

## Hypothesized Root Cause

The root cause is already confirmed by the captured run, not merely hypothesized: the model fails to copy the DOI into `args` on the deciding call, and the nudge does not change that behavior for gpt-4o-mini.

1. **Model omits the argument**: gpt-4o-mini chooses `kb_lookup` with `args: {}` on every deciding turn. The nudge error is advisory text the model does not act on.
2. **Dispatch has no fallback**: `ToolBox.call` passes `args` straight to `_t_kb_lookup(self, query)`; with no `query` it raises `TypeError` and takes the nudge branch, even though `self.paper['meta']['doi']` is available in the box.
3. **Proof the data exists**: in the same run the provenance path calls the identical tool with the DOI and succeeds every time. The data and the correct call shape were always available; only the librarian ReAct dispatch failed to supply the argument.

## Correctness Properties

Property 1: Bug Condition - Librarian kb_lookup Defaults Empty Query to Paper DOI

_For any_ dispatch where the bug condition holds (`isBugCondition` returns true) and the paper has a non-empty DOI, the fixed `ToolBox.call` SHALL default `query` to `self.paper['meta']['doi']`, execute the lookup, and return the same successful result the provenance path obtains for that DOI (no argument-nudge error), so that `kb_relation` can be grounded (e.g. `record_count == 0` → `new`).

**Validates: Requirements 2.1, 2.2, 2.3**

Property 2: Preservation - All Non-Buggy Dispatches Unchanged

_For any_ dispatch where the bug condition does NOT hold (`isBugCondition` returns false), the fixed `ToolBox.call` SHALL produce the same result as the original function, preserving the argument-nudge for other tools/roles (including a librarian `kb_lookup` whose DOI is itself missing/blank), the provenance `kb_lookup` path that supplies a non-empty `query`, and `kb_relation`/label derivation from the lookup result.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

## Fix Implementation

### Changes Required

**File**: `agents/screening/core/tools.py`

**Function**: `ToolBox.call(self, name, args)` (~lines 64–96)

**Placement and ordering (design decision):** The default is applied inside `ToolBox.call`, in the `else` branch that runs only after the role/availability check passes (i.e. after `fn is not None and name in ROLE_TOOLS[self.agent]`), and BEFORE `fn(**args)` is invoked. This ordering is deliberate:

- It runs after the availability check, so it cannot resurrect a tool the role may not call and cannot change the `"not available"` error path.
- It runs before `fn(**args)`, so a librarian `kb_lookup` with an empty `query` becomes a valid call (`query = DOI`) and never reaches the `except TypeError` nudge branch — satisfying Requirement 2.1.
- When the DOI itself is missing/blank, the default is NOT applied, so `fn(**args)` is still called with no `query`, the `TypeError` fires, and the existing nudge path runs unchanged — satisfying Requirement 2.2's edge case.

**Scoping (design decision):** The default is strictly scoped to `self.agent == "librarian"` AND `name == "kb_lookup"` AND the `query` is absent or blank. Scoping this tightly (rather than, say, defaulting any missing `query` for any tool) guarantees no other tool or role is affected and the nudge behavior is preserved everywhere else (Requirements 3.1–3.5). A future librarian tool with a `query` argument would be unaffected because the condition names `kb_lookup` explicitly.

**Safe DOI access (design decision):** The DOI is read defensively so a missing `meta` or `doi` cannot raise and cannot produce an empty-query call:
```
doi = (self.paper.get("meta") or {}).get("doi")
```
The default is applied only when `doi` is a non-empty string after `str(doi).strip()`. If `doi` is `None`/absent/blank, `args` is left untouched and the dispatch falls through to the normal (nudge) path.

**Specific changes** (illustrative, not literal final code):
1. In `ToolBox.call`, keep `args = args or {}` and the existing `fn`/`ROLE_TOOLS` availability check unchanged.
2. In the `else` branch (tool available), before the `try: result = fn(**args)`, add a single guarded block:
   - Condition: `self.agent == "librarian" and name == "kb_lookup" and not str((args.get("query") or "")).strip()`.
   - When the condition holds, compute `doi = (self.paper.get("meta") or {}).get("doi")`; if `str(doi or "").strip()` is non-empty, set `args = {**args, "query": doi}`.
   - Otherwise leave `args` unchanged.
3. Leave the `try/except TypeError` nudge block, the `entry` construction, `self.calls.append(entry)`, and the return value exactly as they are. The logged `args` will reflect the defaulted `query` (so the entry is a valid, citable call), which is the intended behavior.

**Interaction with the ReAct loop guard (design decision):** The fix lives entirely inside `ToolBox.call`. `_react` computes its repeat-detection signature from the model's emitted `action` and `args` (`json.dumps(args, sort_keys=True)`) BEFORE calling `box.call`. Because the default is applied inside `box.call` and does not mutate the model's emitted `args` object that `_react` holds, the loop guard sees the same `(kb_lookup, {})` signature it saw before. This fix does not change repeat detection: the first empty-args call now succeeds (and the model can `finish`), and a repeated identical empty-args signature is still caught by the guard as today. No change to `_react` or `owner_step` is required.

## Testing Strategy

### Validation Approach

Two phases: first surface a counterexample that demonstrates the bug on unfixed code, then verify the fix executes the lookup for buggy inputs and preserves every non-buggy dispatch. Tests follow the existing `ToolBox` conventions in `agents/screening/tests/test_core.py` (e.g. `ToolBox(load_paper("p1"), "librarian", 0).call("kb_lookup", {...})`) and the provenance conventions in `agents/screening/tests/test_data_provenance.py`.

### Existing test that must be updated (important)

`test_core.py::test_missing_required_arg_error_is_actionable` is parametrized with `("librarian", "kb_lookup", "query")` and asserts that `ToolBox(load_paper("p1"), "librarian", 0).call("kb_lookup", {})` returns an error. Paper `p1` has a non-empty DOI (`10.0000/synthetic.p1`), so after the fix that empty-args librarian `kb_lookup` will default to the DOI and SUCCEED, not error.

The fix MUST update this test so it no longer expects the librarian `kb_lookup` empty-args case to error. The correct change:
- Remove the `("librarian", "kb_lookup", "query")` row from this nudge test's parametrization (the nudge-for-other-tools behavior is still covered by the `reader`/`locator` rows and by the preservation tests).
- Move the librarian empty-args case into the new exploration test (below), where the EXPECTED behavior is now "defaults to DOI and succeeds."

No other change to the `screener-tool-arg-error-nudge` tests is needed; the `reader`/`locator` nudge rows and `test_preservation_*` cases remain valid.

### Exploratory Bug Condition Checking

**Goal**: Surface a counterexample demonstrating the bug BEFORE implementing the fix, and confirm the root cause (empty librarian `query` never executes the lookup).

**Test Plan**: Add a test in `test_core.py` that dispatches a librarian `kb_lookup` with empty args on a paper with a known DOI and asserts the lookup executed with that DOI. On UNFIXED code this FAILS (returns the nudge error); after the fix it PASSES.

**Test Cases**:
1. **Empty-args librarian lookup defaults to DOI**: `box = ToolBox(load_paper("p1"), "librarian", 0); entry = box.call("kb_lookup", {})`; assert `"error" not in entry["result"]`, assert `entry["args"]["query"] == "10.0000/synthetic.p1"`, and assert the result matches an explicit `box.call("kb_lookup", {"query": "10.0000/synthetic.p1"})` (same `record_count`/`status`). (Will fail on unfixed code.)
2. **Blank query string also defaults**: same assertion using `box.call("kb_lookup", {"query": "  "})`. (Will fail on unfixed code.)
3. **Grounding works end to end**: the resulting entry is a valid tool reference (`valid_tool_ref(entry["id"], box.calls)` is true), so `kb_relation` can cite it.

**Expected Counterexample**: on unfixed code, `box.call("kb_lookup", {})["result"]` is the nudge error and no lookup runs; the matching provenance-style call with the explicit DOI succeeds.

### Fix Checking

**Goal**: For all inputs where the bug condition holds (and the paper has a DOI), the fixed dispatch defaults `query` to the DOI and returns the provenance-equivalent result.

**Pseudocode:**
```
FOR ALL X WHERE isBugCondition(X) AND paper.meta.doi is non-empty DO
  result := ToolBox.call_fixed("kb_lookup", X.args)   // X.args.query absent/blank
  ASSERT result.args.query = paper.meta.doi
  ASSERT no_argument_error(result.result)
  ASSERT result.result = kb_lookup(paper.meta.doi)     // same as provenance path
END FOR
```

### Preservation Checking

**Goal**: For all inputs where the bug condition does NOT hold, the fixed dispatch produces the same result as the original.

**Pseudocode:**
```
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT ToolBox.call_original(X.name, X.args) = ToolBox.call_fixed(X.name, X.args)
END FOR
```

**Testing Approach**: Property-based testing fits preservation well because it exercises many non-buggy dispatches (varied roles, tools, and supplied `query` values) across the input domain and catches edge cases a few unit tests might miss. Observe the current behavior on unfixed code first, then capture it so the tests pass before and after the fix.

**Test Plan**: Reuse and extend the existing preservation tests in `test_core.py` (`test_preservation_valid_dispatch_returns_normal_result`, `test_preservation_unavailable_tool_error_unchanged`, `test_preservation_other_typeerror_still_surfaces_as_bare_error`, `test_preservation_calls_logging_unchanged`) plus the provenance tests in `test_data_provenance.py`.

**Test Cases**:
1. **Other-tool nudge preserved**: `reader`/`locator` empty-args calls still return the actionable nudge (existing `test_missing_required_arg_error_is_actionable` rows, unchanged).
2. **Provenance path preserved**: a librarian `kb_lookup` with an explicit non-empty `query` (as the provenance path sends) returns the same result as today; `test_data_provenance.py` cases that run `resolve_provenance` with a stub backend still pass unchanged (the provenance call always supplies `query`).
3. **Missing/blank DOI falls through to nudge**: with a paper whose `meta.doi` is absent or blank, a librarian `kb_lookup` with empty args STILL returns the missing-`query` nudge (the default does not apply). This guards Requirement 2.2's edge case.
4. **Unavailable-tool error unchanged**: librarian calling `read_section` still returns `{"error": "tool 'read_section' not available to librarian"}`.
5. **Logging unchanged**: each call still appends exactly one entry with id `{agent}-{attempt}-{n}` and keys `agent/tool/args/result`.

### Unit Tests

- Default applied for librarian `kb_lookup` with absent `query` and with blank `query` (paper with DOI).
- Default NOT applied when `meta` or `doi` is missing/blank (nudge still fires).
- Default strictly scoped: a non-librarian role calling any tool, and the librarian calling `schema_vocabulary`, are unaffected.
- Explicit non-empty `query` passes through unchanged (provenance equivalence).

### Property-Based Tests

- Generate dispatches over `{role ∈ roles, tool ∈ ROLE_TOOLS[role], query ∈ {absent, "", "  ", non-empty}}` and assert: the fixed result equals the original for every case that is NOT `(librarian, kb_lookup, empty)`; and for `(librarian, kb_lookup, empty)` with a DOI present, the result equals the explicit-DOI call.
- Generate papers with and without a `meta.doi` and assert the default applies only when the DOI is a non-empty string.

### Integration Tests

- `resolve_provenance` in `test_data_provenance.py` continues to pass with a stub backend, confirming the provenance `kb_lookup` path (explicit `query`) is unchanged and `kb_relation`/coverage derivation is unaffected.
- A librarian `owner_step`-style flow (or a focused `_react`-level check) where the model emits `kb_lookup` with `{}` now yields a valid, citable lookup so `kb_relation` is grounded (e.g. `record_count == 0` → `new`) rather than escalating on `unsupported after re-plans: kb_relation`. The ReAct repeat-guard signature is unchanged because the model's emitted `args` are not mutated.
