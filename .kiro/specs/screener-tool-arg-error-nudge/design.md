# Screener Tool Missing-Argument Error Nudge Bugfix Design

## Overview

The screener agents reach the model through a small ReAct loop (`agents/screening/core/steps.py`, `_react`, ~lines 149-171). Each turn the model emits `{action, args}`, and the loop dispatches the action through `ToolBox.call(name, args)` in `agents/screening/core/tools.py`. When a `_t_<name>` method declares a required positional parameter (e.g. `_t_kb_lookup(self, query)`) and the model supplies `args == {}`, the call raises a Python `TypeError`. `ToolBox.call` catches it and returns `{"error": f"bad arguments: {e}"}` (lines ~50-52). That text names the Python method and the missing parameter but does not tell the model, in the tool's own vocabulary, what to pass or that it should retry. Weaker models (e.g. gpt-4o-mini) then repeat the identical empty-args call, the required tool result is never produced, and the verifier escalates the decision to `pending_recovery`.

The fix keeps the change inside `ToolBox.call`. Before dispatching, when a `TypeError` arises specifically from missing required arguments, the dispatcher computes the missing required parameters by introspecting the method signature with `inspect.signature` and returns an actionable error that names the tool, names each missing required argument, and instructs the model to retry supplying it. Every other path — valid calls, unavailable-tool errors, non-missing-argument `TypeError`s, and `self.calls` logging — is preserved exactly. The fix is applied uniformly for every required-argument tool and is model-agnostic because it lives in the shared dispatcher, mirroring the nudge-on-error recovery already used for structured output in `agents/screening/core/llm.py` (~lines 238-266).

## Glossary

- **Bug_Condition (C)**: A dispatch `(name, args)` where the tool exists and is permitted for the agent, but calling `_t_<name>(**args)` raises a `TypeError` caused by one or more missing required arguments.
- **Property (P)**: The desired behavior for C — an error result that names the tool, names each missing required argument, and tells the model to retry supplying that argument.
- **Preservation**: Every dispatch that is not C must produce exactly the result it produces today — valid calls dispatch and return their normal result, unavailable-tool errors are unchanged, other `TypeError`s still surface as errors, and `self.calls` logging is unchanged.
- **`ToolBox.call(name, args)`**: The dispatcher in `agents/screening/core/tools.py` that resolves `_t_<name>`, enforces `ROLE_TOOLS`, invokes the method, logs the call to `self.calls`, and returns the log entry.
- **`_t_<name>` method**: The bound tool implementation (e.g. `_t_kb_lookup`, `_t_read_section`, `_t_list_repo_files`). Its required positional parameters (beyond `self`) define the required tool arguments.
- **Required argument**: A parameter of `_t_<name>` with no default and kind `POSITIONAL_OR_KEYWORD` or `POSITIONAL_ONLY` (ignoring `self`, `*args`, `**kwargs`, and keyword-only parameters that have defaults).

## Bug Details

### Bug Condition

The bug manifests when the model issues a tool call that omits a required argument of the target `_t_<name>` method — most often empty `args == {}` from a weaker model. The dispatcher calls `fn(**args)`, Python raises `TypeError: ToolBox._t_kb_lookup() missing 1 required positional argument: 'query'`, and the current handler returns `{"error": f"bad arguments: {e}"}`. The returned message is not framed in the tool's model-facing name and gives no retry instruction, so the model repeats the identical empty-args call rather than correcting it. The bug condition is distinct from other `TypeError`s (unexpected keyword argument, or a type error raised inside the tool body), which are not caused by a missing required argument and must still surface as errors.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input = (name, args) dispatched through ToolBox.call
  OUTPUT: boolean

  RETURN toolExistsForAgent(input.name, agent)          // getattr(self, "_t_"+name) is not None
         AND input.name IN ROLE_TOOLS[agent]            // permitted for this role
         AND calling _t_<input.name>(**input.args)
             raises TypeError
             caused by a MISSING required argument       // not an unexpected kwarg or an internal TypeError
