# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Non-Actionable Missing-Argument Error
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug on the UNFIXED `ToolBox.call` in `agents/screening/core/tools.py`
  - **Scoped PBT Approach**: Scope the property to the concrete required-argument tools that reproduce the bug: `kb_lookup`/`query` (role `librarian`), `read_section`/`name` (role `reader`), `list_repo_files`/`url` (role `locator`)
  - Add a test to `agents/screening/tests/test_core.py` following the existing ToolBox conventions: construct `ToolBox(load_paper(...), <role>, 0)` and read `box.call(<tool>, {})["result"]` (see `test_tool_evidence_must_exist_and_succeed` and `test_tools_respect_role_permissions`)
  - Assert (per Bug Condition `isBugCondition` in design) that the returned `result["error"]` names the model-facing tool, names each missing required argument, and instructs a retry supplying it
  - Run the test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS - the unfixed branch returns the bare `bad arguments: ToolBox._t_<name>() missing 1 required positional argument: '<arg>'` text, which contains neither the model-facing tool name nor a retry instruction
  - Document the counterexamples found (e.g. `kb_lookup` with `{}` -> `bad arguments: ... missing 1 required positional argument: 'query'`; `read_section` with `{}` -> `... 'name'`; `list_repo_files` with `{}` -> `... 'url'`)
  - Mark task complete when the test is written, run, and the failure is documented
  - _Requirements: 1.1, 2.1, 2.2, 2.3_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Unchanged for Non-Buggy Dispatches
  - **IMPORTANT**: Follow observation-first methodology - observe behavior on UNFIXED code, then assert it
  - Add tests to `agents/screening/tests/test_core.py` using the same `ToolBox(load_paper(...), role, attempt)` convention
  - Observe and capture the UNFIXED results for dispatches where `isBugCondition` is false, then assert the fixed dispatcher matches:
    - Valid dispatch: `ToolBox(load_paper("p1"), "locator", 0).call("list_repo_files", {"url": "https://github.com/example-lab/ferret-shedding"})["result"]` returns its normal result (not an error); `kb_lookup` with `{"query": "..."}` dispatches and returns its normal result (Requirement 3.1)
    - Unavailable-tool error unchanged: `ToolBox(load_paper("p1"), "librarian", 0).call("read_section", {"name": "Methods"})["result"]` still returns `{"error": "tool 'read_section' not available to librarian"}` (mirrors `test_tools_respect_role_permissions`) (Requirement 3.2)
    - Other-`TypeError` unchanged: a call carrying an unexpected keyword argument (no required arg missing) still returns a `bad arguments: ...` error and is NOT reframed as a missing-argument nudge nor masked as success (Requirement 3.3)
    - `self.calls` logging unchanged: after any call, `box.calls[-1]` has `id` in the `"{agent}-{attempt}-{n}"` form and the keys `agent`, `tool`, `args`, `result`, and `box.calls` grows by exactly one entry per call, for both the valid and nudged paths (Requirement 3.4)
  - Prefer property-based generation over `(role, tool)` pairs from `ROLE_TOOLS` and random argument subsets where it strengthens the guarantee; fixed cases are acceptable where they match existing test style
  - Run the tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms the baseline behavior to preserve)
  - Mark task complete when the tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [x] 3. Fix non-actionable missing-argument error in ToolBox dispatch

  - [x] 3.1 Add the `missing_required` helper and wire it into the dispatch
    - In `agents/screening/core/tools.py`, add `import inspect` alongside the existing `csv`, `io`, `json`, `re` imports
    - Add a module-level `missing_required(fn, args)` helper that returns the ordered list of required parameter names absent from `args`: iterate `inspect.signature(fn).parameters.values()`, treat a parameter as required when `param.default is inspect.Parameter.empty` and `param.kind` is `POSITIONAL_OR_KEYWORD` or `POSITIONAL_ONLY` (ignoring `self` via the bound method, `*args`/`**kwargs`, and keyword-only/defaulted params), and return `[p.name for p in required if p.name not in args]`
    - Rework the `except TypeError as e` branch in `ToolBox.call` to classify the failure: compute `missing = missing_required(fn, args)`; if `missing` is non-empty return an actionable error whose text names the model-facing tool `name`, names each missing argument, and instructs the model to retry supplying it; if `missing` is empty, preserve the current `{"error": f"bad arguments: {e}"}` so other `TypeError`s surface unchanged
    - Leave the `ROLE_TOOLS`/`getattr` availability check and its `not available` message, the `result = fn(**args)` dispatch, and the construction/append of `entry` to `self.calls` untouched
    - _Bug_Condition: isBugCondition((name, args)) where _t_<name>(**args) raises TypeError caused by a missing required argument_
    - _Expected_Behavior: error names the tool, names each missing required argument, and instructs a retry supplying it (Property 1)_
    - _Preservation: Preservation Requirements from design - valid dispatch, unavailable-tool error, other TypeErrors, self.calls logging_
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.2, 3.3, 3.4_

  - [x] 3.2 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Actionable Missing-Argument Error
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior; when it passes it confirms the fix
    - **EXPECTED OUTCOME**: Test PASSES - the error for `kb_lookup`/`read_section`/`list_repo_files` with empty args now names the tool and the missing argument with a retry instruction
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.3 Verify preservation tests still pass
    - **Property 2: Preservation** - Unchanged for Non-Buggy Dispatches
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS - valid dispatch, unavailable-tool error, other `TypeError`s, and `self.calls` logging are all unchanged (no regressions)
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [x] 4. Checkpoint - Ensure all tests pass
  - Run the screening test suite and confirm the new exploration test (now passing), the preservation tests, and the existing ToolBox tests all pass
  - Ask the user if questions arise
