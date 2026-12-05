"""Independent, action-specific review of source-bound candidate mutations."""
import json

from agent.llm import make_chat_model, structured
from agent import settings
from agent.columns import load_schema
from agent.models import KBChangeProposal, VerificationResult
from agent.evidence import source_view

MODEL_NAME = settings.model_name('verifier')
verifier_llm = make_chat_model('verifier')
verifier_structured = structured(verifier_llm, VerificationResult, role='verifier')

VERIFIER_PROMPT = """You independently verify a proposed OPKC mutation.
Screening already assessed eligibility. Check the selected observation's scientific
meaning and proposed mutation; do not repeat literature discovery or invent new
admission requirements. Screening acceptance and model confidence do not prove a
mapping correct. Reject unsupported values, wrong individual/sample/assay linkage,
unjustified units/time conversions, duplicates or contradictory source evidence.

The paper supplies context and constants; observed numbers/IDs may come from the
retained table, not literal prose. Candidate operations and cell provenance below
show those cells and transformations. Do not claim raw table values are absent
merely because they are not sentences in the paper. Use the explicit canonical
schema below rather than guessing which fields exist. Source raw units must be
preserved unless a supported conversion is shown. Unknown censoring is not false.
The plan's time_unit describes raw source time. Candidate after-values already
contain computed TimeDays. Check those after-values against raw times and their
recorded conversion. Raw hours/weeks differing from output days is expected;
report a conversion error only when the computed values or supporting event/unit
evidence are wrong or missing.

Automatic table proposals use extraction_plan. Python generates concrete per-row
operations; empty legacy changes/target_rows/evidence lists are expected for these
plans and are not evidence that candidate rows are missing. Inspect the supplied
operation count, before/after samples, full extraction report and source provenance.
Bounded samples do not mean a model independently checked every table cell.
Multiple rows for one individual at different times are expected longitudinal
observations, not duplicates. Python checks the full canonical measurement key;
cite a specific conflicting key/value if disputing that result. Identical selected
observations may be collapsed under the shared policy with every contributing
source row preserved in provenance. Do not invent sample IDs to distinguish them.
The report's selected-source scope is explicit: unmapped columns/unselected streams
are follow-up coverage tasks, not proof that supported selected observations are
invalid. Missing quantities are skipped and counted; do not infer BelowLOD=false
or convert NA into an observed measurement. Check specimen mapping independently.
If concrete operations are unavailable, judge only the manual recommendation and
flag that it is not an automatically applicable dataset.

Return VerificationResult with specific evidence-based errors and warnings.
For every error identify the field, the proposed value/binding and a concrete
contradiction or missing piece of evidence. Read extraction_plan.fields: it
explicitly binds raw headers to canonical fields. BiomarkerQuantity can preserve
a raw Ct unchanged; no conversion is required. Paper-derived pathogen/species/
assay/unit constants are supported by their exact mapping quotes and the shared
normalization policy; they need not be extra columns in the raw table.
"""

OBLIGATIONS = {
    'recruit': 'RECRUIT adds new observations. An empty KB is a valid target; no existing target or old value is required. Check insert operations, complete canonical fields, source meaning, identifiers, units/time and novelty against actual target coverage.',
    'revise': 'REVISE corrects existing observations. Every revise operation must resolve exactly one existing measurement; its before values must match the target and changed after values must be supported by source cells. Do not require redundant legacy targets when extraction already supplied resolved row operations.',
    'no_action': 'NO_ACTION must be justified by actual target coverage/values or a clearly stated unresolved task. A DOI match alone does not prove complete source coverage. Missing evidence is unresolved, not proof that a measurement is already represented.',
    'retire': 'RETIRE is a manual policy recommendation. Assess reasons and affected observations; no automatic retirement policy is implemented.',
    'schema_gap': 'SCHEMA_GAP is a manual schema recommendation. Check that the shared schema really cannot represent the observation. Missing extraction tooling is not itself a schema gap.',
}

