"""Offline unit tests for the task 13.1 retry/guard behavior in maintain_graph.

These exercise `proposal_node` and `validation_node` DIRECTLY (not the full graph) with a
fake structured-output LLM swapped in for `maintain_graph.proposal_llm`. No real model is
ever called, and the real KB CSV / checkpoint DB are never touched: the checkpointer and
proposals dir are redirected into a temp dir before the module is imported, and the nodes
under test read only an in-memory AgentState.

They cover the bugfix spec `kb-agent-recruit-revise-failures`, task 13.1 -> 13.2:

  PRESENT behavior (asserted plainly; passes today):
    - A well-formed structured response is turned into a proposal on the first try, with no
      parse errors and attempt incremented (no behavior change on success).
    - A pydantic ValidationError on the structured call does NOT crash the run: proposal_node
      returns a parse-error marker (`proposal_parse_errors` set) and increments attempt, and
      validation_node turns `proposal_parse_errors` into an invalid ValidationResult.

  TASK 13.1 CONTRACT (xfail=strict until implemented in the imported module):
    - RETRY: a transient failure (ValidationError, then None) is retried and RECOVERS to a
      valid proposal within PROPOSAL_TRIES.
    - NONE GUARD: a structured call that RETURNS None (not raises) must not crash
      proposal_node (today it reaches repair_proposal(None, ...) and raises AttributeError).
    - PERSISTENT FAILURE: after exhausting retries, proposal_node fails cleanly (proposal is a
      None/placeholder, parse errors recorded, attempt incremented), never raising.
    - validation_node must not call validate() on a None proposal even when no parse errors
      were recorded.

  The imported `maintain_graph` module currently has only a single-shot invoke that catches
  ValidationError (no retry loop, no None/general-exception guard), so the contract tests
  xfail today. When task 13.1's retry-with-nudge + None guard is wired into THIS module they
  will XPASS (strict xfail -> failure), signaling that the xfail markers should be removed and
  the tests kept as the regression guard.
"""
import importlib

import pytest
from pydantic import ValidationError

from agent.models import KBChangeProposal


