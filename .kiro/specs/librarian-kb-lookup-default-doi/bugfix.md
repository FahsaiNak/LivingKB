# Bugfix Requirements Document

## Introduction

The KB Librarian establishes the `kb_relation` fact by calling the `kb_lookup` tool, which requires a single `query` argument (the paper DOI). In the ReAct loop that drives the librarian (`_react` in `agents/screening/core/steps.py`), gpt-4o-mini repeatedly chooses the `kb_lookup` action with empty args `{}`. Each empty call returns the argument-nudge error introduced by the earlier `screener-tool-arg-error-nudge` fix, so the lookup never executes, `kb_relation` is never supported by a valid tool reference, and the verifier/gate escalate the paper to `pending_recovery`.

A captured run demonstrates the defect and proves the data was always available:

- Evidence run: `desk/runs/test2/10_1038_s41564_022_01105_z/screening.json`
- The three deciding librarian calls all go out with empty args and fail:
  - `librarian-0-1` — `args:{}` → `{"error":"kb_lookup requires \`query\`: retry the kb_lookup call supplying a value for \`query\`."}` (tool_log at ~line 3909)
  - `librarian-1-1` — `args:{}` → same nudge error (~line 7965)
  - `librarian-2-1` — `args:{}` → same nudge error (~line 8327)
- In the SAME run, the provenance path calls the identical tool correctly and succeeds every time it is invoked with the DOI:
  - `librarian-provenance-0-20-1`, `-0-22-1`, `-1-26-1`, `-1-28-1`, `-2-34-1`, `-2-37-1` — all `args:{"query":"10.1038/s41564-022-01105-z"}` → succeed (`record_count` present, relation resolves to "new"). First at ~line 7730.
- Consequences recorded in the run:
  - `kb_relation` fact value is `"unknown"` citing failed `librarian-2-1` (facts block ~line 85).
  - `review_reasons` includes `unsupported_facts` for `kb_relation` (~line 50).
  - trace: `verifier: ... UNSUPPORTED kb_relation: tool call librarian-2-1 missing or failed` (~line 9494) and `gate: ESCALATE: ... unsupported after re-plans: kb_relation ...` (~line 9496).
  - Final `status: "pending_recovery"`.

The DOI is already known to the system. In `owner_step` (steps.py ~line 192) the librarian's task string is built as `f"Paper: {p['meta']['title']} (DOI {p['meta']['doi']})"`, and the provenance path passes the exact same value: `kb.call('kb_lookup',{'query':paper['meta']['doi']})` (`agents/screening/core/provenance.py`, `resolve_provenance`). The model simply fails to copy the DOI into `args` on the deciding call, and the nudge has not changed that behavior for gpt-4o-mini.

The chosen fix: when the librarian issues a `kb_lookup` with a missing or empty `query`, default the `query` to the paper DOI (`paper['meta']['doi']`) so the lookup executes and `kb_relation` can be grounded, mirroring the provenance path. The existing nudge-on-error behavior must remain for all other tools and for cases where no DOI default applies.

### Code paths grounded in the repository

- `agents/screening/core/steps.py`
  - `_react` (~lines 148–171): minimal ReAct loop; each turn the model chooses `action` and `args` via `ctx.llm.complete(...)`, then dispatches `box.call(action, args)`. Receives `p` (the paper), so `p['meta']['doi']` is in scope here.
  - `owner_step` (~lines 174–213): builds the librarian `ToolBox` and the task string that already contains the DOI; calls `_react`.
- `agents/screening/core/tools.py`
  - `ROLE_TOOLS["librarian"] = ["kb_lookup", "schema_vocabulary"]` (~line 30).
  - `ToolBox.call` (~lines 64–96): dispatch; already holds `self.paper` and `self.agent`; on `TypeError` with a missing required arg it emits the nudge via `missing_required` (the `screener-tool-arg-error-nudge` behavior).
  - `ToolBox._t_kb_lookup(self, query)` (~line 207): requires exactly one argument `query`; offline uses `kb.lookup`, with-backend delegates to the backend.
- `agents/screening/core/retrieval_tools.py`
  - `PaperDataTools.kb_lookup(self, query)` (~line 173): backend path, delegates to `kb.lookup(self.tools.kb_index, query)`.
- `agents/screening/core/kb.py`
  - `lookup(path, query)`: normalizes the DOI, returns `record_count` / `matches`; `record_count == 0` is what the provenance path reads as the "new" relation.
- `agents/screening/core/provenance.py`
  - `resolve_provenance`: the working provenance path, `kb.call('kb_lookup',{'query':paper['meta']['doi']})`, using `ToolBox(paper,'librarian',...)` — the same agent role and the same DOI value a default would supply.

### Insertion-point evaluation (to be finalized in design)

Two candidate locations, as requested:

- **(a) In `_react`/`owner_step` for the librarian, before dispatching `kb_lookup`.** `_react` has `p` in scope, so it could rewrite `args` to `{"query": p['meta']['doi']}` when the librarian action is `kb_lookup` and `query` is missing/empty. Pros: keeps `ToolBox` role-agnostic. Cons: `_react` is shared by every owner and by the `defend` path; adding tool-specific, role-specific argument rewriting into the generic loop widens its responsibility and risks affecting other owners' turns; the ReAct loop guard keys on `(action, args)` so rewriting args there interacts with repeat detection.
- **(b) In the `kb_lookup` dispatch, defaulting an empty `query` to the paper DOI when the caller is the librarian.** `ToolBox` already holds `self.paper` and `self.agent`, so the default is local to the one tool and one role. Pros: narrowest change, co-located with the tool, mirrors exactly what the provenance path already passes (`self.paper['meta']['doi']`), and the provenance librarian path is unaffected because it always supplies a non-empty `query`. Cons: the default lives in the tool dispatch rather than in the agent loop; must be scoped so it only applies to the librarian's `kb_lookup` and only when `query` is missing/empty, leaving the nudge intact for every other tool and for any future librarian tool.

