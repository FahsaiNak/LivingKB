"""Token-usage tracker: counts across providers/wrappers and logs per run when enabled."""
import json
from types import SimpleNamespace as NS

from agent import usage


def _result(input_tokens, output_tokens):
    """A minimal LLMResult-shaped object with usage on the generation message."""
    message = NS(usage_metadata={"input_tokens": input_tokens, "output_tokens": output_tokens,
                                 "total_tokens": input_tokens + output_tokens})
    return NS(generations=[[NS(message=message)]], llm_output={})


def test_tracker_sums_message_usage_across_calls():
    usage.reset_usage()
    usage.TRACKER.on_llm_end(_result(100, 20))
    usage.TRACKER.on_llm_end(_result(50, 10))
    snap = usage.get_usage()
    assert snap == {"input_tokens": 150, "output_tokens": 30, "total_tokens": 180, "model_calls": 2}


def test_tracker_reads_llm_output_fallback_when_message_usage_is_absent():
    usage.reset_usage()
    fallback = NS(generations=[[NS(message=NS(usage_metadata=None))]],
                  llm_output={"token_usage": {"prompt_tokens": 7, "completion_tokens": 3}})
    usage.TRACKER.on_llm_end(fallback)
    assert usage.get_usage()["total_tokens"] == 10


def test_tracker_counts_zero_when_a_response_reports_no_usage():
    usage.reset_usage()
    usage.TRACKER.on_llm_end(NS(generations=[], llm_output={}))
    assert usage.get_usage() == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "model_calls": 1}


def test_record_run_without_log_env_returns_snapshot_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("KB_TOKEN_LOG", raising=False)
    usage.reset_usage()
    usage.TRACKER.on_llm_end(_result(5, 5))
    snap = usage.record_run("t1", doi="10.x/y", status="no_change")
    assert snap["total_tokens"] == 10
    assert not list(tmp_path.iterdir())   # nothing written


def test_record_run_appends_one_json_line_when_log_env_is_set(monkeypatch, tmp_path):
    log = tmp_path / "tok.jsonl"
    monkeypatch.setenv("KB_TOKEN_LOG", str(log))
    usage.reset_usage()
    usage.TRACKER.on_llm_end(_result(12, 8))
    usage.record_run("thread-1", screening_key="k", doi="10.x/y", status="kb_updated",
                     extra={"stream": "sid1"})
    entry = json.loads(log.read_text().strip())
    assert entry["doi"] == "10.x/y" and entry["total_tokens"] == 20
    assert entry["stream"] == "sid1" and entry["status"] == "kb_updated"