@pytest.fixture
def mg(monkeypatch, tmp_path):
    """The maintain_graph module with its checkpointer/proposals redirected to tmp.

    Paths are read at import time, so set them before importing and reload (mirrors
    tests/flowkit.make_flow). The real KB CSV and the repo's data/ dir are never written."""
    monkeypatch.setenv("KB_CHECKPOINT_DB", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("KB_PROPOSALS_DIR", str(tmp_path / "proposals"))
    import maintain_graph
    importlib.reload(maintain_graph)
    return maintain_graph


# ----------------------------------------------------------------------------------------
# Fake structured-output LLMs. `proposal_llm.invoke(prompt)` is the only method the node
# calls; each fake is programmable per call so we can simulate failure-then-recovery and
# persistent failure.
# ----------------------------------------------------------------------------------------
def _parse_error() -> ValidationError:
    """A real pydantic ValidationError for KBChangeProposal (missing reasoning_summary /
    confidence), the exact failure shape gpt-4o-mini produces. Captured by validating an
    empty dict so the type the node catches is genuine, not a hand-rolled stand-in."""
    try:
        KBChangeProposal.model_validate({})
    except ValidationError as e:
        return e
    raise AssertionError("KBChangeProposal.model_validate({}) unexpectedly succeeded")


def valid_proposal() -> KBChangeProposal:
    """A minimal VALID KBChangeProposal (only the three required fields matter here)."""
    return KBChangeProposal(
        action="no_action",
        reasoning_summary="The KB already represents this study.",
        confidence=0.9,
    )


class FakeProposer:
    """Programmable structured-output model.

    `script` is a list of per-call behaviors applied in order (the last entry repeats):
      - a KBChangeProposal  -> returned as a successful parse
      - None                -> a malformed/None structured return (node should treat as failure)
      - an Exception        -> raised (e.g. a pydantic ValidationError from a bad parse)
    """

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        item = self.script[self.calls - 1] if self.calls <= len(self.script) else self.script[-1]
        if isinstance(item, BaseException):
            raise item
        return item


def minimal_state():
    """An AgentState with just what proposal_node / validation_node read. No `screening`,
    so proposal_node's model_copy / proposal_links path is skipped (simplest update)."""
    return {
        "paper_text": "## Methods\nViral load measured by RT-PCR.\n",
        "screening": None,
        "messages": [],
        "attempt": 0,
        "max_attempts": 3,
    }


def _max_tries(mg) -> int:
    """How many structured calls a fully-recovering retry loop may make. The retry count is
    named PROPOSAL_TRIES in the task-13.1 design; fall back to 3 if this module predates it."""
    return getattr(mg, "PROPOSAL_TRIES", 3)


# ========================================================================================
# PRESENT behavior — passes on the current imported module.
# ========================================================================================
def test_well_formed_proposal_is_accepted_on_first_try(mg, monkeypatch):
    """A valid structured response yields a proposal on the first call, no parse errors, and
    attempt incremented. This is the no-change-on-success guarantee."""
    good = valid_proposal()
    fake = FakeProposer([good])
    monkeypatch.setattr(mg, "proposal_llm", fake)

    update = mg.proposal_node(minimal_state())

    assert fake.calls == 1
    assert update["proposal"] is not None
    assert update["proposal"].action == "no_action"
    assert update["attempt"] == 1
    assert not update.get("proposal_parse_errors")


def test_validation_error_does_not_crash_and_is_reported(mg, monkeypatch):
    """A pydantic ValidationError from the structured call must NOT raise out of proposal_node.
    The node records proposal_parse_errors and increments attempt; validation_node then turns
    those errors into an invalid ValidationResult WITHOUT calling validate() on the bad
    proposal. (Present behavior: a single catch of ValidationError.)"""
    fake = FakeProposer([_parse_error()])
    monkeypatch.setattr(mg, "proposal_llm", fake)

    update = mg.proposal_node(minimal_state())   # must not raise

    assert update["attempt"] == 1
    assert update.get("proposal_parse_errors"), "a parse-error message should be recorded"
    assert isinstance(update["proposal_parse_errors"], list)

    # Feed the parse-failed update into validation_node: it must short-circuit on the recorded
    # parse errors and produce an invalid result rather than validating a malformed proposal.
    state = minimal_state()
    state.update(update)
    result = mg.validation_node(state)["validation"]
    assert result.valid is False
    assert result.errors == update["proposal_parse_errors"]


# ========================================================================================
# TASK 13.1 CONTRACT — xfail(strict) until the retry-with-nudge + None guard is wired into
# the imported maintain_graph module. When implemented these XPASS (strict -> failure),
# which is the signal to drop the xfail markers and keep them as the regression guard.
# ========================================================================================
def test_proposal_node_retries_then_recovers(mg, monkeypatch):
    """First structured call raises a pydantic ValidationError, second returns None, third
    returns a valid proposal. proposal_node must RECOVER within PROPOSAL_TRIES: a non-None
    proposal, NO proposal_parse_errors, attempt incremented once."""
    good = valid_proposal()
    fake = FakeProposer([_parse_error(), None, good])
    monkeypatch.setattr(mg, "proposal_llm", fake)

    update = mg.proposal_node(minimal_state())

    assert fake.calls >= 3, "the loop must retry past the two failures"
    assert fake.calls <= _max_tries(mg)
    assert update["proposal"] is not None
    assert update["proposal"].action == "no_action"
    assert update["attempt"] == 1
    assert not update.get("proposal_parse_errors")


def test_proposal_node_recovers_from_a_none_return(mg, monkeypatch):
    """with_structured_output can hand back None. A None on the first call, a valid proposal on
    the second, must recover without crashing."""
    fake = FakeProposer([None, valid_proposal()])
    monkeypatch.setattr(mg, "proposal_llm", fake)

    update = mg.proposal_node(minimal_state())   # today: raises AttributeError in repair_proposal

    assert update["proposal"] is not None
    assert update["attempt"] == 1
    assert not update.get("proposal_parse_errors")


def test_proposal_node_persistent_none_fails_cleanly(mg, monkeypatch):
    """A structured call that ALWAYS returns None must fail cleanly: proposal is None/placeholder,
    parse errors recorded, attempt incremented, and NO exception raised."""
    fake = FakeProposer([None])   # always None
    monkeypatch.setattr(mg, "proposal_llm", fake)

    update = mg.proposal_node(minimal_state())   # today: raises AttributeError in repair_proposal

    assert update.get("proposal") is None or update["proposal"].confidence == 0.0
    assert update["attempt"] == 1
    assert update.get("proposal_parse_errors")


def test_validation_node_guards_none_proposal_without_parse_errors(mg):
    """Defensive: proposal=None with NO parse_errors must still yield an invalid result rather
    than calling validate() on None (which raises in columns.normalize_proposal today)."""
    state = minimal_state()
    state.update({"proposal": None, "proposal_parse_errors": None})

    result = mg.validation_node(state)["validation"]   # today: raises AttributeError

    assert result.valid is False
    assert result.errors
