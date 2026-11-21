"""The empty-KB test mode: the agent recommends from the schema and screening output alone.
Pure helpers run anywhere; the graph tests use the scripted model (no model run) and skip
when langgraph / langchain are missing. Nothing touches the real KB or the screener folder.
"""
import copy
import hashlib
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import helpers  # noqa: F401  (keeps the tests dir on sys.path consistent with siblings)
from agent import empty_kb, intake

MAINT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "screening_outputs"
REAL_KB = MAINT / "data" / "kb" / "opkc.csv"
SCHEMA = MAINT / "schemas" / "opkc_schema.json"
ESSENTIAL = {"Pathogen", "TimeDays", "Biomarker", "BiomarkerQuantity", "AssayType", "Units", "DOI",
             "GlobalIndivID", "IndivSpecies"}


def _digest(path: Path) -> str:
    """Hash of every file under path (names and bytes): detects any write."""
    h = hashlib.sha256()
    for p in sorted(Path(path).rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(path)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def _schema():
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


# ------------------------------------------------------------ a private screener output folder
DAI_MATCH = {"study_id": "Smith2020", "doi": "10.1000/smith2020", "cohort": None, "title": "Smith"}


@pytest.fixture
def screening(tmp_path):
    """000 as shipped (DE, all essentials present); 001 with Units missing; 006 labelled DAI."""
    root = tmp_path / "screening"
    root.mkdir()
    keys = {}
    for name in ("000", "001", "006"):
        data = json.loads((FIXTURES / f"{name}.json").read_text())
        rec = data["record"]
        if name == "001":
            rec["necessary_fields"]["Units"] = "missing"
        if name == "006":
            rec["label"].update(status="DAI", derived="DAI")
            rec["kb_match"] = dict(DAI_MATCH)
        (root / f"{name}.json").write_text(json.dumps(data))
        keys[name] = data["doi"]
    return root, keys


# ------------------------------------------------------------ the empty KB
def test_empty_kb_has_the_real_columns_and_no_rows(tmp_path):
    kb = empty_kb.make_empty_kb(tmp_path / "kb" / "opkc.csv", empty_kb.kb_header(REAL_KB))
    assert empty_kb.kb_row_count(kb) == 0
    header = kb.read_text().splitlines()
    assert len(header) == 1
    assert ESSENTIAL <= set(header[0].split(","))


def test_header_matches_the_real_kb_when_present(tmp_path):
    if not REAL_KB.exists():
        pytest.skip("real KB not found")
    with REAL_KB.open(encoding="utf-8-sig") as f:
        real_header = f.readline().strip().split(",")
    assert empty_kb.kb_header(REAL_KB) == real_header


def test_header_is_rebuilt_from_the_schema_mapping_without_a_real_kb(tmp_path):
    header = empty_kb.kb_header(tmp_path / "nope.csv")
    assert ESSENTIAL <= set(header)
    assert len(header) == len(set(header))


def test_workspace_never_writes_the_real_kb(tmp_path):
    if not REAL_KB.exists():
        pytest.skip("real KB not found")
    before = hashlib.sha256(REAL_KB.read_bytes()).hexdigest()
    env = empty_kb.prepare_workspace(tmp_path / "work", REAL_KB)
    assert hashlib.sha256(REAL_KB.read_bytes()).hexdigest() == before
    assert Path(env["OPKC_KB_PATH"]).is_relative_to(tmp_path)
    assert Path(env["OPKC_CORPUS_DIR"]).is_dir() and not any(Path(env["OPKC_CORPUS_DIR"]).iterdir())


# ------------------------------------------------------------ screening-only input
def test_the_agent_sees_screening_quotes_not_the_paper(screening_dir):
    """conftest's p1 has a full paper on disk; only the quote the screener cited may reach the agent."""
    full = intake.load_intake(str(screening_dir), "10.0000/p1").paper_text
    assert "Data are available at https://zenodo.org/x." in full
    item = empty_kb.screening_only_intake(str(screening_dir), "10.0000/p1")
    assert "Data are available" not in item.paper_text
    assert "Viral load was measured daily by RT-PCR" in item.paper_text
    assert item.paper_text == intake.synthesize_paper_text(item.record)


# ------------------------------------------------------------ what the schema + screening allow
def test_all_essentials_present_allows_a_recruit(screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["000"]).record
    cov = empty_kb.schema_coverage(rec, _schema())
    assert cov["missing"] == []
    assert set(cov["essential"]) == {f for f, s in _schema()["fields"].items() if s["tier"] == "essential"}
    assert empty_kb.expected_actions(cov) == ["recruit"]
    assert "Age" in cov["not_assessed"]            # accepted fields are not assessed by screening


def test_a_missing_essential_field_blocks_a_recruit(screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["001"]).record
    cov = empty_kb.schema_coverage(rec, _schema())
    assert cov["missing"] == ["Units"]
    assert empty_kb.expected_actions(cov) == ["schema_gap", "no_action"]


@pytest.mark.parametrize("status,covered", [("present", True), ("derivable", True), ("assignable", True),
                                            ("missing", False)])
def test_screening_statuses_that_cover_a_field(screening, status, covered):
    root, keys = screening
    rec = copy.deepcopy(intake.load_intake(str(root), keys["000"]).record)
    rec["necessary_fields"]["IndivID"] = status       # the schema's Patient Identifier
    missing = empty_kb.schema_coverage(rec, _schema())["missing"]
    assert (missing == []) is covered


def test_a_field_the_screener_did_not_report_counts_as_missing(screening):
    root, keys = screening
    rec = copy.deepcopy(intake.load_intake(str(root), keys["000"]).record)
    del rec["necessary_fields"]["Pathogen"]
    assert empty_kb.schema_coverage(rec, _schema())["missing"] == ["Pathogen"]


# ------------------------------------------------------------ the graph, scripted model
for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "pydantic"):
    pytest.importorskip(_mod)
