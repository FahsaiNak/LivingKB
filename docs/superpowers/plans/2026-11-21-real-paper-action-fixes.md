# Real-paper action failures: implementation plan

The user approved the diagnosed fixes. Preserve the existing graph, canonical
41-column KB and approval boundary. Keep extraction deterministic and scientific
interpretation evidence-backed; do not teach the planner the reference answers.

1. Reproduce mapping identity loss, invalid namespaces, semantic role errors and
   sequential validation errors with regression tests.
2. Carry a stable mapping ID end to end, deduplicate equivalent evidence locations
   and resolve namespaces against the actual target before asking the model.
3. Add shared evidence-backed vocabulary normalization, semantic-role validation,
   aggregate preflight errors and bounded source excerpts for planning/review.
4. Make selected-source coverage, missing/censored values and explicitly requested
   identifier cleanup visible in extraction reports/provenance.
5. Run focused and full regressions, rerun Ke2022 with local Qwen against a private
   empty KB, compare valid candidates to the pinned reference and record residual
   evidence gaps. Never approve or apply the experiment to the authoritative KB.

Validation must include same-hash/different-measurement selections, equivalent URLs,
canonical terms supported by original source aliases, numerical columns misused as
metadata, unsupported normalization, missing observations, annotation collisions,
and direct error feedback without redundant exploration.
