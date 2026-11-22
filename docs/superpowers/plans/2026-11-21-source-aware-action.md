# Source-aware screening and action implementation

The user approved the source/cohort-aware design following the eight-paper test.
Keep the shared 41-column measurement CSV, hashes and human approval boundary.
Extend existing source reviews and handoffs; do not add overlapping agents.

1. Add shared source-interpretation contracts and separate extraction readiness
   from scientific eligibility. Include cohort/origin, scoped semantic bindings,
   raw units/scale, time basis and identifier requirements. Validate exact evidence
   and preserve unresolved tasks. Align visually verified record shapes.
2. Reuse source reviews in action, stop forcing global vocabulary choices, expose
   source-specific snippets and identity profiles. Block background/contextual
   contradictions and the known Hakki/Eales false positives before row generation.
3. Add explicit deterministic log10 and ISO-date alignment operations with raw
   provenance and strict domain/error handling. Keep unknown censoring unknown.
4. Review semantic contradictions with actual source contracts and raw-cell
   examples. Run regression suites and the original Ke2022/Hakki/Eales cases using
   private KBs; test other supported cases or report specific recovery tasks.
5. Update workflow docs and benchmarks with scientific alignment, abstention and
   coverage results. Never approve or apply benchmark candidates to the shared KB.

Acceptance: known wrong-unit/specimen/host/time plans fail independently of a
model approval; existing evidence is reused; supported positive extraction remains
source-backed; unresolved identity/scope is explicit; original records stay intact.

Implemented and verified: see [the final evaluation](../../evaluations/source-aware-action-2026-11-21/README.md). The frozen nine-entry Qwen run produces 898 Ke and 752 Hakki candidates, retains three scientific holds, queues three figure tasks without model calls, and blocks the pending-screening entry. No shared KB rows were changed.
