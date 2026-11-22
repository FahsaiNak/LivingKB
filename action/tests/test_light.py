"""The light real-model path (agent/light.py), with a scripted `ask` standing in for the model.

Needs no langgraph, pydantic or Ollama. Everything except the model call is real: the prompt
builder, KB context, validation, review, the CSV edit, and the status write-back. Runs on
both screener variants. Real-KB tests skip when data/kb/opkc.csv / ../KB/opkc/schema.json
are missing.
"""
import builtins
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import helpers
from agent import database as db, light

USAGE = {"calls": 1, "prompt_tokens": 100, "output_tokens": 50, "seconds": 0.1}
BAD_QUOTE = "All twelve ferrets were sampled hourly for a month."


def scripted_ask(decisions):
    """Stands in for the model; the last decision repeats. Records every prompt."""
    queue, prompts = list(decisions), []

    def ask(system, user):
        prompts.append(user)
        return (queue.pop(0) if len(queue) > 1 else queue[0]), dict(USAGE)
    ask.prompts = prompts
    return ask


def recruit(root, quote=None, fields=None):
    rec = helpers.record(root, "p1")
    return {"action": "recruit", "reasoning": "New open per-animal data.", "confidence": 0.8,
            "evidence_quote": quote or helpers.quotes(rec)[0],
            "changes": [{"field": f, "new_value": v} for f, v in (fields or {"Pathogen": "Influenza"}).items()]}


def revise(root, target, field, old, new):
    rec = helpers.record(root, "p4")
    return {"action": "revise", "reasoning": "Corrected value.", "confidence": 0.7,
            "evidence_quote": helpers.quotes(rec)[0], "target": target,
            "changes": [{"field": field, "old_value": old, "new_value": new}]}


NO_ACTION = {"action": "no_action", "reasoning": "The KB already matches.", "confidence": 0.9, "evidence_quote": ""}


def no_human(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda *a: (_ for _ in ()).throw(AssertionError("asked a human")))


def run(root, pid, ask, tmp_path, **kw):
    key = helpers.doi(root, pid)
    kw.setdefault("approve", True)  # This helper explicitly approves isolated test diffs.
    out = light.run_light(root, key, ask=ask, allow_demo=True, proposals_dir=tmp_path / "proposals",
                          log=lambda *_: None, **kw)
    return out, helpers.index(root)[key]


# ------------------------------------------------------------ the prompt
def test_prompt_has_what_the_model_needs_and_stays_small(screener_output, opkc_kb):
    rec = helpers.record(screener_output, "p4")
    system, user = light.build_prompt(rec, helpers.paper_text(screener_output, "p4"), light.kb_context(rec))
    assert "label: DAI" in user and "FICTCOHORT" in user                     # label and the paper
    assert "Matched KB study Doe2025 (same_cohort): 3 rows" in user          # context fetched by code
    assert "PREFER THIS WHEN UNSURE" in system
    assert len(system) + len(user) < 9000                                     # ~2k tokens: fits a 4k window


def test_rejected_answers_are_quoted_back_to_the_model(screener_output, opkc_kb):
    rec = helpers.record(screener_output, "p1")
    _, user = light.build_prompt(rec, "text", "ctx", errors=["Evidence e1 is not verifiable"])
    assert "YOUR PREVIOUS ANSWER WAS REJECTED" in user and "Evidence e1 is not verifiable" in user


# ------------------------------------------------------------ outcomes
def test_p1_recruit_is_saved_for_manual_apply_and_the_kb_is_untouched(screener_output, opkc_kb, tmp_path):
    before = (opkc_kb / "data/kb/opkc.csv").read_bytes()
    out, entry = run(screener_output, "p1", scripted_ask([recruit(screener_output)]), tmp_path)
    assert out["status"] == "approved_manual" and "RECRUIT" in out["failure"][0]
    assert entry["processing_status"] == "kb_proposal_approved"
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    assert saved["decision"] == "approved" and saved["proposal"]["source_doi"] == helpers.doi(screener_output, "p1")
    assert (opkc_kb / "data/kb/opkc.csv").read_bytes() == before
    assert out["usage"]["calls"] == 1


