# Qwen planning contract and repair fixes

Implement the user-approved diagnosis without weakening extraction, evidence,
source hashes or human approval. Preserve the existing uncommitted workflow work.

- [x] Pin failures with tests: stale prompt contract, absent previous proposal and
  explorer answer, opaque field errors, repeated invalid plans, recruitment rubric.
- [x] Add a compact planning context from the actual KB snapshot, shared schema
  and verified source mappings. Prefill known raw columns/metadata; only uncertain
  source meaning, constants, units and anchor remain model decisions.
- [x] Align system/proposal/schema descriptions; include the output schema and
  worked binding shapes. Distinguish source units from canonical output units.
- [x] Aggregate field-specific mapping errors. Repair the previous plan directly
  with existing evidence and stop repeated invalid plans. Bound real tool rounds.
- [x] Verify recruitment and revision with different obligations, explicit shared
  field definitions and actual candidate operations/provenance.
- [x] Run focused/full regressions and repeat local qwen3:8b inference on private
  empty targets, stopping before approval. Record actual outcomes, call count and
  limitations. Active KB and original backup must stay unchanged.

No vision implementation, model download, source reacquisition or real KB write.


Implementation ruling: prompt-only repair still allowed a null extraction plan.
Verified table mode therefore uses a required discriminated TableDecision for five
semantic field choices; code builds the existing KBChangeProposal/ExtractionPlan.
The saved public proposal and strict application boundary remain unchanged.

Review fixes: retain manual retirement quotations/targets, stop repeated scientific
rejections before another verifier call, and supply actual target coverage for
no_action. Each issue was reproduced with a failing test before correction.

Verification: 307 populated-target action regressions passed; 260 passed / 47
populated checks skipped with the intentionally empty default. Those same 47 passed
in the populated run. Two actual qwen3:8b fixtures reached human review with four
valid candidates in two calls each (35.55 s / 33.57 s), compared with the original
14-call failed run. No human approval or real KB insertion was performed. Scientific
validation on real publications and vision extraction remain future evaluation.
