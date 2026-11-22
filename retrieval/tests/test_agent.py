"""The agent loop, tools and hand-off files, with a scripted model and fake sources (offline)."""
import json
from pathlib import Path

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

from agent import run_agent, make_deps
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
    monkeypatch.setattr(sources, "pmc_oai_xml", lambda *a: None)
    monkeypatch.setattr(sources, "pmc_by_title", lambda *a: None)
    monkeypatch.setattr(sources, "openalex_work", lambda http, doi: (None, None))
    monkeypatch.setattr(sources, "preprint_versions", lambda http, doi: [])
    kb = tmp_path / "kb.csv"
    kb.write_text(f"study_id,doi,title,cohort,status\nOld2020,{KNOWN_DOI},Old study,,DIGESTED\n")
    deps = make_deps(ROOT / "domains/opkc.toml", tmp_path / "inbox", kb_index=kb,
                     gold_labels={NEW_DOI: "DE"})
    deps.domain.min_searches = 0
    return deps


class ScriptedModel(BaseChatModel):
    steps: list
    final: dict = Field(default_factory=lambda: {"summary": "done"})
    seen: list = Field(default_factory=list)
    output_name: str = ""

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        names = [convert_to_openai_tool(t)["function"]["name"] for t in tools]
        self.output_name = next(n for n in names if n.endswith("Report"))
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        i = len(self.seen)
        self.seen.append(list(messages))
        calls = self.steps[i] if i < len(self.steps) else [(self.output_name, self.final)]
        msg = AIMessage(content="", tool_calls=[
            {"name": n or self.output_name, "args": a, "id": f"call-{i}-{j}"}
            for j, (n, a) in enumerate(calls)])
        return ChatResult(generations=[ChatGeneration(message=msg)])


def tool_results(model, name):
    return [m.content for m in model.seen[-1] if isinstance(m, ToolMessage) and m.name == name]


def test_agent_run_delivers_screener_files(world):
    model = ScriptedModel(steps=[[("search_literature", {"query": "viral load"})],
                               [("retrieve_paper", {"doi": NEW_DOI})]], final={
        "summary": "done", "delivered": [{"doi": NEW_DOI, "paper_id": "10_1000_new_paper",
                                             "why_in_scope": "daily viral load"}]})
    result = run_agent("find papers", world, model)
    search = json.loads(tool_results(model, "search_literature")[0])
    assert search["already_known_hidden"] == 1
    assert [l.split(" | ")[0] for l in search["new_candidates"]] == [NEW_DOI]
    pid = "10_1000_new_paper"
    folder = world.inbox / pid
    meta = json.loads((folder / f"{pid}.meta.json").read_text())
    assert check_meta(meta) == []
    assert meta["paper_md"] == "paper.md" and meta["retrieval"]["route"] == "jats_pmc"
    assert (folder / "paper.md").read_text().startswith("# Daily viral load")
    index = json.loads((world.inbox / "papers.json").read_text())
    assert index[pid]["file"] == f"{pid}/paper.md"
    assert result.output.delivered[0].doi == NEW_DOI


def test_known_and_parallel_delivery_budgets(world):
    world.domain.max_papers = 1
    model = ScriptedModel(steps=[[("retrieve_paper", {"doi": KNOWN_DOI})],
        [("retrieve_paper", {"doi": NEW_DOI}), ("retrieve_paper", {"doi": "10.1000/third"})]])
    run_agent("find papers", world, model)
    results = [json.loads(r) for r in tool_results(model, "retrieve_paper")]
    assert "already known" in results[0]["reason"]
    assert sum(r["delivered"] for r in results) == 1
    assert "budget reached" in results[-1]["reason"]


def test_survey_minimum_and_single_doi_exemption(world):
    world.domain.min_searches = 2
    model = ScriptedModel(steps=[[("retrieve_paper", {"doi": NEW_DOI})],
        [("search_literature", {"query": "a"}), ("search_literature", {"query": "b"})],
        [("retrieve_paper", {"doi": NEW_DOI})]])
    run_agent("find papers", world, model)
    results = [json.loads(r) for r in tool_results(model, "retrieve_paper")]
    assert "survey first: 0 of 2" in results[0]["reason"]
    assert results[1]["delivered"]


def test_final_report_cannot_invent_delivery(world):
    model = ScriptedModel(steps=[[(None, {"summary": "made up", "delivered": [
        {"doi": NEW_DOI, "paper_id": "fake", "why_in_scope": "fake"}]})]])
    result = run_agent("find papers", world, model)
    assert not result.output.delivered
    assert any("not delivered" in str(m.content) for m in model.seen[-1] if isinstance(m, ToolMessage))


def test_malformed_tool_call_recovers(world):
    model = ScriptedModel(steps=[[("search_literature", {})],
                               [("search_literature", {"query": "viral load"})]])
    run_agent("find papers", world, model)
    assert any(s["tool"] == "search_literature" for s in world.trace)
    assert len(model.seen) == 3


