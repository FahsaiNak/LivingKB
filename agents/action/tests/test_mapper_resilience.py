"""The Mapper's model wrapper tolerates a malformed structured reply.

A local qwen3 model occasionally returns prose or a truncated object that the structured parser
rejects (OutputParserException). The wrapper retries with a nudge and, on persistent failure,
returns None rather than raising, so the Mapper keeps whatever deterministic repair it already made
instead of marking the whole amendment failed.
"""
from langchain_core.exceptions import OutputParserException

import agent.planning as planning
from agent import llm as llm_module


def _install(monkeypatch, structured_obj):
    # conftest sets KB_MAPPER=off for the whole suite (no model server); enable it for these tests.
    monkeypatch.setenv("KB_MAPPER", "on")
    monkeypatch.setattr(llm_module, "make_chat_model", lambda role="main": object())
    monkeypatch.setattr(llm_module, "structured", lambda chat, schema, role="main": structured_obj)


def test_mapper_complete_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    class Flaky:
        def invoke(self, messages):
            calls["n"] += 1
            if calls["n"] < 3:
                raise OutputParserException("Invalid json output: ")
            return {"bindings": {}, "issues": []}

    _install(monkeypatch, Flaky())
    complete = planning._mapper_complete()
    assert complete("sys", "user", {"type": "object"}) == {"bindings": {}, "issues": []}
    assert calls["n"] == 3   # two failed parses, third succeeds


def test_mapper_complete_returns_none_on_persistent_parse_failure(monkeypatch):
    calls = {"n": 0}

    class AlwaysBad:
        def invoke(self, messages):
            calls["n"] += 1
            raise OutputParserException("bad")

    _install(monkeypatch, AlwaysBad())
    complete = planning._mapper_complete()
    assert complete("sys", "user", {"type": "object"}) is None   # no exception propagates
    assert calls["n"] == 3   # bounded retries, then give up


def test_mapper_complete_disabled_by_env(monkeypatch):
    monkeypatch.setenv("KB_MAPPER", "off")
    assert planning._mapper_complete() is None