def test_a_clean_no_action_needs_no_human(screener_output, opkc_kb, tmp_path, monkeypatch):
    no_human(monkeypatch)
    out, entry = run(screener_output, "p4", scripted_ask([NO_ACTION]), tmp_path)
    assert out["status"] == "no_change" and entry["processing_status"] == "kb_no_change"


def test_light_revise_is_a_manual_recommendation(screener_output, opkc_kb, tmp_path):
    csv = opkc_kb / "data/kb/opkc.csv"
    before = csv.read_text().splitlines()
    target = {"StudyID": "Doe2025", "GlobalIndivID": "Doe2025_FC001", "TimeDays": "1"}
    out, entry = run(screener_output, "p4", scripted_ask([revise(screener_output, target, "BiomarkerQuantity", "7.0", "7.1")]), tmp_path)
    assert out["status"] == "approved_manual" and entry["processing_status"] == "kb_proposal_approved"
    after = csv.read_text().splitlines()
    assert after == before
    saved = json.loads(Path(entry["kb_proposal_path"]).read_text())
    assert saved["proposal"]["study_id"] == "Doe2025"                          # stamped from kb_match


def test_a_rejection_leaves_the_kb_alone(screener_output, opkc_kb, tmp_path):
    before = (opkc_kb / "data/kb/opkc.csv").read_bytes()
    target = {"StudyID": "Doe2025", "GlobalIndivID": "Doe2025_FC001", "TimeDays": "1"}
    out, entry = run(screener_output, "p4", scripted_ask([revise(screener_output, target, "BiomarkerQuantity", "7.0", "7.1")]),
                     tmp_path, approve=False)
    assert out["status"] == "rejected" and entry["processing_status"] == "kb_proposal_rejected"
    assert (opkc_kb / "data/kb/opkc.csv").read_bytes() == before


# ------------------------------------------------------------ retries
def test_validation_errors_are_fed_back_and_the_second_attempt_can_succeed(screener_output, opkc_kb, tmp_path):
    ask = scripted_ask([recruit(screener_output, quote=BAD_QUOTE), recruit(screener_output)])
    out, entry = run(screener_output, "p1", ask, tmp_path)
    assert len(ask.prompts) == 2 and "not verifiable" in ask.prompts[1]
    assert out["status"] == "approved_manual" and out["usage"]["calls"] == 2


def test_it_gives_up_after_the_attempt_limit(screener_output, opkc_kb, tmp_path):
    ask = scripted_ask([recruit(screener_output, quote=BAD_QUOTE)])
    out, entry = run(screener_output, "p1", ask, tmp_path, attempts=2)
    assert len(ask.prompts) == 2 and out["status"] == "failed"
    assert entry["processing_status"] == "kb_agent_failed" and entry["screening_label"] == "DE"


def test_cut_off_json_and_unknown_actions_are_retried(screener_output, opkc_kb, tmp_path):
    ask = scripted_ask([{"_invalid": "Your answer was not valid JSON; it may have been cut off"},
                        {"action": "delete_everything", "reasoning": "x", "confidence": 1, "evidence_quote": ""},
                        recruit(screener_output)])
    out, _ = run(screener_output, "p1", ask, tmp_path, attempts=3)
    assert "cut off" in ask.prompts[1] and "Unknown action" in ask.prompts[2]
    assert out["status"] == "approved_manual"


def test_to_proposal_is_forgiving_about_sloppy_answers():
    rec = {"paper_id": "px", "record_id": "r1", "paper": {"doi": "10.1/x"}}
    p = light.to_proposal({"action": "no_action", "reasoning": "r", "confidence": "high", "target": {"StudyID": ""},
                           "changes": [{"field": "", "new_value": "x"}]}, rec)
    assert p.confidence == 0.0 and p.target_rows == [] and p.changes == [] and p.evidence == []
    assert light.to_proposal({"action": "no_action", "reasoning": "", "confidence": 7}, rec).confidence == 1.0


# ------------------------------------------------------------ the model call itself (a fake `ollama` package)
class ResponseError(Exception):
    pass


class FakeClient:
    def __init__(self, replies, reject_think=False):
        self.replies, self.calls, self.generated, self.reject_think = list(replies), [], [], reject_think

    def chat(self, **kw):
        self.calls.append(kw)
        if self.reject_think and "think" in kw:
            raise ResponseError("model does not support thinking")
        return NS(message=NS(content=self.replies.pop(0)), prompt_eval_count=321, eval_count=45)

    def generate(self, **kw):
        self.generated.append(kw)