from agent import scripted  # noqa: E402
from agent.models import KBChangeProposal  # noqa: E402


@pytest.fixture
def flow(monkeypatch, tmp_path):
    """The empty-KB graph on a private empty KB, with the scripted model installed."""
    env = empty_kb.prepare_workspace(tmp_path / "work", REAL_KB if REAL_KB.exists() else None)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(SCHEMA))
    import maintain_graph, maintain_graph_empty_kb, run_empty_kb
    importlib.reload(maintain_graph)            # paths are read at import time
    importlib.reload(maintain_graph_empty_kb)
    monkeypatch.setattr(maintain_graph_empty_kb, "verify_proposal", scripted.approving_verifier)

    def install(proposals):
        agent, proposer = scripted.make_fakes(proposals)
        monkeypatch.setattr(maintain_graph_empty_kb, "llm_with_tools", agent)
        monkeypatch.setattr(maintain_graph_empty_kb, "proposal_llm", proposer)
        return agent, proposer

    from types import SimpleNamespace
    return SimpleNamespace(g=maintain_graph_empty_kb, run=run_empty_kb, install=install,
                           kb=Path(env["OPKC_KB_PATH"]), work=tmp_path / "work")


def _row(flow, root, key, proposals):
    flow.install(proposals)
    return flow.run.run_one(flow.g, str(root), key, mock=False)


def test_the_agent_has_only_the_schema_and_screening_tools(flow):
    names = {t.name for t in flow.g.TOOLS}
    assert names == {"get_opkc_schema", "get_field_evidence", "get_verified_data_source"}
    assert set(flow.g.tool_node.tools_by_name) == names


def test_a_de_paper_gets_a_recruit_recommendation_and_the_kb_stays_empty(flow, screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["000"]).record
    before = _digest(root)
    row = _row(flow, root, keys["000"], [scripted.recruit_proposal(rec)])
    assert row["action"] == "recruit" and row["outcome"] == "recommended"
    assert row["expected_actions"] == ["recruit"] and row["matches_expected"] is True
    assert empty_kb.kb_row_count(flow.kb) == 0
    assert _digest(root) == before                 # no status write-back into the screener folder


def test_the_prompt_carries_the_empty_kb_instructions_and_no_corpus_note(flow, screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["000"]).record
    agent, proposer = flow.install([scripted.recruit_proposal(rec)])
    flow.run.run_one(flow.g, str(root), keys["000"], mock=False)
    system, human = agent.seen[0][0].content, agent.seen[0][1].content
    assert "EMPTY KNOWLEDGE BASE" in system
    assert "TEST MODE: EMPTY KB" in human
    prompts = human + proposer.prompts[0]
    assert "CORPUS REFERENCE" not in prompts
    assert "search_opkc" not in system and "lookup_corpus" not in system


