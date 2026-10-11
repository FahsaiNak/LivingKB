"""The agent loop, tools and hand-off files, with a scripted model and fake sources (offline)."""
import json
import subprocess
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from agent import agent, make_deps
from claude_cli_model import ClaudeCLI, claude_cli_model
from core import sources
from core.kb import KnownPapers, title_similarity
from core.validate import check_meta

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).parent / "data"
KNOWN_DOI = "10.1000/already.in.kb"
NEW_DOI = "10.1000/new.paper"


# ------------------------------------------------------------------ KB and DOIs

def test_normalize_doi():
    assert sources.normalize_doi("https://doi.org/10.1101/2025.02.01.636082v1") == "10.1101/2025.02.01.636082"
    assert sources.normalize_doi("DOI:10.1038/S41591-020-0877-5") == "10.1038/s41591-020-0877-5"
    assert sources.doi_version("10.1101/2025.02.01.636082v2") == "v2"
    assert sources.normalize_doi("10.64898/2026.07.24.26358855v1") == "10.64898/2026.07.24.26358855"
    assert sources.is_rxiv("10.64898/2026.07.24.26358855") and not sources.is_rxiv("10.1038/x")


def test_known_papers(tmp_path):
    kb = tmp_path / "kb.csv"
    kb.write_text("study_id,doi,title,cohort,status\n"
                  f"Doe2025,{KNOWN_DOI},Household viral load kinetics in FICTCOHORT,FICT,DIGESTED\n")
    known = KnownPapers(kb, None, tmp_path)
    assert known.lookup("https://doi.org/" + KNOWN_DOI.upper())["study_id"] == "Doe2025"
    assert known.lookup(NEW_DOI) is None
    assert known.similar_titles("Viral load kinetics in the FICTCOHORT household study")[0]["doi"] == KNOWN_DOI
    assert title_similarity("A B C", "") == 0.0


# ------------------------------------------------------------------ fake world

