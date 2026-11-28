# Implementation Plan

- [x] 1. Write bug condition exploration test (BEFORE implementing the fix)
  - **Property 1: Bug Condition** - Librarian kb_lookup Defaults Empty Query to Paper DOI
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected post-fix behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface a counterexample demonstrating the bug (empty librarian `query` never executes the lookup)
  - **Scoped PBT Approach**: The bug is deterministic, so scope the property to the concrete buggy cases: librarian `kb_lookup` with `{}` and with a blank `query` (e.g. `{"query": "  "}`) on a paper whose DOI is known (`p1` DOI is `10.0000/synthetic.p1`)
  - Add a test in `agents/screening/tests/test_core.py` following existing `ToolBox` conventions (`ToolBox(load_paper("p1"), "librarian", 0).call("kb_lookup", {})`)
  - Assert the EXPECTED post-fix behavior for the empty-args case: `entry = ToolBox(load_paper("p1"), "librarian", 0).call("kb_lookup", {})`; assert `"error" not in entry["result"]`, assert `"record_count" in entry["result"]`, assert `entry["args"]["query"] == "10.0000/synthetic.p1"`, and assert the result matches an explicit `box.call("kb_lookup", {"query": "10.0000/synthetic.p1"})` (same `record_count`/`status`)
  - Cover the blank-query case too: the same assertions using `box.call("kb_lookup", {"query": "  "})`
  - Run the test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS - current code returns the nudge error `{"error": "kb_lookup requires \`query\`: ..."}` instead of running the lookup (this is correct; it proves the bug exists)
  - Document the counterexample found (e.g., `ToolBox(load_paper("p1"), "librarian", 0).call("kb_lookup", {})["result"]` is the nudge error, while the explicit-DOI call succeeds)
  - Mark task complete when the test is written, run, and the failure is documented
  - _Requirements: 1.1, 2.1, 2.2, 2.3_

- [x] 2. Write preservation tests (BEFORE implementing the fix)
  - **Property 2: Preservation** - All Non-Buggy Dispatches Unchanged
  - **IMPORTANT**: Follow observation-first methodology - observe behavior on UNFIXED code for non-bug-condition cases, then capture it so the tests pass before and after the fix
  - Reuse and extend the existing preservation tests in `agents/screening/tests/test_core.py` (`test_preservation_valid_dispatch_returns_normal_result`, `test_preservation_unavailable_tool_error_unchanged`, `test_preservation_other_typeerror_still_surfaces_as_bare_error`, `test_preservation_calls_logging_unchanged`) following the same conventions
  - Capture these non-buggy behaviors that must not change:
    - Other-tool nudge preserved: `reader` (`read_section`) and `locator` (`list_repo_files`) empty-args calls still return the actionable missing-argument nudge error
    - Provenance-style explicit-query librarian call preserved: a librarian `kb_lookup` with an explicit non-empty `query` (as the provenance path sends, e.g. `{"query": "10.1038/s41467-023-41941-z"}`) returns its normal successful result unchanged
    - Missing/blank DOI falls through to nudge: with a paper whose `meta.doi` is absent or blank, a librarian `kb_lookup` with empty args STILL returns the missing-`query` nudge (the default does not apply) - guards Requirement 2.2's edge case
    - `self.calls` logging unchanged: each call still appends exactly one entry with id `{agent}-{attempt}-{n}` and keys `agent/tool/args/result`
  - **Property-based testing (recommended)**: generate dispatches over `{role, tool ∈ ROLE_TOOLS[role], query ∈ {absent, "", "  ", non-empty}}` and assert the result is unchanged for every case that is NOT `(librarian, kb_lookup, empty)`; preservation is a universal property, so PBT gives stronger guarantees than a few unit cases
  - Run the tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms the baseline behavior to preserve)
  - Mark task complete when the tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

- [x] 3. Fix librarian kb_lookup to default an empty query to the paper DOI

  - [x] 3.1 Implement the fix in `ToolBox.call`
    - File: `agents/screening/core/tools.py`, function `ToolBox.call(self, name, args)`
    - Keep `args = args or {}` and the existing `fn`/`ROLE_TOOLS` availability check unchanged
    - In the `else` branch (tool available), AFTER the availability check passes and BEFORE `try: result = fn(**args)`, add a single guarded block:
      - Condition: `self.agent == "librarian" and name == "kb_lookup" and not str((args.get("query") or "")).strip()`
      - When the condition holds, read the DOI defensively: `doi = (self.paper.get("meta") or {}).get("doi")`; if `str(doi or "").strip()` is non-empty, set `args = {**args, "query": doi}`
      - Otherwise leave `args` unchanged so a missing/blank DOI falls through to the existing `TypeError`/nudge path
    - Leave the `try/except TypeError` nudge block, the `entry` construction, `self.calls.append(entry)`, and the return value exactly as they are (the logged `args` will reflect the defaulted `query`)
    - _Bug_Condition: isBugCondition(X) = X.agent == "librarian" AND X.tool == "kb_lookup" AND (X.args.query ABSENT OR trim(X.args.query) == "")_
    - _Expected_Behavior: expectedBehavior(result) = query defaulted to self.paper['meta']['doi'], lookup executes, result equals the provenance-path result (no argument-nudge error)_
    - _Preservation: Preservation Requirements from design - nudge for other tools/roles, explicit-query provenance path, missing/blank-DOI fall-through, and self.calls logging all unchanged_
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.2, 3.3, 3.4, 3.5_

  - [x] 3.2 Verify the bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Librarian kb_lookup Defaults Empty Query to Paper DOI
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior; when it passes it confirms the lookup now executes against the DOI
    - **EXPECTED OUTCOME**: Test PASSES (confirms the bug is fixed - empty/blank librarian `kb_lookup` defaults to `10.0000/synthetic.p1` and returns a successful lookup with `record_count`)
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.3 Verify the preservation tests still pass
    - **Property 2: Preservation** - All Non-Buggy Dispatches Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions - other-tool nudge, explicit-query provenance path, missing/blank-DOI fall-through, and logging are all unchanged)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [x] 3.4 Migrate the existing nudge test for the now-succeeding librarian case
    - File: `agents/screening/tests/test_core.py`, test `test_missing_required_arg_error_is_actionable`
    - This test is parametrized with the rows `("librarian", "kb_lookup", "query")`, `("reader", "read_section", "name")`, `("locator", "list_repo_files", "url")` and asserts each empty-args call returns an error
    - After the fix, the librarian empty-args `kb_lookup` SUCCEEDS (defaults to `p1`'s DOI `10.0000/synthetic.p1`), so the `("librarian", "kb_lookup", "query")` row would make this nudge test fail
    - Remove ONLY the `("librarian", "kb_lookup", "query")` row from this test's parametrization; keep the `reader` and `locator` rows (their nudge behavior is unchanged)
    - The librarian success behavior is now covered by the new exploration test from task 1 - do not re-add a librarian error assertion here
    - Re-run `test_missing_required_arg_error_is_actionable` and confirm it passes with the remaining rows
    - _Requirements: 3.1_

- [x] 4. Checkpoint - Ensure all tests pass
  - Run the full screening test suite (`agents/screening/tests/`) and confirm it is green
  - Confirm task 1's exploration test now passes, task 2's preservation tests still pass, and the migrated `test_missing_required_arg_error_is_actionable` passes with the `reader`/`locator` rows
  - Confirm `test_data_provenance.py` still passes (provenance `kb_lookup` path with an explicit `query` is unchanged)
  - Ensure all tests pass; ask the user if questions arise