def test_the_paper_text_is_only_what_screening_cited(flow, screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["000"]).record
    agent, _ = flow.install([scripted.recruit_proposal(rec)])
    flow.run.run_one(flow.g, str(root), keys["000"], mock=False)
    human = agent.seen[0][1].content
    assert "TEXT REBUILT FROM THE SCREENING RECORD" in human
    assert "SOURCE PAPER" not in human


def test_a_revise_cannot_pass_on_an_empty_kb(flow, screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["000"]).record
    revise = scripted.revise_proposal(rec, {"StudyID": "Smith2020"}, "BiomarkerQuantity", "1", "2")
    row = _row(flow, root, keys["000"], [revise])
    assert row["outcome"] == "failed" and row["matches_expected"] is False
    assert any("does not exist in the KB" in f for f in row["failure"])
    assert empty_kb.kb_row_count(flow.kb) == 0


def test_dai_with_an_empty_kb_surfaces_the_discrepancy(flow, screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["006"]).record
    row = _row(flow, root, keys["006"], [scripted.recruit_proposal(rec)])
    joined = " ".join(row["warnings"])
    assert "Screening label is DAI (already in KB) but action is recruit" in joined
    assert "Smith2020" in joined and "has no rows" in joined


def test_a_recruit_without_every_essential_field_is_flagged_as_unexpected(flow, screening):
    root, keys = screening
    rec = intake.load_intake(str(root), keys["001"]).record      # Units missing
    row = _row(flow, root, keys["001"], [scripted.recruit_proposal(rec)])
    assert row["schema_missing"] == ["Units"]
    assert row["expected_actions"] == ["schema_gap", "no_action"]
    assert row["matches_expected"] is False                      # recruit is not what the data allows
    assert any("essential column" in w for w in row["warnings"])


def test_an_unreachable_model_is_reported_per_paper_with_the_schema_columns_intact(flow, screening,
                                                                                    monkeypatch):
    root, keys = screening

    class Down:
        def invoke(self, *_):
            raise ConnectionError("model unreachable")
    monkeypatch.setattr(flow.g, "llm_with_tools", Down())
    row = flow.run.run_one(flow.g, str(root), keys["001"], mock=False)
    assert row["outcome"] == "error" and "ConnectionError" in row["error"]
    assert row["action"] is None and row["matches_expected"] is False
    assert row["expected_actions"] == ["schema_gap", "no_action"]     # still computed without a model


def test_a_schema_gap_matches_when_an_essential_field_is_missing(flow, screening):
    root, keys = screening
    gap = KBChangeProposal(action="schema_gap", confidence=0.7,
                           reasoning_summary="Units is missing from the screening output.",
                           unresolved_questions=["Units"])
    row = _row(flow, root, keys["001"], [gap])
    assert row["action"] == "schema_gap" and row["matches_expected"] is True
    assert row["unresolved_questions"] == ["Units"]


# ------------------------------------------------------------ the command line
def _cli(*args, cwd=MAINT):
    return subprocess.run([sys.executable, "run_empty_kb.py", *args], cwd=cwd, capture_output=True,
                          text=True, timeout=600)


def test_cli_check_lists_ready_papers_without_a_model(screening, tmp_path):
    root, keys = screening
    proc = _cli("--screening-dir", str(root), "--check")
    assert proc.returncode == 0, proc.stderr
    assert all(k in proc.stdout for k in keys.values())


def test_cli_mock_run_writes_a_report_and_leaves_everything_untouched(screening, tmp_path):
    root, keys = screening
    out = tmp_path / "out"
    before_screening = _digest(root)
    before_kb = hashlib.sha256(REAL_KB.read_bytes()).hexdigest() if REAL_KB.exists() else None
    proc = _cli("--screening-dir", str(root), "--mode", "mock", "--out", str(out),
                "--paper", keys["000"])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads((out / "report.json").read_text())
    assert report["meta"]["mock"] is True and report["meta"]["kb_rows_after"] == 0
    assert [p["key"] for p in report["papers"]] == [keys["000"]]
    assert report["papers"][0]["action"] == "recruit"
    assert "| paper | label | action |" in (out / "report.md").read_text()
    assert empty_kb.kb_row_count(out / "kb" / "opkc.csv") == 0
    assert _digest(root) == before_screening
    if before_kb:
        assert hashlib.sha256(REAL_KB.read_bytes()).hexdigest() == before_kb