TABLE_VERIFIER_PROMPT = """Review the scientific interpretation of one OPKC table extraction.

Python has verified the complete source hashes, existing column bindings, required
fields, numeric parsing, canonical row identities and concrete candidate operations.
The EXPLICIT SOURCE BINDINGS ledger shows which observed columns and exact paper
quotes supply each field. Constants legitimately come from the paper; observations
come from the table. Ct values may be preserved unchanged in BiomarkerQuantity.
Repeated individuals at different times are expected longitudinal observations.

Assess four scientific questions:
1. Does the selected measurement belong to the proposed specimen and biomarker?
2. Are the assay and raw units consistent with the paper evidence and raw column?
3. Does the time anchor describe the observed data axis, with the stated conversion?
4. Are semantic normalization and identifier annotation cleanup supported by the
   original quotes and shared policy?

Check source_context and screening_interpretation against this particular cohort,
raw measurement and specimen. An exact phrase elsewhere in the paper does not
establish this source's meaning. Current-study observations, background comparisons,
example sample types, hypothetical host risks and fitted model values are distinct.
When Ct has been converted to copies, a copy column is not still in Ct units.
Keep peak-relative time distinct from symptom/onset/first-positive alignment.
Check declared raw units/scale, quantity transform, and any per-individual date
origin/fallback. A table_header time quote is the verified raw header, not missing
paper evidence. Reused cohorts require underlying-source lineage review.

Use the actual target snapshot and candidate examples when a concrete conflict is
visible. Selected-stream coverage is explicit; other streams are follow-up tasks.
Unknown detection-limit status stays unknown, and missing quantities are counted.
Identical selected observations may be collapsed with every source row retained.

Return VerificationResult. Each error must identify a specific field, its proposed
binding/value, and a contradictory source detail or a specific unsupported scientific
interpretation. Approve when these four checks are supported. Model confidence and
screening acceptance are not evidence. A human still approves any KB mutation.
"""


# Decisions made by code or approved as curation policy. The verifier may restate them as
# warnings for the human reviewer, but must not fail a plan because of them: they are not model
# guesses, and the extraction report already flags each one for the approval.
APPROVED_DECISIONS = """CODE-MADE AND CURATOR-APPROVED DECISIONS (report as warnings, never as errors)
- A constant written in the KB's canonical spelling when its quote uses a schema alias of it
  (ingestion_policy.semantic_aliases / conditional_semantic_aliases): e.g. 'log10 genomes per mL'
  is log10(copies/mL); 'qPCR' / 'quantitative PCR' is RT-qPCR for an RNA virus. The curator
  approved these aliases; the canonical value is required, so it never matches the quote verbatim.
- Time unit 'days' inferred from a raw time header naming a date or day (e.g. TestDateIndex,
  StudyDay), or from a plain time column whose values are whole-number day offsets (e.g. 't' from
  -15 to 32), when the paper never states the unit; the extraction report warns about it.
- Time reference event recorded as 'unstated' with the raw time column header as evidence when the
  paper never says what the column counts from. TimeDays then keeps the raw column values; do not
  demand a shift or conversion that the paper does not give for the data column.
- KB convention: Biomarker is 'pathogen load' for any pathogen measurement (RNA copies, Ct/Cq,
  titre, antigen); Units says which scale (e.g. Ct). A Ct column with Biomarker 'pathogen load' and
  Units 'Ct' is correct, not a contradiction.
- Sentences describing how a FIGURE was aligned or drawn (e.g. points shifted so a peak sits at
  day 0) describe the plot, not the data column; they are not a conversion for the table values.
- Same-time repeat tests without a source sample column are kept as separate observations with a
  derived sequence SampleID (<IndivID>_<InfectionID>_<TimeDays>_<n>); exact copies are collapsed
  under the shared policy. Neither is a duplicate-identity error.
- Values computed by code from the verified table (GlobalIndivID, GlobalSampleID, GlobalInfectionID,
  StudyID, DOI, per-row TimeDays/BiomarkerQuantity) need no per-row quote.
Still report real problems as errors: a wrong column binding, a contradicted constant, or a
missing below-detection rule when the paper states a detection cutoff (e.g. Ct values of 40 meaning
not detected should carry BelowLOD/LOD_max rather than be stored as observed quantities).
"""


