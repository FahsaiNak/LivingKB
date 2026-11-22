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
   (REVISE/RETIRE only; a RECRUIT has none)

4. Is the old value actually present in the
   current database?
   (REVISE/RETIRE only; a RECRUIT has none)

5. Is the new value directly supported?

6. Does the proposed field exist in OPKC?

7. Is the change sample-level when it needs to be?
   (for a RECRUIT this does NOT mean it must list
   individual rows; per-row values come from the
   verified data source, see item 12)

8. Is the proposal unnecessarily broad?
   (a RECRUIT need not enumerate individual rows,
   so do NOT call a recruit "too broad" merely for
   not listing per-row values)

9. Is any information hallucinated?

10. If the CURRENT DATABASE RECORDS already
    represent this paper's DOI/StudyID and no
    field genuinely differs from what is stored,
    the correct action is no_action; approve a
    well-reasoned no_action instead of demanding
    a change.

11. A REVISE must target a SINGLE row and set a
    new value that genuinely DIFFERS from the
    stored string value; reject a REVISE that is
    only a reformat (e.g. '0.0' vs '0' are equal)
    or whose single target spans rows holding
    different values.

12. A RECRUIT adds NEW rows, so it has NO target
    rows and NO old values. Do NOT reject a recruit
    for lacking target rows or old values — those
    apply only to REVISE and RETIRE. Approve a
    recruit when: the per-study constants (Pathogen,
    Biomarker, AssayType, Units, DOI, IndivSpecies)
    each carry evidence (an exact paper quote OR an
    upstream tool_call_id), AND the screening context
    shows a verified individual-level data source.
    The per-row values (TimeDays, BiomarkerQuantity,
    GlobalIndivID) are filled downstream from that
    verified table by code (recruit.build_plan); do
    NOT require the proposal to enumerate per-row
    values or cite row-level evidence for them, and
    do NOT reject the recruit as "too broad" for not
    listing individual rows.

Reject the proposal if important evidence is missing.
For a RECRUIT, "important evidence" means the
per-study constants' evidence and the presence of a
verified data source — NOT row-level evidence for the
per-row values that build_plan fills from the table.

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
