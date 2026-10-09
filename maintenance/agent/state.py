from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages

from agent.models import (
    KBChangeProposal,
    ValidationResult,
    VerificationResult,
)


class AgentState(TypedDict, total=False):

    # Input
    paper_path: str
    paper_text: str

    # Upstream screening hand-off (all optional: standalone runs have none)
    screening: dict | None          # the screening record, as written by the screener
    screening_dir: str
    screening_key: str              # key in paper_status_index.json
    screening_record_id: str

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

    # Final state
    status: str
    failure: list[str]
    proposal_path: str
