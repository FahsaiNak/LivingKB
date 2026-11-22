# Central OPKC KB implementation plan

Approved layout: KB/opkc/{schema.json,opkc.csv,kb_index.csv,inspection/summary.json}.
Preserve CSV bytes. Default runtime consumers use the central target, not evaluation
fixtures. Screening retains deliberate creation mode through --creation. Existing
explicit custom KB/index/schema overrides remain supported.

1. Add failing tests for derived index/inspection hashes, stale metadata refresh,
   malformed/empty data and central action defaults.
2. Move shared assets; add a small deterministic refresh utility. Derive the index
   from actual rows without importing frozen labels or inventing source coverage.
3. Point all three runtime agents at the central target. Refresh derived data when
   the default KB changes, including after an approved central CSV update. Custom
   action targets must not inherit central/frozen coverage claims.
4. Adapt copied screening demos and isolated tests to the new paths. Verify
   canonical-column loading, explicit creation and default snapshot behavior,
   retrieval lookups and action revisions on private copies.
5. Update README/diagram and audit status, run the stage suites independently,
   validate documentation links and confirm the authoritative CSV bytes.

Scope: central storage/access and derived metadata. Previously audited intake,
ToolNode context, source extraction and transaction-history defects remain separate
work; successful path migration does not establish unattended pipeline correctness.

Validation completed: central-store 5, retrieval 194, screening 286 and action 141
tests passed (626 total); 47 live-screening variants excluded. Three-process
access smoke checks passed from an unrelated working directory. A scripted Ke2022
CLI run completed on a scratch copy with zero canonical KB changes. CSV bytes
match origin/recommender_inputs; documentation links and git diff --check pass.
