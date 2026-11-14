# >>> CHANGED: ChatOllama import removed; model comes from agent/llm.py
from agent.llm import make_chat_model, structured

from agent import settings

from agent.models import (
    KBChangeProposal,
    VerificationResult,
)


# >>> CHANGED: the verifier can now use its own provider/model (KB_VERIFIER_PROVIDER / KB_VERIFIER_MODEL);
# with neither set it uses the same model as the agent, exactly as before.
MODEL_NAME = settings.model_name("verifier")


verifier_llm = make_chat_model("verifier")


verifier_structured = structured(verifier_llm, VerificationResult, role="verifier")


VERIFIER_PROMPT = """
You are an independent verifier for an OPKC
knowledge-base update.

You must critically inspect a proposed change.

Do not assume the proposal is correct.

Check:

1. Is the proposed action appropriate?

2. Does the source paper actually support it?

3. Does the target row correspond to the paper?

4. Is the old value actually present in the
   current database?

5. Is the new value directly supported?

6. Does the proposed field exist in OPKC?

7. Is the change sample-level when it needs to be?

8. Is the proposal unnecessarily broad?

9. Is any information hallucinated?

Reject the proposal if important evidence is missing.

Return a structured VerificationResult.
"""


def verify_proposal(
    paper: str,
    proposal: KBChangeProposal,
    current_records: str,
    screening_context: str = "",
):

    prompt = f"""
{VERIFIER_PROMPT}

==================================================
SOURCE PAPER
==================================================

{paper}

==================================================
CURRENT DATABASE RECORDS
==================================================

{current_records}

==================================================
UPSTREAM SCREENING CONTEXT (may be empty)
==================================================

{screening_context or "(none)"}

==================================================
PROPOSED CHANGE
==================================================

{proposal.model_dump_json(indent=2)}
"""

    return verifier_structured.invoke(
        prompt
    )
