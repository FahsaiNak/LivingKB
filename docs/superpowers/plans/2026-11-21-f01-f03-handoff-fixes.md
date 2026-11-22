# F01–F03 handoff fixes

1. Reproduce intake bypass across DOI, aliases, filenames, standalone JSON and
   single-file input; cover current 1.6 pending/recovery/final-label states,
   unsupported schemas, malformed messages and already-processed records.
2. Share one readiness check across input forms, validate the published screening
   message contract, and prevent standalone JSON failures becoming paper text.
3. Replace thread-local paper-tool context with LangGraph InjectedState; verify
   real ToolNode execution, model-visible schemas and concurrent paper isolation.
4. Preserve a complete canonical queue and status overlay on first/subsequent
   writes, recover partial indexes, retain metadata, discover new records, and
   reject stale record updates after re-screening.
5. Run focused and full stage tests on isolated data, update the audit/README,
   and verify the authoritative KB bytes remain unchanged.

Current schema: validate supported versions against the screening-owned JSON
Schema. Legacy test records must satisfy their published legacy message shape;
there is no policy exemption for malformed records. Explicit demo opt-in remains.
No changes to extraction, evidence semantics, CSV application or the source branch.

Completed verification: 227 action tests passed with no excluded variants;
286 screening, 194 retrieval and 5 central-store tests also passed. Actual
ToolNode execution and concurrent paper isolation are covered without a live LLM.
The authoritative CSV matches the source branch byte for byte, and inspection
hashes match the CSV, schema and index. Index writes remain sequential (F14).
