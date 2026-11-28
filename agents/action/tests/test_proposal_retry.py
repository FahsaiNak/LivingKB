"""Offline unit tests for proposal_node's in-node retry on malformed structured output.

A fake proposal_llm is injected (as scripted graph tests do). No real model is called
and no KB CSV is touched. Verifies: a transient parse failure recovers within one
attempt (retry-with-nudge); a persistent failure falls through to the existing clean
no_action + proposal_parse_errors path without raising.

`planning_context` and `source_verified=False` are injected so the node skips
planning.build_context (which needs KB/schema fixtures) and all table-mode branches,
isolating the retry behaviour under test.
"""
import pytest

import maintain_graph as mg
from agent.models import KBChangeProposal


def _a_real_validation_error():
    """Capture a genuine pydantic ValidationError the node is meant to catch."""
    from pydantic import ValidationError
    try:
        KBChangeProposal.model_validate({})  # missing required fields
    except ValidationError as exc:
        return exc
    raise AssertionError("expected a ValidationError")


class _FakeLLM:
    """Programmable .invoke: each scripted item is returned, or raised if an Exception."""
    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        item = self.script[min(self.calls - 1, len(self.script) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


def _state():
    # planning_context={'sources': []} -> table_mode is False and build_context is skipped.
    return {"paper_text": "Viral load was measured daily by RT-PCR.",
            "screening": None, "attempt": 0, "max_attempts": 3, "messages": [],
            "planning_context": {"sources": []}, "source_verified": False}


def test_retry_recovers_from_a_transient_parse_failure(monkeypatch):
    good = KBChangeProposal(action="no_action", reasoning_summary="ok", confidence=0.0)
    fake = _FakeLLM([_a_real_validation_error(), good])
    monkeypatch.setattr(mg, "proposal_llm", fake)

    out = mg.proposal_node(_state())

    assert fake.calls == 2                        # first failed, retry succeeded
    assert out.get("proposal") is not None
    assert out["proposal"].action == "no_action"
    assert not out.get("proposal_parse_errors")   # recovered -> no parse-error flag


def test_persistent_parse_failure_fails_cleanly(monkeypatch):
    err = _a_real_validation_error()
    fake = _FakeLLM([err, err, err, err])         # always malformed
    monkeypatch.setattr(mg, "proposal_llm", fake)

    out = mg.proposal_node(_state())              # must not raise

    assert fake.calls == mg.PROPOSAL_TRIES        # bounded number of tries
    assert out["proposal"].action == "no_action"
    assert out["proposal"].confidence == 0.0
    assert out.get("proposal_parse_errors")       # clean-failure path engaged
