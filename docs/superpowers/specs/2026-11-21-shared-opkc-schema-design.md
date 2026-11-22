# Shared OPKC field contract

Approved direction: follow upstream OPKC's canonical columns, preserve study-local
IndivID, and derive GlobalIndivID from StudyID + '_' + IndivID. Screening and the
independent action agent must read one shared schema and field vocabulary.

Use shared/opkc_schema.json for all 41 existing KB columns, their types and tiers,
the screening vocabulary's definitions/evidence/derivation guidance, and legacy
input names. Screening continues to require its nine essential fields. StudyID
is encouraged for screening but needed to construct a global individual ID.
Action emits canonical column names and derives recruitment GlobalIndivID only
from explicit StudyID and IndivID changes, inheriting their evidence references.
Conflicting supplied global IDs are errors. Existing KB cells are preserved.

Keep legacy input aliases to read existing proposals, but never alias IndivID to
GlobalIndivID. No automatic recruitment, new extraction pipeline, or changes to
the original maintenance branch. Record-output schemas remain agent-specific:
they describe different messages, rather than competing OPKC field vocabularies.

Alternatives: duplicated schemas would continue to drift; importing screening
code into action would couple agent implementations. A shared data file avoids
both and works with the existing script-based entry points.

Follow-up: the approved central-store migration moved this contract to
KB/opkc/schema.json, with the working CSV and derived index in the same folder.