END FUNCTION
```

### Examples

- `kb_lookup` called with `args == {}`. Expected: an error naming `kb_lookup`, naming `query`, and telling the model to retry with that argument (e.g. the paper DOI). Actual (unfixed): `{"error": "bad arguments: ToolBox._t_kb_lookup() missing 1 required positional argument: 'query'"}`.
- `read_section` called with `args == {}`. Expected: an error naming `read_section` and its missing `name` argument with a retry instruction. Actual (unfixed): `{"error": "bad arguments: ToolBox._t_read_section() missing 1 required positional argument: 'name'"}`.
- `list_repo_files` called with `args == {}`. Expected: an error naming `list_repo_files` and its missing `url` argument with a retry instruction. Actual (unfixed): `{"error": "bad arguments: ToolBox._t_list_repo_files() missing 1 required positional argument: 'url'"}`.
- Edge case — `kb_lookup` called with `args == {"query": "10.1038/..."}` (all required args present). Expected and actual: dispatches normally and returns the tool result (e.g. `record_count: 0`); this is NOT the bug condition and must remain unchanged.
- Edge case — a tool called with an unexpected keyword argument, or a `_t_` method whose body raises `TypeError`. This is NOT a missing-required-argument case; it must continue to surface as an error, not be reframed as a missing-argument nudge and not masked as success.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Valid calls (all required arguments supplied) are dispatched to `_t_<name>` and return their normal result unchanged (Requirement 3.1).
- A tool that is not available to the agent, or does not exist, still returns `{"error": "tool '<name>' not available to <agent>"}` (Requirement 3.2).
- A `TypeError` that is NOT caused by a missing required argument (unexpected keyword argument, or an internal `TypeError` from the tool body) still surfaces as an error result and is not masked as success (Requirement 3.3).
- On a successful call, the entry `{id, agent, tool, args, result}` is still appended to `self.calls` and returned, with ids in the existing `"{agent}-{attempt}-{n}"` form (Requirement 3.4).

**Scope:**
All dispatches that do NOT satisfy the bug condition should be completely unaffected by this fix. This includes:
- Calls with every required argument present (normal dispatch).
- Calls to unavailable or non-existent tools.
- `TypeError`s arising from causes other than a missing required argument.
- The IndivSpecies evidence rule and model selection (gpt-4o vs gpt-4o-mini), which are explicitly out of scope (Requirement 3.5).

**Note:** The expected correct behavior for the bug condition itself is defined in the Correctness Properties section (Property 1).

## Hypothesized Root Cause

Based on the bug description and the traced code, the cause is a single, well-localized handler:

1. **Non-actionable error framing in `ToolBox.call`**: The `except TypeError` branch returns `{"error": f"bad arguments: {e}"}`. The string `e` is Python's internal message (`ToolBox._t_kb_lookup() missing 1 required positional argument: 'query'`). It references the private method name, not the model-facing tool name, and offers no instruction to retry with the argument supplied. This is the direct cause of the model repeating empty-args calls.
   - The dispatcher has the information needed to do better: it already holds `name` (model-facing tool name) and `fn` (the bound method), so it can introspect the method's required parameters and compare them against the supplied `args`.

2. **No distinction between missing-argument and other `TypeError`s**: The current handler treats every `TypeError` identically. A correct fix must single out the missing-required-argument case and leave all other `TypeError`s surfacing as before.

3. **Loop guard only catches exact repeats**: In `_react` (`steps.py` ~lines 157-166) the guard fires only when `(action, args)` exactly repeats the previous step. Empty-args repeats do trip it after one repeat, but the guard's remedy is to stop, not to teach the model what argument to pass — so it does not resolve the fact. The actionable error is what lets the model self-correct; this item is context, not a code change in scope.

The chosen remedy addresses cause 1 and cause 2 together inside `ToolBox.call`, using signature introspection rather than parsing the `TypeError` text (see Fix Implementation for the trade-off).

## Correctness Properties

Property 1: Bug Condition - Actionable missing-argument error

_For any_ dispatch `(name, args)` where the bug condition holds (`isBugCondition` returns true — the tool exists, is permitted, and a required argument is missing), the fixed `ToolBox.call` SHALL return a result containing an `"error"` whose text names the tool `name`, names each missing required argument, and instructs the model to retry supplying that argument; the entry SHALL still be appended to `self.calls` in the existing form.

**Validates: Requirements 2.1, 2.2, 2.3**

Property 2: Preservation - Unchanged for non-buggy dispatches

_For any_ dispatch `(name, args)` where the bug condition does NOT hold (`isBugCondition` returns false), the fixed `ToolBox.call` SHALL produce the same result as the original function, preserving normal dispatch for valid calls, the unavailable-tool error, the surfacing of other `TypeError`s as errors, and `self.calls` logging.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

## Fix Implementation

### Approach decision: introspect the signature vs. parse the TypeError

Two options were considered for distinguishing a missing-required-argument `TypeError` from other `TypeError`s and for naming the missing arguments:

- **Parse the `TypeError` message.** Match `missing N required positional argument(s): '...'` out of `str(e)`. Rejected as primary mechanism: the wording is CPython-internal and not a stable API — it has changed across Python versions, is localization/alternate-implementation sensitive, and would not catch an argument supplied as an unexpected keyword vs. a genuinely missing one. Brittle and hard to test robustly.
- **Introspect the method signature (chosen).** Before relying on the exception text, compute the tool's required parameters from `inspect.signature(fn)` and subtract the keys present in `args`. If the set of missing required parameters is non-empty, this is the bug condition; build the actionable message from the tool `name` and that set. This is robust (no string parsing), precise (it reports exactly which required names are absent), and already idiomatic here: `_react` in `steps.py` already calls `inspect.signature(getattr(box, f'_t_{name}'))` to advertise argument names to the model, so the fix reuses an established pattern.

Decision: compute missing required parameters by introspection. Keep `try/except TypeError` as the control-flow trigger (so the fix only runs when a call actually fails), but classify and describe the failure via the signature, not the exception string. If introspection finds no missing required parameter, the `TypeError` is from another cause and is surfaced as before.

### Changes Required

**File**: `agents/screening/core/tools.py`

**Function**: `ToolBox.call` (and one small private helper)

**Specific Changes**:

1. **Add `import inspect`** at the top of the module (alongside the existing `csv`, `io`, `json`, `re` imports).

2. **Add a helper to compute missing required parameters.** A module-level function (or static helper) `missing_required(fn, args)` that returns the ordered list of required parameter names absent from `args`:
   - Iterate `inspect.signature(fn).parameters.values()`.
   - A parameter is *required* when `param.default is inspect.Parameter.empty` and `param.kind` is `POSITIONAL_OR_KEYWORD` or `POSITIONAL_ONLY`. (`self` is already excluded because `fn` is the bound method; `*args`/`**kwargs` and defaulted/keyword-only params are not required.)
   - Return `[p.name for p in required if p.name not in args]`.

3. **Rework the `except TypeError` branch** in `ToolBox.call` so it classifies the failure:
   - On `TypeError`, compute `missing = missing_required(fn, args)`.
   - If `missing` is non-empty (bug condition): return an actionable error naming the tool and the missing argument(s) with a retry instruction, e.g. `{"error": f"{name} requires {quoted(missing)}: retry with {name} and supply {quoted(missing)} (for example, the paper DOI for 'query')."}`. The message MUST contain the model-facing tool `name` and each missing argument name.
   - If `missing` is empty (other `TypeError`): preserve the current behavior and return `{"error": f"bad arguments: {e}"}` so the failure still surfaces unchanged (Requirement 3.3).

4. **Leave the rest of `call` untouched**: the `ROLE_TOOLS`/`getattr` availability check and its `{"error": "tool '<name>' not available to <agent>"}` message (Requirement 3.2), the normal `result = fn(**args)` dispatch (Requirement 3.1), and the construction/append of the `entry` to `self.calls` (Requirement 3.4) are all unchanged. The nudge only replaces the message produced on a missing-argument `TypeError`.

5. **Optional, non-functional**: a concise comment pointing to the `_react` signature-introspection and the `llm.py` nudge precedent, so the shared pattern is discoverable. No behavior change.

### Sketch (illustrative, not final code)

```
# module level
def missing_required(fn, args):
    import inspect
    req = [p.name for p in inspect.signature(fn).parameters.values()
           if p.default is inspect.Parameter.empty
           and p.kind in (p.POSITIONAL_OR_KEYWORD, p.POSITIONAL_ONLY)]
    return [n for n in req if n not in args]