# Added to the prompt only when lenient extraction is configured. Deterministic code already blocks a
# constant that genuinely contradicts a varying raw column, so a specimen/species interpretation
# concern here should be a WARNING for the human reviewer, not an approval-blocking error.
LENIENT_POLICY = """LENIENT REVIEW POLICY (configured for this run)
A specimen (SampleSource) or host-species (IndivSpecies) constant whose exact wording differs from a
raw location/sample code column, or whose supporting quote names the measurement rather than the
species, is a semantic-interpretation note, not a data-corruption finding: deterministic checks
already reject a constant that truly contradicts a varying raw column. Record such concerns as
WARNINGS and still APPROVE. Keep blocking only genuine corruption: a wrong measurement/ID/time
column binding, a contradicted pathogen/unit/assay constant, duplicate measurement identities, or a
no-detection value stored as an observed quantity.
"""


def _background(proposal):
    from agents.common import pathogens
    plan = proposal.extraction_plan
    binding = plan.fields.get('Pathogen') if plan else None
    return pathogens.context([binding.value]) if binding is not None and binding.value else ''


def verify_proposal(paper: str, proposal: KBChangeProposal, current_records: str,
                    screening_context: str = ''):
    schema = load_schema()
    selected = {k for k, v in schema['fields'].items() if v['tier'] == 'essential'}
    selected.update(proposal.extraction_plan.fields if proposal.extraction_plan else [])
    selected.update(change.field for change in proposal.changes)
    selected.update(change.field for revision in proposal.row_revisions for change in revision.changes)
    contract = {'version': schema['version'], 'canonical_fields': list(schema['fields']),
                'field_definitions': {k: {name: schema['fields'][k][name] for name in ('definition','type','tier')}
                                      for k in sorted(selected) if k in schema['fields']},
                'ingestion_policy': {k: schema['ingestion_policy'][k] for k in (
                    'measurement_identity','semantic_aliases','conditional_semantic_aliases','below_lod','duplicate_observations',
                    'missing_observations','study_namespace') if k in schema['ingestion_policy']}}
    proposed = proposal.model_dump(exclude_none=True, exclude_defaults=True)
    bindings = []
    if proposal.extraction_plan:
        for field, binding in proposal.extraction_plan.fields.items():
            if binding.column is not None:
                description = f'{field} <- raw table column {binding.column!r}'
            else:
                description = f'{field} <- paper constant {binding.value!r}; exact evidence: {binding.quote}'
            bindings.append(description)
        # Present source bindings once, explicitly, rather than among null/default
        # fields in a long JSON proposal. The complete plan remains in the diff.
        proposed['extraction_plan'].pop('fields', None)
    prompt = f"""{TABLE_VERIFIER_PROMPT if proposal.extraction_plan else VERIFIER_PROMPT}

ACTION-SPECIFIC OBLIGATIONS
{OBLIGATIONS[proposal.action]}

{LENIENT_POLICY if settings.lenient_extraction() else ''}

{APPROVED_DECISIONS}

{_background(proposal)}

CANONICAL OPKC SCHEMA
{json.dumps(contract)}

SOURCE PAPER EXCERPTS (bounded source context, not the complete paper)
{source_view(paper, limit=settings.paper_excerpt_chars(default=4000))}

CURRENT DATABASE RECORDS
{current_records}

SCREENING CONTEXT AND CANDIDATE OPERATIONS / CELL PROVENANCE
(abbreviated: long entries end in '...[truncated]' and may hold superseded quotes; judge evidence only
from EXPLICIT SOURCE BINDINGS below, whose quotes are complete and exact)
{screening_context or '(none)'}

PROPOSED CHANGE
{json.dumps(proposed)}

EXPLICIT SOURCE BINDINGS (complete exact quotes, already checked against the full hashed table/paper;
a quote is never truncated here, so do not report one as truncated)
{chr(10).join(bindings) if bindings else '(manual recommendation; inspect supplied evidence)'}

Review the scientific interpretation of these bindings. A direct raw-column
binding preserves the observed value; it does not require a conversion formula.
Distinguish a concrete scientific contradiction from a demand for a missing raw
column: paper constants are deliberately sourced from the paper instead.
"""
    return verifier_structured.invoke(prompt)