def test_model_request_limit(world):
    world.domain.max_model_requests = 2
    model = ScriptedModel(steps=[[("kb_overview", {})]] * 10)
    with pytest.raises(Exception, match="limit|Limit"):
        run_agent("find papers", world, model)
    assert len(model.seen) == 2


def test_malformed_final_reports_have_three_recoveries(world):
    model = ScriptedModel(steps=[[(None, {"summary": []})]] * 10)
    with pytest.raises(Exception, match="structured|report|validation"):
        run_agent("find papers", world, model)
    assert len(model.seen) <= 4


def test_agent_exposes_explicit_langgraph_nodes_and_edges(world):
    from agent import build_agent
    graph = build_agent(world, ScriptedModel(steps=[])).get_graph()
    assert {"model", "tools", "validate_report"} <= set(graph.nodes)
    assert any(e.source == "tools" and e.target == "model" for e in graph.edges)


def test_report_submitted_alongside_delivery_waits_for_tool_result(world):
    model = ScriptedModel(steps=[[("retrieve_paper", {"doi": NEW_DOI}),
        ("RetrievalReport", {"summary": "too early"})]])
    result = run_agent("retrieve", world, model)
    assert result.output.summary == "done"
    assert len(result.output.delivered) == 1
    assert len(model.seen) == 2


def test_source_failures_do_not_consume_malformed_call_retries(world, monkeypatch):
    import httpx
    def unavailable(*args):
        raise httpx.ConnectError("source temporarily unavailable")
    monkeypatch.setattr(sources, "epmc_search_with_count", unavailable)
    model = ScriptedModel(steps=[[("search_literature", {"query": "viral load"})]] * 4)
    result = run_agent("survey", world, model)
    assert result.output.summary == "done"
    assert len([s for s in world.trace if s["status"] == "error"]) == 4


def test_malformed_calls_are_bounded_separately(world):
    model = ScriptedModel(steps=[[("search_literature", {})]] * 10)
    with pytest.raises(RuntimeError, match="three recovery"):
        run_agent("survey", world, model)
    assert len(model.seen) == 4


def test_with_data_report_cannot_finish_before_inspecting_linked_sources(world):
    world.with_data = True
    model = ScriptedModel(steps=[[("retrieve_paper", {"doi": NEW_DOI})],
        [("discover_data_sources", {"paper_id": "10_1000_new_paper"})]])
    with pytest.raises(RuntimeError, match="report validation"):
        run_agent("retrieve paper and data", world, model)
    assert any("Inspect" in str(m.content) for m in model.seen[-1] if isinstance(m, ToolMessage))


def test_with_data_can_finish_when_linked_repository_is_unavailable(world):
    import httpx
    world.with_data = True
    def unavailable(*a, **k):
        raise httpx.ConnectError("repository temporarily unavailable")
    world.http.get_public = unavailable
    pid = "10_1000_new_paper"
    model = ScriptedModel(steps=[[("retrieve_paper", {"doi": NEW_DOI})],
        [("discover_data_sources", {"paper_id": pid})],
        [("discover_data_sources", {"paper_id": pid, "url": "https://github.com/example/cohort"})]],
        final={"summary": "Paper delivered; data source unavailable.",
               "questions_for_curator": ["Could the repository be checked again later?"]})
    result = run_agent("retrieve paper and data", world, model)
    assert len(result.output.delivered) == 1
    assert result.output.questions_for_curator


def test_default_known_papers_use_the_central_target_from_any_directory(tmp_path, monkeypatch):
    import csv
    from KB.opkc import store
    monkeypatch.chdir(tmp_path)
    deps = make_deps(ROOT / 'domains/opkc.toml', tmp_path / 'inbox', verbose=False)
    with store.INDEX_PATH.open() as stream:
        expected = {sources.normalize_doi(row['doi']): row for row in csv.DictReader(stream)}
    actual = {doi: row for doi, row in deps.known.rows.items() if row['where'] == 'kb_index'}
    assert set(actual) == set(expected)
    for doi, row in expected.items():
        assert actual[doi]['study_id'] == row['study_id']
        assert actual[doi]['status'] == 'IN_KB'
    if '10.1038/s41564-022-01105-z' not in expected:
        assert deps.known.lookup('10.1038/s41564-022-01105-z') is None


def test_explicit_empty_target_does_not_inherit_central_coverage(tmp_path):
    kb = tmp_path / 'empty.csv'
    kb.write_text('study_id,doi,title,cohort,status\n')
    deps = make_deps(ROOT / 'domains/opkc.toml', tmp_path / 'inbox', kb_index=kb, verbose=False)
    assert deps.known.lookup('10.1038/s41564-022-01105-z') is None
