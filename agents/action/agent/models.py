from typing import Any, Literal

from pydantic import BaseModel, Field
from agent.ingestion_models import ExtractionPlan


Action = Literal[
    "recruit",
    "revise",
    "retire",
    "no_action",
    "schema_gap",
]


class Evidence(BaseModel):
    evidence_id: str

    # Optional: a short description of what this evidence shows. Not used for
    # validation, and models often omit it, so it must not be required (a missing
    # required field makes the whole structured output fail to parse).
    claim: str = ""

    source_document: str = ""

    # Same evidence rule as the screening stage: either an EXACT sentence
    # copied from the paper, or the id of an upstream tool call
    # (e.g. "locator-0-2") taken from the screening record.
    quote: str | None = None

    tool_call_id: str | None = None

    section: str | None = None

    patient_id: str | None = None


class FieldChange(BaseModel):
    field: str

    old_value: Any | None = None

    new_value: Any | None = None

    evidence_ids: list[str] = Field(
        default_factory=list
    )


class RowTarget(BaseModel):
    """
    Identifies an existing OPKC CSV row.
    """

    match: dict[str, str]


class RowRevision(BaseModel):
    target: RowTarget
    changes: list[FieldChange]


class KBChangeProposal(BaseModel):

    action: Action

    source_document: str = ""

    source_doi: str | None = None

    study_id: str | None = None

    # Set by the graph (not the LLM): links this proposal to the screening record.
    screening_record_id: str | None = None

    target_rows: list[RowTarget] = Field(
        default_factory=list
    )

    changes: list[FieldChange] = Field(
        default_factory=list
    )
    row_revisions: list[RowRevision] = Field(default_factory=list)
    extraction_plan: ExtractionPlan | None = None

    evidence: list[Evidence] = Field(
        default_factory=list
    )

    reasoning_summary: str

    confidence: float = Field(
        ge=0.0,
        le=1.0
    )

    risks: list[str] = Field(
        default_factory=list
    )

    unresolved_questions: list[str] = Field(
        default_factory=list
    )


class ValidationResult(BaseModel):

    valid: bool

    errors: list[str] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )


class VerificationResult(BaseModel):

    approved: bool

    errors: list[str] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )

    summary: str = ""
