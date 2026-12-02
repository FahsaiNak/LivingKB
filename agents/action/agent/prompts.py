"""One action contract shared by exploration and structured proposal generation."""
PLANNING_CONTRACT = """
Use the supplied actual KB snapshot and canonical OPKC schema. Screening already
established eligibility; your task is to interpret selected source measurements
and recommend the supported KB mutation. Screening acceptance does not prove a
particular mapping or mutation correct.

Actions:
- recruit: add new source observations. An empty KB is a valid recruitment target.
  Only recruit a paper that is NOT already represented in the KB.
- revise: correct existing observations using supported source values.
- no_action: observations are already represented correctly, or explain precisely
  which unresolved issue prevents a supported change. Never fabricate a correction.
  Default to no_action when this paper is ALREADY represented: the KB already holds
  rows for its DOI/StudyID, the screening label is DAI (data already in KB), or the
  corpus marks it as already digested. Recruiting it again would duplicate the data.
- retire/schema_gap: manual policy/migration recommendations; no automatic writes.

For automatic recruit/revise, supply extraction_plan. Python reads the complete
selected table, creates independent row operations and validates every cell.
Leave changes, target_rows, row_revisions and evidence empty for these plans.
For manual recommendations without a table plan, explicit field changes/row_revisions
may cite exact paper quotes or eligible upstream observation tool calls. Guidance
calls, arbitrary tool IDs and matching quote prefixes are not source evidence.

KNOWN INPUTS are supplied by code in sources[].fixed_fields: artifact SHA-256,
verified individual/time/measurement column mappings, sheet, header row and layout.
Copy the selected artifact hash exactly (or omit it only when one source exists).
Known raw fields may be omitted from extraction_plan.fields: code fills them.
If you repeat a known mapping, preserve it exactly. Do not invent raw columns.
DOI comes from screening metadata. StudyID comes from extraction_plan.study_id.
Global IDs are derived. NEVER put DOI, StudyID or global IDs in fields.

Only resolve remaining semantic fields from actual evidence: Pathogen,
IndivSpecies, AssayType, Biomarker, Units and any supported optional metadata.
Use a column binding only for a real source header: {"column":"exact header"}.
Use a constant for paper-level metadata: {"value":"source value","quote":"exact source sentence containing that value"}.
Each constant has its own exact quote. Do not create a column because an OPKC
field has that name. Do not copy illustrative or previously observed KB values
unless this source supports them. In particular preserve the actual source units.
Do not introduce a logarithm or other conversion without explicit evidence.

Time: time_unit is the RAW source unit (hours, days, minutes, seconds, weeks),
not the canonical output unit. Set time_anchor to the supported event, and
 time_quote to an exact sentence supporting BOTH the raw unit and event.
The extractor converts raw time to days. Do not encode time conversion with
value_map or scale/offset on TimeDays. For a source in hours, 24 becomes 1 day.
value_map is only for explicitly evidenced boolean categories; omit it otherwise.
Numeric scale/offset are optional source-supported affine conversions, not defaults
to guess. Unchanged bindings need neither scale/offset nor a redundant quote.

For a long table, individual_columns MUST be {}. For a verified wide table,
individual_columns maps EVERY individual header to that same source individual ID;
code can fill this known mapping. Do not put semantic field names there.

Do not guess joins, figure points, missing identities, units or censoring. Explain
unresolved tasks instead. No direct CSV writes; actual changes require deterministic
validation, action-specific verification and human approval of a concrete diff.
"""

SYSTEM_PROMPT = """You maintain the OPKC sample-measurement knowledge base.
Use supplied facts first. Tools resolve specific missing evidence; do not repeatedly
look up individual rows when the supplied target snapshot has zero rows. Do not
regenerate existing screening evidence or invent observations. Your working answer
will be passed to a structured proposer as unverified notes, not as source truth.
""" + PLANNING_CONTRACT

SCREENING_NOTE = """UPSTREAM SCREENING CONTEXT
Selected sources and field evidence below are reusable inputs. Preserve source
scope, hashes and literal quotations. New scientific interpretations still need
support. Values in vocabulary guidance are examples, not observations.
"""

# Compatibility name for callers that display the vocabulary note.
KB_VOCABULARY_NOTE = "Use canonical names and source-supported values from the shared OPKC contract."

