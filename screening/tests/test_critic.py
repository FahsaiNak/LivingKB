"""Critic evidence must route valid challenges and retain failed review issues."""
from types import SimpleNamespace

import pytest

from core.steps import after_critic, after_gate, critic, gate, init_state
from core.paper import load_paper
from core.tools import ToolBox


@pytest.mark.parametrize("valid", [False, True])
def test_kb_challenge_requires_tool_citation(valid):
    state = init_state("p4")
    box = ToolBox(load_paper("p4"), "librarian", 0)
    call = box.call("kb_lookup", {"query": "FICTCOHORT"})
    evidence = ([{"tool_call_id": call["id"]}] if valid else
                [{"quote": "DOI:10.0000/synthetic.doe2025-journal"}])
    state.update(tool_log=box.calls, deciding=["kb_relation"], label="DAI",
                 rule="R3: KB relation = same_doi",
                 facts={"kb_relation": {"value": "same_doi", "owner": "librarian",
                        "evidence": [{"tool_call_id": call["id"]}]}})

    class LLM:
        def complete(self, *args, **kwargs):
            return {"verdicts": [{"fact": "kb_relation", "position": "challenge",
                    "proposed_value": "same_cohort", "evidence": evidence}]}

    state.update(critic(state, SimpleNamespace(llm=LLM())))
    assert state["critic_agreed"] is False
    if valid:
        assert after_critic(state) == ["librarian"]
    else:
        assert state["unresolved"] == ["kb_relation"]
        assert after_critic(state) == ["resolve_provenance"]
        state.update(gate(state, None))
        assert any("Unresolved Critic" in reason for reason in state["escalate_reasons"])
        assert after_gate(state) == "curator"


def test_final_round_invalid_challenge_remains_unresolved():
    state = init_state("p4")
    state.update(debate_round=2, challenges={"kb_relation": {}},
                 facts={"kb_relation": {"value": "same_doi"}})

    class LLM:
        def complete(self, *args, **kwargs):
            return {"verdicts": [{"fact": "kb_relation", "position": "challenge",
                    "proposed_value": "same_cohort", "evidence": [{"tool_call_id": "missing"}]}]}

    assert critic(state, SimpleNamespace(llm=LLM()))["unresolved"] == ["kb_relation"]
