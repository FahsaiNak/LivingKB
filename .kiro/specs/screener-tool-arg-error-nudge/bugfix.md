# Bugfix Requirements Document

## Introduction

The screener agent's `ToolBox` dispatcher returns a bare, non-actionable error when a tool is
called with a missing required argument. In `agents/screening/core/tools.py`, `ToolBox.call()`
invokes the matched `_t_<tool>` method via `fn(**args)` and, on failure, catches the raw Python
`TypeError` and returns `{"error": f"bad arguments: {e}"}` (lines 50-52). The resulting message
(e.g. `bad arguments: ToolBox._t_kb_lookup() missing 1 required positional argument: 'query'`)
names the Python-level cause but does not tell the model which argument to supply or how to
retry. Weaker models such as gpt-4o-mini intermittently emit tool calls with empty args `{}`;
faced with the unhelpful error they repeat the identical empty-args call, so the deciding tool
result is never produced.

In an actual run this caused `kb_lookup` to be called with `{}` three times (original run plus
two recovery re-plans), each returning the bare error. Because `kb_relation` never received a
valid tool result, the verifier flagged `UNSUPPORTED kb_relation`, the end gate escalated, and
the decision remained `pending_recovery` — even though the same `kb_lookup` tool succeeded when
later called with `args:{"query":"..."}` and correctly returned `record_count: 0`. The same
missing-argument failure class also hit `read_section` (empty args), `list_repo_files` (empty
args), and other tools whose `_t_` methods declare required positional parameters.

The fix applies the same nudge-on-error pattern already used for structured-output recovery in
`agents/screening/core/llm.py`: when a tool is called with a missing required argument, the
dispatcher returns an actionable message that names the missing argument(s) and the tool, so any
model (not only gpt-4o-mini) can correct the call on retry.

## Bug Analysis

### Current Behavior (Defect)

When a screener tool is dispatched through `ToolBox.call()` with one or more required arguments
missing, the dispatcher surfaces the raw Python `TypeError` text and the model repeats the same
empty-args call.

1.1 WHEN `ToolBox.call(name, args)` invokes a `_t_<name>` method whose required positional argument is missing (e.g. `kb_lookup` called with `args == {}`) THEN the system returns `{"error": "bad arguments: ToolBox._t_kb_lookup() missing 1 required positional argument: 'query'"}`, a message that does not name the tool in model-facing terms or tell the model what to pass.
1.2 WHEN the model receives that bare error in the ReAct transcript THEN the model re-emits the identical empty-args tool call on the next step and across recovery re-plans, so the required tool result is never produced.
1.3 WHEN a required-argument tool (`kb_lookup`, `read_section`, `list_repo_files`) is never satisfied because every attempt used empty args THEN the verifier marks the dependent fact unsupported (e.g. `UNSUPPORTED kb_relation: tool call ... missing or failed`) and the end gate escalates the decision to `pending_recovery` even when the data needed to answer the fact is available.

### Expected Behavior (Correct)

The dispatcher returns an actionable missing-argument error that names the offending tool and the
specific missing argument(s) and instructs the model to retry with those argument(s) supplied.

2.1 WHEN `ToolBox.call(name, args)` invokes a `_t_<name>` method whose required argument is missing THEN the system SHALL return an error result that names the tool, names each missing required argument, and tells the model to retry supplying that argument (e.g. for `kb_lookup`: an error stating `kb_lookup` requires `query` and to retry with that argument, such as the paper DOI).
2.2 WHEN the model receives the actionable missing-argument error THEN the error SHALL give the model enough information to re-issue the call with the required argument populated on a subsequent step, rather than repeating the empty-args call.
2.3 WHEN the missing-argument error is produced THEN the system SHALL apply this behavior for every required-argument screener tool dispatched through `ToolBox.call()` (including `kb_lookup`, `read_section`, and `list_repo_files`) regardless of which model emitted the call.

### Unchanged Behavior (Regression Prevention)

3.1 WHEN a tool is called with all required arguments supplied (e.g. `kb_lookup` with `args:{"query":"10.1038/..."}`) THEN the system SHALL CONTINUE TO dispatch the call to the `_t_<name>` method and return its normal result (e.g. KB lookup returning `record_count: 0`).
3.2 WHEN a requested tool is not available to the calling agent or does not exist THEN the system SHALL CONTINUE TO return the existing `{"error": "tool '<name>' not available to <agent>"}` result.
3.3 WHEN a tool raises a `TypeError` for a reason other than a missing required argument (e.g. an unexpected keyword argument or a type error inside the tool body) THEN the system SHALL CONTINUE TO surface an error result for that failure rather than masking it as success.
3.4 WHEN a tool executes successfully THEN the system SHALL CONTINUE TO append the call entry (`id`, `agent`, `tool`, `args`, `result`) to `self.calls` and return it unchanged.
3.5 WHEN resolving a missing-argument fix THEN the system SHALL NOT loosen the IndivSpecies evidence rule and SHALL NOT change model selection (gpt-4o vs gpt-4o-mini), as both are out of scope.

## Bug Condition Derivation

**Key definitions:**
- **F**: `ToolBox.call` as it exists before the fix.
- **F'**: `ToolBox.call` after the fix.

```pascal
FUNCTION isBugCondition(X)
  INPUT: X = (name, args) dispatched through ToolBox.call
  OUTPUT: boolean

  // True when the tool exists and is permitted for the agent,
  // but the supplied args omit a required positional argument of _t_<name>.
  RETURN toolExistsForAgent(X.name, agent)
         AND calling _t_<X.name>(**X.args) raises TypeError
             caused by a MISSING required argument
END FUNCTION
```

```pascal
// Property: Fix Checking - actionable missing-argument error
FOR ALL X WHERE isBugCondition(X) DO
  result ← F'(X).result
  ASSERT result has an "error"
     AND error names the tool X.name
     AND error names each missing required argument
     AND error instructs the model to retry supplying that argument
END FOR
```

```pascal
// Property: Preservation Checking - unchanged for non-buggy inputs
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT F(X) = F'(X)
END FOR
```