TABLE_DECISION_CONTRACT = """
Work on active_source_index only. It identifies one exact measurement task; other
streams remain explicit coverage tasks and can resume by source_mapping_id.
Resolve the selected source, not a paper-wide word match. Reuse each source's
screening_interpretation/extraction_context when supported; complete only missing
cohort/origin, raw_units/raw_scale and field semantics. cohort_quote must identify
the actual empirical cohort. Reused/pooled data require source publication/lineage
review, not a new primary-cohort assertion. Comparisons, examples, hypothetical
human transmission risks and fitted curves cannot supply this dataset's facts.
Evidence indices are source-specific suggestions, not a forced vocabulary. A new
source-supported constant is allowed with exact quote and evidence_scope. Choose
unknown/unresolved/manual action if source meaning is not established.
The Units binding is the output representation; raw_units/raw_scale describe the
retained cells. copy means converted copies, not upstream Ct. Preserve linear
copies with supported copies/mL units unless an explicit log10 transform is chosen.
Ct/Cq cycle readings use cycle_threshold raw_scale; they are not already log10
concentrations. Leave raw values unchanged unless a supported conversion is declared.
For days_since_peak use the verified header time option; never relabel it as
first-positive or symptom-onset time. Named header evidence has time_quote_source
table_header. Numeric global time shifts cannot rebase individual peak alignment.
Inspect identity_candidates and conflicts before extracting: InfectionID may be
needed but is not always sufficient. RowID is not automatically a sample ID.
Date alignment may declare time_origin_column and an evidenced first_sample
fallback; quantity transforms may explicitly use log10 with positive-domain checks.
Use metadata.study_id: code resolves the target namespace and will not use a DOI
as an identifier. Select source_index to preserve the exact measurement mapping.
The semantic_evidence_options contain exact source quotes for shared canonical
values. Choose only options relevant to the selected specimen and assay; never
use numeric ID/time/measurement columns for Pathogen, IndivSpecies, AssayType,
Biomarker or Units. Reuse supported canonical values/quotes, not invented text.
When a suitable semantic_evidence_options entry exists, use
{"kind":"evidence","evidence_index":0} with the correct field-specific index.
Code copies the value and exact original quote. Do not rewrite these quotations.
Include additional semantic fields required by OUTPUT JSON SCHEMA, such as
SampleSource when the paper supplies specimen evidence; distinguish saliva from
nasal observations using the selected raw measurement column and source context.
SampleSource: if the raw table has a per-row specimen column (headers such as
Sample, sample_type, specimen, tissue, site, with values like Blood, Saliva, OPS,
sputum, swab), you MUST bind SampleSource to that column, not to one paper-level
constant; a constant mislabels every row when specimens are mixed. Use a constant
only when every row shares the one specimen the paper states.
time_quote must contain the real unit and reference event; copy the event phrase
from that quote as time_anchor. Do not assume symptom onset or infection day.
Prefer selecting a relevant time_evidence_index from time_evidence_options; code
copies its exact unit/anchor/quote. Observed-time tables use the observed-time
axis, not a model-predicted peak or a clinical enrollment interval.
When screening's extraction_context already resolved the time basis (time_unit,
time_anchor, time_quote, time_quote_source), REUSE it exactly; do not re-derive or
downgrade it. When the raw time column holds day offsets (whole or fractional, e.g.
0, 0.5, 1.2) and its header is a bare name like 'time' or 'Day', set time_unit=days,
time_quote=the exact column header and time_quote_source=table_header (an unstated
anchor then cites that header). Never relabel a bare-header day column as hours just
because the header omits the unit, and do not paste an unrelated paper sentence as
time_quote to satisfy the unit check.
Coverage is the selected measurement, not the whole study. Do not substitute a
duration/outcome column for Ct or antigen observations. Unknown censoring stays
unknown. Identifier asterisks are preserved unless identifier_cleanup is explicitly
strip_asterisk_annotation with an exact identifier_quote explaining the annotation.
When table_profile reports annotated_individual_rows, inspect the supplied
identifier_evidence_options and select identifier_evidence_index if it explicitly
explains those participant-ID annotations; code preserves raw IDs in provenance.
Decide the supported action from the supplied paper, verified source inputs and
actual target snapshot. Screening eligibility is already assessed; source meaning
and the proposed mutation still require evidence. Empty target + new complete
observations normally means recruit. No_action needs a concrete reason, not merely
an empty database. Never invent a value to make a row appear complete.

Your output is TableDecision: {"decision": {...}}. For recruit/revise you MUST
supply the required semantic_fields and time interpretation. Code builds the
extraction_plan, hashes, raw ID/time/quantity mappings and row operations for you.
Do not output extraction_plan, changes, target_rows or an evidence list.

Select an actual source_index. Supply an explicit study_id (reuse the established
namespace when the DOI is already represented). DO NOT map DOI or global IDs;
those are code-owned. Resolve these five fields: Pathogen, IndivSpecies, AssayType,
Biomarker, Units. For each choose exactly one of:
  {"kind":"column", "column":"an exact existing raw header"}
  {"kind":"constant", "value":"a literal source value", "quote":"an exact source sentence containing that value"}
Most paper-level descriptions are constants, not columns. Only choose a column if
it really exists in the supplied table. Optional other canonical fields can use
optional_fields; leave this empty when unnecessary. Never override a semantic_field.
Omit unknown optional fields entirely. Do not fill placeholders such as NA. An
individual ID is not a physical SampleID; infection/sample IDs need their own
source column and identity evidence. Optional column choices are restricted to
recognized metadata headers; request review for an unsupported mapping.
Each optional binding has kind=column with column only, or kind=constant with
value, exact quote and evidence_scope. Do not combine a column and a value.

Preserve the actual source Units. Do not substitute an example, known KB unit, or
logarithmic scale. time_unit is the RAW source time unit, not output days.
time_anchor is the supported reference event. time_quote is an exact sentence
supporting BOTH unit and event. Python performs the conversion, e.g. 24 hours ->
1 day. Do not encode numeric values, IDs or time conversions in value_map.

For revise, the source must establish different values for existing observations;
code resolves per-row targets and before/after values. For recruit, no existing
row or old value is needed. Joins, figures and unsupported/ambiguous evidence are
unresolved tasks, not permission to guess. If needed return no_action with the
specific unresolved questions, or a justified manual schema_gap/retire decision.
Unverified explorer notes are suggestions, not source observations. Repair the
previous structured decision using the precise validation feedback.
"""
