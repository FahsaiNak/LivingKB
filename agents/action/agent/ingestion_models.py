"""Only declarative mappings are model-authored; candidate rows are deterministic."""
import re
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FieldBinding(BaseModel):
    model_config = ConfigDict(extra='forbid')
    column: str | None = Field(default=None, description='An exact existing raw table header; mutually exclusive with value. Never invent a column for paper metadata.')
    value: str | None = Field(default=None, description='A short source-supported constant, e.g. a pathogen or species. Requires an exact supporting quote; mutually exclusive with column.')
    quote: str = Field(default='', description='Exact source sentence containing the constant value or supporting the declared conversion. Required for constants, not unchanged raw columns.')
    scale: str = Field(default='1', description='Optional evidenced numeric multiplier. Omit for unchanged values. Time conversion is handled by time_unit, not this field.')
    offset: str = Field(default='0', description='Optional evidenced numeric offset; omit for unchanged values.')
    value_map: dict[str, str] = Field(default_factory=dict, description='Only explicit boolean category mappings. Empty for identifiers, numeric values and time; never repeat raw values here.')
    evidence_scope: Literal['selected_source','current_cohort','external_cohort','background','unknown'] = 'unknown'
    transform: Literal['identity','log10'] = 'identity'

    @model_validator(mode='after')
    def one_input(self):
        if (self.column is None) == (self.value is None):
            raise ValueError('Choose exactly one column or constant value')
        unchanged = (not self.value_map and (self.scale, self.offset) == ('1', '0') and self.transform == 'identity')
        if self.column is not None and unchanged and self.quote and not re.search(
                r'(?<!\w)' + re.escape(self.column) + r'(?!\w)', self.quote, re.I):
            # An unchanged raw column needs no paper quote; one that does not even name the column is a
            # leftover model label (a figure-alignment sentence on TimeDays) and would mislead reviewers.
            self.quote = ''
        return self


class ExtractionPlan(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_mapping_id: str = Field(default='', description='Code-owned identity of the selected artifact, sheet, header and measurement mapping.')
    artifact_sha256: str = Field(default='', description='Exact hash from a supplied verified source. Code fills an omitted hash only when one source exists.')
    study_id: str = Field(description='Explicit stable study namespace. DOI and derived global IDs are supplied by code, outside fields.')
    fields: dict[str, FieldBinding] = Field(description='Remaining source-supported semantic fields. Known raw ID/time/measurement mappings may be omitted and are filled by code. Never include DOI, StudyID or global IDs.')
    sheet: str | None = None
    header_row: int = Field(default=1, ge=1)
    individual_columns: dict[str, str] = Field(default_factory=dict, description='Empty for long tables. For verified wide tables only: every individual header mapped to that identical ID. Not a semantic field mapping.')
    time_unit: Literal['days', 'hours', 'minutes', 'seconds', 'weeks'] = Field(description='RAW source time unit, not the canonical output unit. Hours are converted to days by code.')
    time_anchor: str = Field(description='Source-supported reference event, e.g. infection; not a unit or guessed event.')
    time_quote: str = Field(description='Exact source sentence supporting BOTH the raw time unit and reference event.')
    time_quote_source: Literal['paper','table_header'] = 'paper'
    time_origin_column: str | None = None
    time_origin_fallback: Literal['none','first_sample'] = 'none'
    source_context: dict | None = None
    identifier_cleanup: Literal['none', 'strip_asterisk_annotation'] = 'none'
    identifier_quote: str = ''
    detection_ceiling: str | None = Field(default=None, description='Code-owned: Ct/Cq value that the source states means not detected.')
    replicate_column: str | None = Field(default=None, description='Code-owned: a column labelling replicate samples at the same individual and time.')
    detection_ceiling_quote: str = ''


class ColumnChoice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['column']
    column: str = Field(description='Exact existing raw table header only.')


class ConstantChoice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['constant']
    value: str = Field(description='Short literal source-supported value, never an invented column.')
    quote: str = Field(description='Exact source sentence containing this value.')
    evidence_scope: Literal['selected_source','current_cohort','external_cohort','background','unknown'] = 'unknown'


class EvidenceChoice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['evidence']
    evidence_index: int = Field(ge=0, description='Select an existing index in semantic_evidence_options for THIS field; code copies its canonical value and exact quote.')


# Required semantic decisions are separate from raw ID/time/quantity bindings.
SemanticChoice = Annotated[Union[ColumnChoice, ConstantChoice, EvidenceChoice], Field(discriminator='kind')]


class SemanticFields(BaseModel):
    model_config = ConfigDict(extra='forbid')
    Pathogen: SemanticChoice
    IndivSpecies: SemanticChoice
    AssayType: SemanticChoice
    Biomarker: SemanticChoice
    Units: SemanticChoice


class TableMutationDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['recruit', 'revise']
    source_index: int = Field(ge=0, description='Select the exact supplied source_index; code supplies its hash and raw mappings.')
    study_id: str = Field(default='', description='Use metadata.study_id supplied by code; never the DOI. Code resolves this namespace against the target.')
    semantic_fields: SemanticFields
    time_unit: Literal['days', 'hours', 'minutes', 'seconds', 'weeks'] = Field(description='RAW source time unit; Python converts to days.')
    time_anchor: str
    time_quote: str = Field(description='Exact source sentence supporting both raw unit and anchor.')
    time_quote_source: Literal['paper','table_header'] = 'paper'
    time_origin_column: str | None = None
    time_origin_fallback: Literal['none','first_sample'] = 'none'
    cohort: str = ''
    cohort_quote: str = ''
    source_origin: Literal['primary','reused','mixed','model_derived','unknown'] = 'unknown'
    source_doi: str = ''
    raw_scale: Literal['linear','log10','cycle_threshold','categorical','unknown'] = 'unknown'
    raw_units: str = ''
    time_evidence_index: int | None = Field(default=None, ge=0, description='Prefer an appropriate supplied time_evidence_options index. Code supplies its exact unit, event and quote. Do not select a model-predicted axis for an observed-time table.')
    optional_fields: dict[str, FieldBinding] = Field(default_factory=dict)
    quantity_transform: Literal['identity','log10'] = 'identity'
    quantity_scale: str = '1'
    quantity_offset: str = '0'
    quantity_quote: str = ''
    identifier_cleanup: Literal['none', 'strip_asterisk_annotation'] = 'none'
    identifier_quote: str = ''
    identifier_evidence_index: int | None = Field(default=None, ge=0, description='Select an identifier_evidence_options index when table_profile shows annotated IDs. Code copies the cleanup rule and original quote; otherwise null preserves raw IDs.')
    reasoning_summary: str
    confidence: float = Field(ge=0, le=1)
    unresolved_questions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class ManualDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['no_action', 'schema_gap', 'retire']
    reasoning_summary: str
    confidence: float = Field(ge=0, le=1)
    unresolved_questions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    source_quotes: list[str] = Field(default_factory=list, description='Exact supporting source quotations for a manual recommendation, especially retirement.')
    target_rows: list[dict[str, str]] = Field(default_factory=list, description='Existing row matches for manual retirement; never invent targets.')


class TableDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Annotated[Union[TableMutationDecision, ManualDecision], Field(discriminator='action')]