def fake_record(doi, title, pmcid=None):
    return {"doi": doi, "title": title, "authors": ["Doe", "Roe", "Poe"], "journal": "J Test",
            "date": "2025-01-01", "is_preprint": False, "pmcid": pmcid, "epmc_id": "MED/1",
            "open_access": True, "pdf_urls": [],
            "abstract": "Household cohorts with daily sampling are rare and valuable for kinetics. "
                        "We measured viral RNA daily in 40 participants for 14 days after enrolment."}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Europe PMC returns one known and one new paper; the new one has PMC XML."""
    records = {KNOWN_DOI: fake_record(KNOWN_DOI, "Old study"),
               NEW_DOI: fake_record(NEW_DOI, "Daily viral load in a synthetic household cohort",
                                    pmcid="PMC0000001")}
    xml = (DATA / "mini_jats.xml").read_bytes().replace(
        b"</body>", b"<sec><title>Discussion</title><p>" + b"Padding sentence. " * 150 + b"</p></sec></body>")
    monkeypatch.setattr(sources, "epmc_search", lambda http, q, n=10: list(records.values()))
    monkeypatch.setattr(sources, "epmc_search_with_count",
                        lambda http, q, n=10: (len(records), list(records.values())))
    monkeypatch.setattr(sources, "epmc_by_doi", lambda http, doi: records.get(sources.normalize_doi(doi)))
    monkeypatch.setattr(sources, "epmc_fulltext_xml", lambda http, pmcid: xml)
    monkeypatch.setattr(sources, "openalex_work", lambda http, doi: (None, None))
    monkeypatch.setattr(sources, "preprint_versions", lambda http, doi: [])
    kb = tmp_path / "kb.csv"
    kb.write_text(f"study_id,doi,title,cohort,status\nOld2020,{KNOWN_DOI},Old study,,DIGESTED\n")
    deps = make_deps(ROOT / "domains/opkc.toml", tmp_path / "inbox", kb_index=kb,
                     gold_labels={NEW_DOI: "DE"})
    deps.domain.min_searches = 0
    return deps


def scripted(steps):
    """A model that plays back fixed tool calls, then returns the report."""
    seen = []

    def fn(messages, info):
        seen.append(messages)
        i = sum(isinstance(m, ModelResponse) for m in messages)
        if i < len(steps):
            return ModelResponse(parts=[ToolCallPart(name, args) for name, args in steps[i]])
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {
            "summary": "done", "delivered": [{"doi": NEW_DOI, "paper_id": "10_1000_new_paper",
                                              "why_in_scope": "daily viral load"}],
            "skipped": [{"doi": KNOWN_DOI, "reason": "already_known"}]})])
    return FunctionModel(fn), seen


def tool_results(messages, name):
    return [p.content for m in messages for p in m.parts
            if isinstance(p, ToolReturnPart) and p.tool_name == name]


# ------------------------------------------------------------------ agent loop

def test_agent_run_delivers_screener_files(world):
    model, seen = scripted([[("search_literature", {"query": "viral load"})],
                            [("retrieve_paper", {"doi": NEW_DOI})]])
    result = agent.run_sync("find papers", deps=world, model=model)

    search = tool_results(seen[-1], "search_literature")[0]
    assert search["already_known_hidden"] == 1          # the KB paper is counted, not listed
    assert [l.split(" | ")[0] for l in search["new_candidates"]] == [NEW_DOI]

    pid = "10_1000_new_paper"
    folder = world.inbox / pid
    meta = json.loads((folder / f"{pid}.meta.json").read_text())
    assert check_meta(meta) == []
    assert meta["paper_md"] == "paper.md" and meta["retrieval"]["route"] == "jats_pmc"
    assert meta["content_hash"].startswith("sha256:")
    assert (folder / "paper.md").read_text().startswith("# Daily viral load")

    # inbox/papers.json has the fields screening/core/paper.py load_paper() reads.
    index = json.loads((world.inbox / "papers.json").read_text())
    assert index[pid]["file"] == f"{pid}/paper.md" and index[pid]["gold_label"] == "DE"
    assert result.output.delivered[0].doi == NEW_DOI
    assert [s["tool"] for s in world.trace] == ["search_literature", "retrieve_paper"]


def test_known_papers_and_budget_are_enforced_by_code(world):
    world.domain.max_papers = 1
    model, seen = scripted([[("retrieve_paper", {"doi": KNOWN_DOI})],
                            [("retrieve_paper", {"doi": NEW_DOI})],
                            [("retrieve_paper", {"doi": "10.1000/third"})]])
    agent.run_sync("find papers", deps=world, model=model)
    results = tool_results(seen[-1], "retrieve_paper")
    assert "already known" in results[0]["reason"]
    assert results[1]["delivered"] is True
    assert "budget reached" in results[2]["reason"]


def test_survey_minimum_is_enforced_by_code(world):
    world.domain.min_searches = 2
    model, seen = scripted([[("retrieve_paper", {"doi": NEW_DOI})],
                            [("search_literature", {"query": "a"}), ("search_literature", {"query": "b"})],
                            [("retrieve_paper", {"doi": NEW_DOI})]])
    agent.run_sync("find papers", deps=world, model=model)
    results = tool_results(seen[-1], "retrieve_paper")
    assert "survey first: 0 of 2" in results[0]["reason"]
    assert results[1]["delivered"] is True


# ------------------------------------------------------------------ claude -p adapter

def test_claude_cli_adapter_turns_json_into_tool_calls(world, monkeypatch):
    calls = []

    def fake_run(cmd, input, capture_output, text, timeout, cwd):
        calls.append({"cmd": cmd, "input": input})
        n = len(calls)
        out = ({"thought": "search first", "actions": [{"action": "search_literature",
                                                        "args": {"query": "viral load"}}]}
               if n == 1 else
               {"thought": "done", "actions": [{"action": "final_result", "args": {"summary": "ok"}}]})
        payload = {"structured_output": out, "total_cost_usd": 0.01, "num_turns": 2,
                   "usage": {"input_tokens": 5, "cache_read_input_tokens": 1000,
                             "cache_creation_input_tokens": 200, "output_tokens": 50}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    model = claude_cli_model("sonnet")
    result = agent.run_sync("find papers", deps=world, model=model)

    assert result.output.summary == "ok"
    assert "--tools" in calls[0]["cmd"] and calls[0]["cmd"][calls[0]["cmd"].index("--tools") + 1] == ""
    assert "--strict-mcp-config" in calls[0]["cmd"]
    assert "RESULT of search_literature" in calls[1]["input"]  # tool results go back to Claude
    log = model.function.calls
    assert len(log) == 2 and log[0]["cost_usd"] == 0.01 and log[0]["actions"] == ["search_literature"]
    assert isinstance(model.function, ClaudeCLI)


def test_claude_cli_adapter_does_not_finish_while_other_calls_are_pending(world, monkeypatch):
    """If Claude lists searches and the final answer in one turn, the searches run first."""
    answers = iter([
        {"thought": "search and finish", "actions": [
            {"action": "search_literature", "args": {"query": "viral load"}},
            {"action": "final_result", "args": {"summary": "too early"}}]},
        {"thought": "done", "actions": [{"action": "final_result", "args": {"summary": "after search"}}]}])

    def fake_run(cmd, input, capture_output, text, timeout, cwd):
        payload = {"structured_output": next(answers), "total_cost_usd": 0.0, "usage": {}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = agent.run_sync("find papers", deps=world, model=claude_cli_model("sonnet"))
    assert result.output.summary == "after search"
    assert [s["tool"] for s in world.trace] == ["search_literature"]


def test_claude_cli_adapter_reasks_when_model_quits_before_starting(world, monkeypatch):
    """A model that 'gives up' before running any action is asked once more, and the
    tokens of both attempts are counted."""
    answers = iter([
        {"thought": "tools unavailable", "actions": [{"action": "final_result", "args": {"summary": "gave up"}}]},
        {"thought": "start", "actions": [{"action": "search_literature", "args": {"query": "x"}}]},
        {"thought": "done", "actions": [{"action": "final_result", "args": {"summary": "worked"}}]}])
    prompts = []

    def fake_run(cmd, input, capture_output, text, timeout, cwd):
        prompts.append(input)
        payload = {"structured_output": next(answers), "total_cost_usd": 0.5, "usage": {"output_tokens": 10}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    model = claude_cli_model("haiku")
    result = agent.run_sync("find papers", deps=world, model=model)
    assert result.output.summary == "worked"
    assert "tried to finish before any action had run" in prompts[1]
    first = model.function.calls[0]
    assert first["attempts"] == 2 and first["cost_usd"] == 1.0 and first["output_tokens"] == 20