**Recommendation:** Option (b) — default an empty/missing `query` to `self.paper['meta']['doi']` within the librarian `kb_lookup` dispatch. It is the narrowest viable change, is co-located with the tool, reuses the exact DOI value the provenance path already uses successfully, and leaves the nudge-on-error behavior untouched for all other cases. Design will finalize the precise scoping (librarian role + `kb_lookup` + empty `query`) and confirm it applies before the `TypeError`/nudge branch is reached.

## Bug Analysis

### Current Behavior (Defect)

When the librarian's ReAct loop issues the deciding `kb_lookup` call, gpt-4o-mini supplies empty args and the call fails instead of looking up the DOI.

1.1 WHEN the librarian issues a `kb_lookup` action with an empty or missing `query` argument THEN the system returns the argument-nudge error (`kb_lookup requires \`query\`: ...`) and performs no lookup
1.2 WHEN every deciding `kb_lookup` call across the original run and recovery re-plans is issued with empty `query` THEN the system never produces a valid tool reference for `kb_relation`, so `kb_relation` resolves to `unknown` (cited to the failed call) and remains unsupported
1.3 WHEN `kb_relation` is unsupported after re-plans THEN the verifier records `UNSUPPORTED kb_relation: tool call <id> missing or failed` and the gate escalates (`unsupported after re-plans: kb_relation`), leaving the paper at `pending_recovery`

### Expected Behavior (Correct)

The deciding `kb_lookup` call executes using the paper DOI the system already knows, exactly as the provenance path does.

2.1 WHEN the librarian issues a `kb_lookup` action with an empty or missing `query` argument THEN the system SHALL default `query` to the paper DOI (`paper['meta']['doi']`) and execute the lookup, returning the same successful result the provenance path obtains for that DOI
2.2 WHEN the defaulted `kb_lookup` executes for a paper absent from the KB (e.g. `record_count` 0) THEN the system SHALL produce a valid tool reference that grounds `kb_relation` as `new`, so `kb_relation` is no longer reported as unsupported for a missing-argument reason
2.3 WHEN the librarian's `kb_lookup` is grounded by the defaulted call THEN the verifier and gate SHALL derive `kb_relation` and the paper label from the real lookup result rather than escalating on `unsupported after re-plans: kb_relation`

### Unchanged Behavior (Regression Prevention)

The existing nudge behavior, the working provenance path, and label/relation derivation stay the same; only the deciding call now actually executes.

3.1 WHEN a non-librarian tool, or any tool other than `kb_lookup`, is called with a missing required argument THEN the system SHALL CONTINUE TO return the actionable argument-nudge error introduced by `screener-tool-arg-error-nudge`
3.2 WHEN the librarian issues a `kb_lookup` with a non-empty `query` already supplied (including the provenance path's `kb.call('kb_lookup',{'query':paper['meta']['doi']})`) THEN the system SHALL CONTINUE TO use that supplied `query` and return the same result as today
3.3 WHEN a `kb_lookup` executes with a given DOI THEN the system SHALL CONTINUE TO derive the same `kb_relation` value and label from the result (e.g. `record_count` 0 → `new`), unchanged except that the deciding call now runs
3.4 WHEN the paper is missing the `IndivSpecies` necessary field THEN the system SHALL CONTINUE TO treat that as a separate screening-policy matter, unaffected by this fix (out of scope)
3.5 WHEN model selection would otherwise occur (gpt-4o vs gpt-4o-mini) THEN the system SHALL CONTINUE TO select models exactly as before; this fix does not change tiering or model choice

## Bug Condition and Property

### Bug Condition

```pascal
FUNCTION isBugCondition(X)
  INPUT: X of type ToolCall  // a tool dispatch within the screening run
  OUTPUT: boolean

  // The librarian's kb_lookup is dispatched with no usable query argument.
  RETURN X.agent = "librarian"
     AND X.tool  = "kb_lookup"
     AND (X.args.query is ABSENT OR trim(X.args.query) = "")
END FUNCTION
```

### Property: Fix Checking

```pascal
// For every buggy dispatch, the lookup runs against the paper DOI and succeeds.
FOR ALL X WHERE isBugCondition(X) DO
  result ← call'(X)                       // F' = fixed dispatch
  ASSERT result.query  = paper.meta.doi    // query defaulted to the known DOI
  ASSERT no_argument_error(result)         // no "requires `query`" nudge
  ASSERT result = kb_lookup(paper.meta.doi) // same result the provenance path gets
END FOR
```

### Property: Preservation Checking

```pascal
// Every non-buggy dispatch behaves exactly as before the fix.
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT F(X) = F'(X)
END FOR

// In particular this preserves:
//  - the argument-nudge for any other tool / role called with a missing required argument
//  - the provenance kb_lookup path, which always supplies a non-empty query
//  - kb_relation and label derivation from a given kb_lookup result
```

**Key definitions**

- **F** — the current (unfixed) tool dispatch: an empty librarian `kb_lookup` query produces the nudge error and no lookup.
- **F'** — the fixed dispatch: an empty librarian `kb_lookup` query is defaulted to `paper['meta']['doi']` and the lookup executes.
- **Counterexample (from the captured run)** — `librarian-2-1` with `args:{}` returns the nudge error; `librarian-provenance-2-34-1` with `args:{"query":"10.1038/s41564-022-01105-z"}` succeeds in the same run, so `F'(librarian-2-1)` must equal that successful provenance result.
