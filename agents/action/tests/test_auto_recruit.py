"""Offline unit tests for the auto-recruit option.

The option lets a verified recruit of a paper NOT already in the KB be applied without the
human approval pause; an already-represented paper (duplicate data or a DAI label) stays
no_action. These tests exercise the settings resolver and the verification routing/guard
directly, without the full LangGraph run or any model call.
"""
from types import SimpleNamespace as NS

import pytest

import maintain_graph as mg
from agent import settings
from agent.models import KBChangeProposal, ValidationResult


# ---- settings.auto_recruit resolver -------------------------------------------------

def test_auto_recruit_defaults_off():
    assert settings.auto_recruit() is False


def test_auto_recruit_env_override(monkeypatch):
    monkeypatch.setenv("KB_AUTO_RECRUIT", "true")
    assert settings.auto_recruit() is True
    monkeypatch.setenv("KB_AUTO_RECRUIT", "0")
    assert settings.auto_recruit() is False


# ---- routing after verification -----------------------------------------------------

def _recruit():
    return KBChangeProposal(action="recruit", confidence=0.9, reasoning_summary="new data",
                            source_doi="10.0000/new", study_id="NewStudy")


def _approved_recruit_state(**over):
    state = {
        "proposal": _recruit(),
        "verification": NS(approved=True),
        "validation": ValidationResult(valid=True, errors=[], warnings=[]),
        "application_plan": {"operations": [{"after": {}}]},
        "auto_recruit": True,
        "screening": None,
    }
    state.update(over)
    return state


def test_verified_recruit_applies_when_auto_recruit_is_on(kb):
    """A paper with no KB rows, option on, clean verified plan -> applied without a human."""
    assert mg.route_after_verification(_approved_recruit_state()) == "apply"


def test_verified_recruit_still_pauses_when_auto_recruit_is_off(kb):
    assert mg.route_after_verification(_approved_recruit_state(auto_recruit=False)) == "human_review"


def test_auto_recruit_does_not_apply_a_paper_already_in_the_kb(kb):
    """Guard: even with the option on, a recruit of a DOI with existing rows is not applied.
    (Validation blocks it first; this is the final safety net before an unattended write.)"""
    proposal = KBChangeProposal(action="recruit", confidence=0.9, reasoning_summary="x",
                                source_doi="10.0000/p1", study_id=None)   # p1 has rows in the kb fixture
    assert mg.route_after_verification(_approved_recruit_state(proposal=proposal)) == "human_review"


def test_auto_recruit_does_not_apply_a_dai_paper(kb):
    from conftest import make_record
    dai = make_record("p2", "DAI")           # p2 DOI has no rows, but the label is DAI
    proposal = KBChangeProposal(action="recruit", confidence=0.9, reasoning_summary="x",
                                source_doi="10.0000/p2", study_id=None)
    state = _approved_recruit_state(proposal=proposal, screening=dai)
    assert mg.route_after_verification(state) == "human_review"


def test_auto_recruit_still_pauses_when_warnings_present(kb):
    warned = ValidationResult(valid=True, errors=[], warnings=["something to confirm"])
    assert mg.route_after_verification(_approved_recruit_state(validation=warned)) == "human_review"


def test_auto_recruit_does_not_affect_revise(kb):
    revise = KBChangeProposal(action="revise", confidence=0.9, reasoning_summary="x",
                              source_doi="10.0000/new", study_id="NewStudy")
    assert mg.route_after_verification(_approved_recruit_state(proposal=revise)) == "human_review"


def test_clean_no_action_still_needs_no_human(kb):
    no_action = KBChangeProposal(action="no_action", confidence=0.0, reasoning_summary="already represented")
    state = _approved_recruit_state(proposal=no_action, application_plan=None)
    assert mg.route_after_verification(state) == "no_change"


def test_every_verify_route_is_a_registered_graph_edge():
    """Regression: `apply` (and every other route route_after_verification can return) must be a
    destination registered on the compiled `verify` branch, or LangGraph raises KeyError at run
    time. This guards the graph wiring, which the routing-function unit tests above do not touch."""
    edges = mg.builder.branches["verify"]["route_after_verification"].ends
    for route in ("retry_verification", "human_review", "apply", "no_change", "failed"):
        assert route in edges, f"route {route!r} is not wired into the verify branch"