# inside ToolBox.call, replacing the except branch
try:
    result = fn(**args)
except TypeError as e:
    missing = missing_required(fn, args)
    if missing:
        names = ", ".join(f"`{m}`" for m in missing)
        result = {"error": f"{name} requires {names}: retry the {name} call supplying {names}."}
    else:
        result = {"error": f"bad arguments: {e}"}
```

## Testing Strategy

### Validation Approach

Two phases: first surface counterexamples that demonstrate the bug on the UNFIXED dispatcher, then verify the fix produces the actionable error for the bug condition and leaves every non-buggy dispatch unchanged. Tests live beside the existing dispatcher tests in `agents/screening/tests/` (e.g. `test_core.py`, `test_access_policy.py`), construct a `ToolBox(load_paper(...), role, attempt)` directly, and assert on the `result` dict returned by `box.call(...)` — the same conventions the current tests use.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix, confirming the root cause (non-actionable message on missing required args). If the counterexample does not reproduce, re-hypothesize.

**Test Plan**: On the UNFIXED code, call each required-argument tool with empty args through `ToolBox.call` and inspect the returned error text. Observe that it is the raw `bad arguments: ... missing ... positional argument` string, that it does not contain the model-facing tool name, and that it carries no retry instruction.

**Test Cases**:
1. **kb_lookup empty args**: `ToolBox(paper, "librarian", 0).call("kb_lookup", {})` — error is the bare `bad arguments: ...` text (will fail the new assertion on unfixed code).
2. **read_section empty args**: `ToolBox(paper, "reader", 0).call("read_section", {})` — bare error (will fail on unfixed code).
3. **list_repo_files empty args**: `ToolBox(paper, "locator", 0).call("list_repo_files", {})` — bare error (will fail on unfixed code).
4. **Out-of-the-ordinary args**: a tool called with only some of several required args present — error should name the still-missing ones (may fail on unfixed code).

**Expected Counterexamples**:
- The error does not mention the model-facing tool name or a retry instruction.
- Possible causes: the `except TypeError` branch returns Python's internal message verbatim; no classification of missing-argument vs. other `TypeError`.

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the actionable error (Property 1).

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := ToolBox.call_fixed(input.name, input.args).result
  ASSERT "error" in result
     AND input.name in result["error"]
     AND every missing required arg name in result["error"]
     AND result["error"] instructs a retry supplying that arg
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function returns the same result as the original (Property 2).

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT ToolBox.call_original(input.name, input.args) = ToolBox.call_fixed(input.name, input.args)
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation because:
- It generates many `(name, args)` dispatches across tools and roles automatically.
- It catches edge cases (partial args, unexpected kwargs, unavailable tools) that fixed unit tests might miss.
- It gives strong assurance that behavior is unchanged for every non-buggy dispatch.

**Test Plan**: Observe behavior on the UNFIXED code for valid calls, unavailable tools, and non-missing-argument `TypeError`s, then assert the fixed dispatcher matches it.

**Test Cases**:
1. **Valid call preservation**: `kb_lookup` with `{"query": "..."}` still dispatches and returns the normal result (e.g. `record_count: 0`); `list_repo_files` with a valid `url` returns `{"files": [...]}` or the existing not-found error. (Requirement 3.1)
2. **Unavailable-tool preservation**: `ToolBox(paper, "librarian", 0).call("read_section", {"name": "Methods"})` still returns `{"error": "... not available to librarian"}` (mirrors existing `test_tools_respect_role_permissions`). (Requirement 3.2)
3. **Other-TypeError preservation**: a call with an unexpected keyword argument (no required arg missing) still returns a `bad arguments: ...` error and is not reframed as a missing-argument nudge nor masked as success. (Requirement 3.3)
4. **Logging preservation**: after any call, `box.calls[-1]` has `id` in the `"{agent}-{attempt}-{n}"` form with `agent`, `tool`, `args`, `result` keys, for both the valid and the nudged paths. (Requirement 3.4)

### Unit Tests

- Missing-argument nudge for `kb_lookup`, `read_section`, `list_repo_files`: assert the error text contains the tool name and the missing argument name and a retry phrasing.
- `missing_required(fn, args)` helper: a required positional param absent returns its name; present returns empty; defaulted, keyword-only-with-default, and `**kwargs` params are never reported; a tool with several required params reports exactly the absent subset.
- Unavailable-tool error unchanged; valid call dispatches and logs normally.

### Property-Based Tests

- Over randomly chosen tool names from `ROLE_TOOLS[role]` and random subsets of their required/optional arguments: when a required argument is omitted, the error names the tool and every omitted required argument (Property 1); when all required arguments are present, the result equals the original dispatcher's result (Property 2).
- Generate assorted `args` (extra keys, wrong-typed values) and assert that non-missing-argument failures still surface as errors (Requirement 3.3) and that `self.calls` grows by exactly one well-formed entry per call (Requirement 3.4).

### Integration Tests

- Drive a `_react` loop (as in `owner_step`) with a scripted/mock LLM that first emits an empty-args `kb_lookup` then a valid one: assert the transcript carries the actionable nudge after the first step and that the second step's valid call produces a usable tool result, so the librarian fact becomes supported rather than escalating to `pending_recovery`.
- Confirm the fix is model-agnostic by exercising the same loop regardless of configured tier/model (no branch on model name), aligning with Requirement 2.3 and the out-of-scope note 3.5.