@pytest.fixture
def fake_ollama(monkeypatch):
    monkeypatch.setitem(sys.modules, "ollama", NS(ResponseError=ResponseError, Client=lambda: None))


def test_the_model_call_is_configured_to_be_light(fake_ollama):
    client = FakeClient([json.dumps(NO_ACTION)])
    decision, usage = light.ollama_ask("qwen3:4b", "sys", "usr", client=client)
    kw = client.calls[0]
    assert kw["think"] is False and kw["format"] == light.LIGHT_SCHEMA and kw["keep_alive"] == "2m"
    assert kw["options"] == {"temperature": 0, "num_ctx": 4096, "num_predict": 700}
    assert decision["action"] == "no_action"
    assert (usage["calls"], usage["prompt_tokens"], usage["output_tokens"]) == (1, 321, 45)


def test_cpu_threads_and_limits_are_passed_through(fake_ollama):
    client = FakeClient([json.dumps(NO_ACTION)])
    light.ollama_ask("m", "s", "u", threads=2, num_ctx=2048, max_tokens=300, client=client)
    assert client.calls[0]["options"] == {"temperature": 0, "num_ctx": 2048, "num_predict": 300, "num_thread": 2}


def test_a_model_without_a_thinking_switch_is_retried_without_it(fake_ollama):
    client = FakeClient([json.dumps(NO_ACTION)], reject_think=True)
    decision, _ = light.ollama_ask("llama3.2:3b", "s", "u", client=client)
    assert len(client.calls) == 2 and "think" not in client.calls[1] and decision["action"] == "no_action"


def test_truncated_json_becomes_a_retryable_error(fake_ollama):
    decision, _ = light.ollama_ask("m", "s", "u", client=FakeClient(['{"action": "recr']), max_tokens=300)
    assert "cut off at 300 tokens" in decision["_invalid"]


def test_unload_asks_ollama_to_free_the_model(fake_ollama):
    client = FakeClient([])
    light.unload("qwen3:4b", client=client)
    assert client.generated == [{"model": "qwen3:4b", "prompt": "", "keep_alive": 0}]


# ------------------------------------------------------------ on the real KB and schema
def test_the_prompt_stays_small_on_the_real_kb(screener_output, real_env):
    rec = helpers.record(screener_output, "p1")
    _, user = light.build_prompt(rec, helpers.paper_text(screener_output, "p1"), light.kb_context(rec))
    assert "Essential columns every new row needs: " in user and "IndivID" in user
    assert "Pathogen:" in user and "SARS-CoV-2" in user                    # the KB's own vocabulary
    assert len(user) < 9000


def test_a_real_row_revise_through_light_is_saved_without_mutation(screener_output, kb_copy, real_df, tmp_path):
    row = db.find_unique_row(real_df)
    helpers.repoint_p4(screener_output, row)
    target = {"StudyID": row["StudyID"], "GlobalIndivID": row["GlobalIndivID"], "TimeDays": row["TimeDays"]}
    new = db.bump(row["BiomarkerQuantity"])
    out, entry = run(screener_output, "p4", scripted_ask(
        [revise(screener_output, target, "BiomarkerQuantity", row["BiomarkerQuantity"], new)]), tmp_path)
    assert out["status"] == "approved_manual"
    diff = db.diff_kb(kb_copy.original, kb_copy.path)
    assert diff["changed_cells"] == 0


def test_a_dai_study_missing_from_the_real_csv_is_not_waved_through(screener_output, kb_copy, tmp_path, monkeypatch):
    """Even a clean no_action is shown to a human when the screener's KB study is not in the CSV."""
    asked, before = [], kb_copy.sha()
    monkeypatch.setattr(builtins, "input", lambda *a: asked.append(1) or "approve")
    out, entry = run(screener_output, "p4", scripted_ask([NO_ACTION]), tmp_path, interactive=True)
    assert asked and out["status"] == "no_change"
    assert any("Doe2025" in w and "no rows" in w for w in out["warnings"])
    assert kb_copy.sha() == before
