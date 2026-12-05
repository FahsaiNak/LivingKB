from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages

from agent.models import (
    KBChangeProposal,
    ValidationResult,
    VerificationResult,
)


class AgentState(TypedDict, total=False):

    # Input
    workflow_configuration: dict
    paper_path: str
    source_mapping_id: str | None
    paper_text: str
    # When true, a verified recruit of a paper NOT already in the KB is applied without the
    # human approval pause. Already-represented papers (duplicate data / DAI) never recruit.
    auto_recruit: bool

    # Upstream screening hand-off (all optional: standalone runs have none)
    screening: dict | None          # the screening record, as written by the screener
    screening_dir: str
    screening_key: str              # key in paper_status_index.json
    screening_record_id: str
    envelope: dict | None           # full screening agent output envelope
    data_acquisition: dict | None   # data acquisition section from the screener
    preparation: dict | None        # paper preparation metadata
    handoff: dict | None
    source_verified: bool
    paper_source_path: str | None
    extraction: dict | None
    application_plan: dict | None
    application_id: str
    approval_hash: str
    receipt_path: str

    # Agent messages (add_messages appends instead of overwriting)
    messages: Annotated[list, add_messages]

    # Agent output
    proposal: KBChangeProposal | None

    # Validation
    validation: ValidationResult | None

    # Verification
    verification: VerificationResult | None

    # Retry information
    attempt: int                    # number of proposals produced so far
    max_attempts: int

    agent_feedback: list[str]
    table_decision: dict | None
    planning_context: dict
    planning_errors: list[str]
    proposal_fingerprints: list[str]
    repeated_proposal: bool
    verification_rejections: dict[str, list[str]]

    # Set by proposal_node for one turn when the model's structured output did not
    # parse; validation_node turns it into a failed validation, then it is cleared.
    proposal_parse_errors: list[str] | None

    # Warnings from the deterministic repair of a fresh proposal (dropped evidence /
    # changes); validation_node surfaces them to the verifier and human reviewer.
    repair_warnings: list[str]

    # Set when a paper carries no insertable observation for a benign reason (figure data needs
    # digitization, or every source row is indeterminate). The graph routes it to human review as a
    # no-op no_action so auto-approve records acceptance without any KB write.
    accept_unactionable: bool

    # Concrete reasons a PREVIOUS action attempt on this paper failed (from the retry overlay), fed
    # to the proposer/explorer so an informed retry addresses them instead of repeating the error.
    prior_failure: list[str]

    # Final state
    status: str
    failure: list[str]
    recovery_tasks: list[dict]
    proposal_path: str
