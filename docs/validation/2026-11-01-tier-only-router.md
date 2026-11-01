# Tier-only Router — 2026-11-01

The Router now selects only `small` or `large` with a short reason. Every paper
enters the Planner and full evidence-agent loop. It no longer extracts screening
facts, derives a label, requests log probabilities, votes, or selects a shortcut.
The graph has an unconditional Router-to-Planner edge. Evidence verification,
replanning, Critic challenges, curator gates and label rules are unchanged.

Default `router_mode` is `tier`; `off` or disabled tiering uses `default_tier`
without a Router model call. Former confidence/vote configuration modes now fail
explicitly. The record schema accepts the new `tier` mode while retaining legacy
modes for reading historical records. New routing confidence is null and
router_labels is empty. The demo CLI, evaluation configurations, mock Router
responses and README reflect the new behavior. Non-Router mock responses are
unchanged. Evaluation compares tier selection against fixed large models;
no cost-saving assumption is enforced.

## Verification

New regressions failed against the prior implementation, then passed after the
change. **77 screening tests and 167 retrieval tests pass**, run separately.
End-to-end fixtures verify that all five demo papers use the full path and run
the Planner, Reader, Locator and Librarian; they retain the expected final labels,
review behavior and record-schema validity. Focused tests cover a tier-only
response, a single Router invocation, no injected facts, fixed tiers and explicit
rejection of former shortcut modes.

Two live Router-only probes used the existing local granite4.1:3b model and saved
full texts from prior failures:

| DOI | Previous failure | New outcome | Elapsed |
| --- | --- | --- | ---: |
| 10.1126/science.abi5273 | Router JSON truncation | tier=small, route=full | 7.20 s |
| 10.1371/journal.ppat.1003205 | Empty Router response | tier=small, route=full | 7.25 s |

Total: two model responses, 17,756 prompt tokens, 109 output tokens. These probes
verify successful tier responses, not optimal tier decisions or scientific label
accuracy. Raw results remain under ignored
`screening/outputs/tier-router-smoke-20261101/results.json`.

No full screening rerun was started, and no existing predictions were changed.
The original benchmark summary remains SHA-256
`ad6336965ede4ccb98bdedc935350d7f19c5dee03b98c1145a8a6841251b792a`.
This change reduces Router output requirements; it does not establish recovery
of all 20 prior screening failures or fix observed label disagreements.
