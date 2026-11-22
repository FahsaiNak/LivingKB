"""The empty-KB demo: audit trail, row building from the verified data source, and the whole flow.
Row building and the audit log are tested directly. The flow is run as a subprocess (the graph reads
its paths when it is imported) with the scripted model, on private copies. Nothing touches the real KB
or the real screener folder.
"""
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

import helpers  # noqa: F401  (keeps the tests dir on sys.path consistent with siblings)
from agent import audit, empty_kb, recruit
from agent.models import Evidence, FieldChange, KBChangeProposal

MAINT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "screening_outputs"
REAL_KB = MAINT / "data" / "kb" / "opkc.csv"
COLUMNS = empty_kb.kb_header(REAL_KB if REAL_KB.exists() else None)
DOI001 = "10.1038/s41467-023-41941-z"
DOI006 = "10.1128/jcm.01785-21"
CSV001 = ("PersonID,InfectionEvent,TestDateIndex,CtT1,AgeGrp,VaccinationStatus\n"
          "p1,1,0,40,a,u\np1,1,2,31.5,a,u\np1,1,4,NA,a,u\np2,1,0,38,b,v\np2,1,3,27,b,v\n,1,1,30,b,v\np3,1,x,30,b,v\n")


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------ the audit log
def test_events_chain_and_survive_a_second_log_on_the_same_file(tmp_path):
    path = tmp_path / "a.jsonl"
    a = audit.AuditLog(path, "r1")
    a.paper = "p"
    a.record("one", x=1)
    a.record("two", y={"z": [1, 2]})
    b = audit.AuditLog(path, "r2")                    # the next run continues the chain
    b.record("three")
    events = audit.read_events(path)
    assert [e["seq"] for e in events] == [1, 2, 3]
    assert [e["run_id"] for e in events] == ["r1", "r1", "r2"]
    assert audit.verify(path) == (True, None)


@pytest.mark.parametrize("tamper", ["edit", "delete", "swap", "append_forged"])
def test_any_change_to_the_log_is_detected(tmp_path, tamper):
    path = tmp_path / "a.jsonl"
    log = audit.AuditLog(path, "r")
    for i in range(4):
        log.record("step", n=i)
    lines = path.read_text().splitlines()
    if tamper == "edit":
        lines[1] = lines[1].replace('"n":1', '"n":9')
    elif tamper == "delete":
        del lines[1]
    elif tamper == "swap":
        lines[1], lines[2] = lines[2], lines[1]
    else:
        forged = json.loads(lines[-1])
        forged.update(seq=5, data={"n": 99})
        lines.append(json.dumps(forged))
    path.write_text("\n".join(lines) + "\n")
    ok, problem = audit.verify(path)
    assert ok is False and problem


def test_long_text_is_clipped_but_its_hash_is_kept():
    out = audit.jsonable({"prompt": "x" * 60_000})["prompt"]
    assert out["truncated"] and out["chars"] == 60_000 and len(out["text"]) == audit.MAX_TEXT
    assert out["sha256"] == hashlib.sha256(("x" * 60_000).encode()).hexdigest()


def test_the_handler_records_every_model_prompt_response_and_tool_call(tmp_path):
    pytest.importorskip("langgraph")
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from langgraph.graph import END, START, StateGraph
    from typing_extensions import TypedDict

    @tool
    def lookup(q: str) -> str:
        """Look something up."""
        return f"found {q}"

    class S(TypedDict, total=False):
        out: str

    model = GenericFakeChatModel(messages=iter([AIMessage(content="the answer is 42")]))

    def think(state):
        return {"out": model.invoke("What is the answer? SECRET-PROMPT").content + lookup.invoke({"q": "abc"})}

    g = StateGraph(S)
    g.add_node("think", think)
    g.add_edge(START, "think")
    g.add_edge("think", END)
    log = audit.AuditLog(tmp_path / "a.jsonl", "r")
    g.compile().invoke({}, {"callbacks": [audit.AuditHandler(log)]})
    events = {e["event"]: e for e in audit.read_events(tmp_path / "a.jsonl")}
    assert "SECRET-PROMPT" in json.dumps(events["model_call"]["data"])
    assert "the answer is 42" in json.dumps(events["model_response"]["data"])
    assert events["tool_call"]["data"] == {"tool": "lookup", "input": {"q": "abc"}}
    assert events["tool_result"]["data"]["output"] == "found abc"
    assert {"node_start", "node_end"} <= set(events)


def test_a_failed_write_stops_the_run_instead_of_leaving_a_gap(tmp_path):
    pytest.importorskip("langgraph")
    from langgraph.graph import END, START, StateGraph
    from typing_extensions import TypedDict

    class S(TypedDict, total=False):
        x: int

    g = StateGraph(S)
    g.add_node("n", lambda s: {"x": 1})
    g.add_edge(START, "n")
    g.add_edge("n", END)
    log = audit.AuditLog(tmp_path / "a.jsonl", "r")
    log.record = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
    with pytest.raises(OSError):
        g.compile().invoke({}, {"callbacks": [audit.AuditHandler(log)]})


# ------------------------------------------------------------ building rows from the verified source
def _record(tmp_path, csv_text=CSV001, write=True, record_edit=None):
    """Fixture 001 as a record whose data file exists under tmp_path/data (sha256 matched)."""
    rec = json.loads((FIXTURES / "001.json").read_text())["record"]
    src = rec["data_access"]["sources"][0]
    if write:
        f = tmp_path / "data" / rec["paper_id"] / src["location"]["file"]
        f.parent.mkdir(parents=True)
        f.write_text(csv_text)
        src["location"]["sha256"] = sha(f)
    if record_edit:
        record_edit(rec)
    return rec, tmp_path / "data"


def _proposal(**values):
    fields = {"Pathogen": "SARS-CoV-2", "IndivSpecies": "Human", "Biomarker": "pathogen load",
              "AssayType": "RT-qPCR", "Units": "Ct", **values}
    ev = [Evidence(evidence_id="e1", quote="x" * 20)]
    return KBChangeProposal(action="recruit", reasoning_summary="r", confidence=0.5, evidence=ev,
                            changes=[FieldChange(field=f, new_value=v, evidence_ids=["e1"])
                                     for f, v in fields.items() if v is not None])


def test_rows_come_from_the_verified_file_through_the_screeners_column_mapping(tmp_path):
    rec, root = _record(tmp_path)
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert plan.ok and plan.series["rows_source"] == "full_file"
    assert len(plan.rows) == 4                         # 7 data rows - NA value - blank id - bad time
    first = plan.rows[0]
    assert (first["IndivID"], first["TimeDays"], first["BiomarkerQuantity"]) == ("p1", "0", "40")
    assert first["GlobalIndivID"] == f"{DOI001}_p1" and first["StudyID"] == DOI001 and first["DOI"] == DOI001
    assert first["Pathogen"] == "SARS-CoV-2" and first["Units"] == "Ct"
    assert not any(w.startswith("PARTIAL") for w in plan.warnings)
    assert "Rows skipped" in " ".join(plan.notes)


def test_the_proposals_own_per_row_example_values_never_become_data(tmp_path):
    rec, root = _record(tmp_path)
    plan = recruit.build_plan(_proposal(TimeDays="999", BiomarkerQuantity="999", GlobalIndivID="zzz"),
                              rec, root, COLUMNS)
    assert plan.ok and "999" not in {r["TimeDays"] for r in plan.rows} | {r["BiomarkerQuantity"] for r in plan.rows}
    assert all(r["GlobalIndivID"] != "zzz" for r in plan.rows)


def test_a_changed_data_file_is_refused(tmp_path):
    rec, root = _record(tmp_path)
    next(root.rglob("*.csv")).write_text(CSV001 + "p9,1,9,20,a,u\n")
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert not plan.ok and any("changed since screening" in i for i in plan.issues)


def test_an_unpulled_lfs_pointer_falls_back_to_the_stored_preview_and_says_so(tmp_path):
    rec, root = _record(tmp_path, csv_text=recruit.LFS_MAGIC.decode() + "\noid sha256:aa\nsize 5\n")
    rec["data_access"]["sources"][0]["location"]["sha256"] = "unchecked"
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert plan.ok and plan.series["rows_source"] == "screener_preview" and plan.series["file_state"] == "lfs_pointer"
    assert 0 < len(plan.rows) <= 11
    assert any(w.startswith("PARTIAL DATA") for w in plan.warnings)
    refused = recruit.build_plan(_proposal(), rec, root, COLUMNS, allow_preview=False)
    assert not refused.ok and any("previews are not allowed" in i for i in refused.issues)


def test_a_missing_file_with_no_preview_is_refused(tmp_path):
    rec, root = _record(tmp_path, write=False, record_edit=lambda r: r["data_access"]["sources"][0].pop("preview"))
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert not plan.ok and any("not available" in i for i in plan.issues)


def test_several_data_series_or_a_figure_digitization_are_left_to_a_curator(tmp_path):
    def two(rec):
        extra = copy.deepcopy(rec["data_access"]["sources"][0])
        extra["columns"]["measurement"] = "OtherCol"
        rec["data_access"]["sources"].append(extra)
    rec, root = _record(tmp_path, record_edit=two)
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert not plan.ok and any("2 distinct data series" in i for i in plan.issues)

    def figure(rec):
        rec["data_access"]["sources"] = [{"status": "verified", "extraction_method": "digitize_figure",
                                          "columns": None, "preview": "Figure"}]
    rec, root = _record(tmp_path / "f", write=False, record_edit=figure)
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert not plan.ok and any("digitize_figure" in i for i in plan.issues)


def test_an_individual_id_column_named_like_a_pathogen_attribute_is_flagged(tmp_path):
    def lineage(rec):
        rec["data_access"]["sources"][0]["columns"]["individual_id"] = "InfectionEvent"
        rec["data_access"]["sources"][0]["columns"]["individual_id"] = "Lineage"
    csv = CSV001.replace("PersonID", "Lineage")
    rec, root = _record(tmp_path, csv_text=csv, record_edit=lineage)
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    assert any("named like a pathogen attribute" in w for w in plan.review_warnings())


def test_values_outside_the_kb_vocabulary_are_warned_about(tmp_path):
    rec, root = _record(tmp_path)
    vocab = {"Units": {"Ct", "copies/mL"}, "Pathogen": {"SARS-CoV-2"}}
    plan = recruit.build_plan(_proposal(Units="Ct value"), rec, root, COLUMNS, vocab=vocab)
    assert plan.ok and any("Units 'Ct value' is not a value the OPKC KB uses" in w for w in plan.warnings)
    assert not recruit.build_plan(_proposal(), rec, root, COLUMNS, vocab=vocab).warnings


def test_a_recruit_missing_an_essential_value_cannot_add_rows(tmp_path):
    rec, root = _record(tmp_path)
    plan = recruit.build_plan(_proposal(Pathogen=None), rec, root, COLUMNS)
    assert not plan.ok and any("Essential column" in i and "Pathogen" in i for i in plan.issues)


def test_only_a_recruit_adds_rows(tmp_path):
    rec, root = _record(tmp_path)
    p = _proposal().model_copy(update={"action": "no_action"})
    assert not recruit.build_plan(p, rec, root, COLUMNS).ok


# ------------------------------------------------------------ applying rows
@pytest.fixture
def empty_work_kb(tmp_path, monkeypatch):
    env = empty_kb.prepare_workspace(tmp_path / "w", REAL_KB if REAL_KB.exists() else None)
    monkeypatch.setenv("OPKC_KB_PATH", env["OPKC_KB_PATH"])
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(MAINT / "schemas" / "opkc_schema.json"))
    return Path(env["OPKC_KB_PATH"])


def test_apply_appends_rows_keeps_a_backup_and_reads_them_back(tmp_path, empty_work_kb):
    rec, root = _record(tmp_path)
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    before = sha(empty_work_kb)
    out = recruit.apply_plan(plan, tmp_path / "bk")
    assert out["rows_added"] == 4 and out["rows_before"] == 0 and out["rows_after"] == 4
    assert empty_kb.kb_row_count(empty_work_kb) == 4
    assert out["kb_sha256_before"] == before and sha(out["backup"]) == before     # the backup is the old KB
    assert recruit.database.load_kb().iloc[0]["GlobalIndivID"] == f"{DOI001}_p1"


def test_apply_refuses_duplicates_and_unapplicable_plans_and_leaves_the_kb_alone(tmp_path, empty_work_kb):
    rec, root = _record(tmp_path)
    plan = recruit.build_plan(_proposal(), rec, root, COLUMNS)
    recruit.apply_plan(plan)
    after_first = sha(empty_work_kb)
    with pytest.raises(ValueError, match="not adding duplicates"):
        recruit.apply_plan(plan)
    bad = recruit.build_plan(_proposal(Pathogen=None), rec, root, COLUMNS)
    with pytest.raises(ValueError, match="not applicable"):
        recruit.apply_plan(bad)
    assert sha(empty_work_kb) == after_first


def test_a_paper_already_in_the_kb_is_a_plan_issue(tmp_path, empty_work_kb):
    rec, root = _record(tmp_path)
    recruit.apply_plan(recruit.build_plan(_proposal(), rec, root, COLUMNS))
    again = recruit.build_plan(_proposal(), rec, root, COLUMNS, kb_df=recruit.database.load_kb())
    assert not again.ok and any("already has 4 row" in i for i in again.issues)


# ------------------------------------------------------------ who may approve what
def _decide(policy, plan, action="recruit", answers=()):
    from types import SimpleNamespace
    import run_demo_empty
    said = iter(answers)
    ctx = SimpleNamespace(approve=policy, input_fn=lambda prompt: next(said))
    payload = {"proposal": {"action": action, "confidence": 0.5, "reasoning_summary": "r", "changes": [],
                            "unresolved_questions": []},
               "verification": {"approved": True, "summary": "ok"}, "warnings": [], "screening_label": "DE"}
    return run_demo_empty.decide(ctx, "k", payload, plan)


def _plan(tmp_path, **edit):
    rec, root = _record(tmp_path, **edit)
    return recruit.build_plan(_proposal(), rec, root, COLUMNS)


def test_auto_policy_approves_only_a_clean_plan_and_labels_itself_a_policy(tmp_path):
    decision, who, _ = _decide("auto", _plan(tmp_path))
    assert (decision, who) == ("approve", "policy:auto-approve")


def test_auto_policy_does_not_approve_what_needs_a_person(tmp_path):
    csv = CSV001.replace("PersonID", "Lineage")
    plan = _plan(tmp_path, csv_text=csv, record_edit=lambda r: r["data_access"]["sources"][0]["columns"]
                 .update(individual_id="Lineage"))
    decision, who, reason = _decide("auto", plan)
    assert decision == "reject" and who == "policy:auto-approve" and reason.startswith("needs a person")


def test_auto_policy_rejects_a_plan_that_cannot_be_applied(tmp_path):
    plan = _plan(tmp_path, write=False, record_edit=lambda r: r["data_access"]["sources"][0].pop("preview"))
    assert _decide("auto", plan)[0] == "reject"
    assert _decide("auto", None)[0] == "reject"


def test_reject_policy_rejects_everything(tmp_path):
    assert _decide("reject", _plan(tmp_path))[:2] == ("reject", "policy:reject-all")


def test_a_person_is_asked_and_recorded_by_name(tmp_path, capsys):
    decision, who, reason = _decide("ask", _plan(tmp_path), answers=("maybe", "yes", "looks right"))
    assert decision == "approve" and who.startswith("human:") and reason == "looks right"
    assert "ROWS THAT WOULD BE ADDED" in capsys.readouterr().out


# ------------------------------------------------------------ the whole flow (scripted model, subprocess)
for _mod in ("langgraph", "langgraph.checkpoint.sqlite", "langchain_core", "pydantic"):
    pytest.importorskip(_mod)


@pytest.fixture
def world(tmp_path):
    """A private screener folder (001 with its data file, 006 as DE without one) and a demo workspace."""
    screening = tmp_path / "screening"
    screening.mkdir()
    for name in ("001", "006"):
        data = json.loads((FIXTURES / f"{name}.json").read_text())
        if name == "001":
            rec = data["record"]
            src = rec["data_access"]["sources"][0]
            f = screening / "data" / rec["paper_id"] / src["location"]["file"]
            f.parent.mkdir(parents=True)
            f.write_text(CSV001)
            src["location"]["sha256"] = sha(f)
        (screening / f"{name}.json").write_text(json.dumps(data))
    return {"screening": screening, "work": tmp_path / "demo"}


def demo(world, *args, stdin=None, **kw):
    cmd = [sys.executable, "run_demo_empty.py", "--screening-dir", str(world["screening"]), "--work",
           str(world["work"]), *args]
    return subprocess.run(cmd, cwd=MAINT, capture_output=True, text=True, timeout=600, input=stdin, **kw)


def tree(path: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(Path(path).rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(path)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def events(world):
    return audit.read_events(world["work"] / "audit.jsonl")


def test_check_lists_papers_and_writes_nothing(world):
    proc = demo(world, "--check")
    assert proc.returncode == 0 and DOI001 in proc.stdout
    assert not world["work"].exists()


def _by(world):
    by = {}
    for e in events(world):
        by.setdefault(e["event"], []).append(e)
    return by


def test_run_one_builds_the_kb_from_empty_and_records_everything(world):
    before = tree(world["screening"])
    proc = demo(world, "--mode", "mock", "--approve", "auto")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    kb = world["work"] / "kb" / "opkc.csv"
    by = _by(world)
    # the KB gained exactly the rows the log says it did, from both papers
    writes = {e["paper"]: e["data"] for e in by["kb_write"]}
    assert set(writes) == {DOI001, DOI006}
    written = sum(w["rows_added"] for w in writes.values())
    assert written == empty_kb.kb_row_count(kb) > 4
    assert by["run_start"][0]["data"]["kb"]["rows"] == 0 and by["run_end"][0]["data"]["kb"]["rows"] == written
    assert max(by["kb_write"], key=lambda e: e["seq"])["data"]["kb_sha256_after"] == sha(kb)
    # every paper has intake, a decision, an end; the policy is recorded as a policy, not a person
    papers = {e["paper"] for e in by["paper_intake"]}
    assert papers == {e["paper"] for e in by["human_decision"]} == {e["paper"] for e in by["paper_end"]}
    assert all(e["data"]["decided_by"].startswith("policy:") for e in by["human_decision"])
    # the graph's own steps are in the log, and the chain is whole
    assert {"node_start", "node_end", "route", "node_paused", "rows_planned"} <= set(by)
    assert audit.verify(world["work"] / "audit.jsonl") == (True, None)
    # the screener's folder was not touched: its papers can be run again
    assert tree(world["screening"]) == before and by["run_end"][0]["data"]["screening_unchanged"] is True
    assert (world["work"] / "backups").exists()


def test_rows_from_a_full_file_and_from_a_screener_preview_are_told_apart(world):
    demo(world, "--mode", "mock", "--approve", "auto")
    by = _by(world)
    plans = {e["paper"]: e["data"] for e in by["rows_planned"]}
    full = plans[DOI001]
    assert full["rows_source"] == "full_file" and full["rows"] == 4 and not full["warnings"]
    preview = next(d for k, d in plans.items() if k != DOI001)
    assert preview["rows_source"] == "screener_preview"
    assert any(w.startswith("PARTIAL DATA") for w in preview["warnings"])
    # the decision and the write both carry the partial flag
    flags = {e["paper"]: e["data"]["partial_data"] for e in by["human_decision"]}
    assert flags[DOI001] is False and flags[preview["paper"]] is True
    writes = {e["paper"]: e["data"] for e in by["kb_write"]}
    assert writes[DOI001]["partial_data"] is False and writes[preview["paper"]]["partial_data"] is True


def test_no_preview_refuses_rows_that_would_be_partial(world):
    proc = demo(world, "--mode", "mock", "--approve", "auto", "--no-preview")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    by = _by(world)
    assert [e["paper"] for e in by["kb_write"]] == [DOI001]
    assert empty_kb.kb_row_count(world["work"] / "kb" / "opkc.csv") == 4
    other = next(e for e in by["human_decision"] if e["paper"] != DOI001)["data"]
    assert other["decision"] == "reject" and "previews are not allowed" in other["reason"]


def test_a_person_can_approve_with_a_reason_and_it_is_recorded_as_a_person(world):
    proc = demo(world, "--mode", "mock", "--paper", DOI001, stdin="approve\nchecked the rows by hand\n")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    decision = next(e for e in events(world) if e["event"] == "human_decision")["data"]
    assert decision["decision"] == "approve" and decision["decided_by"].startswith("human:")
    assert decision["reason"] == "checked the rows by hand"
    assert empty_kb.kb_row_count(world["work"] / "kb" / "opkc.csv") == 4


def test_a_rejection_leaves_the_kb_empty_and_is_recorded(world):
    proc = demo(world, "--mode", "mock", "--paper", DOI001, stdin="reject\nwrong ids\n")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    kb = world["work"] / "kb" / "opkc.csv"
    assert empty_kb.kb_row_count(kb) == 0
    assert not any(e["event"] == "kb_write" for e in events(world))
    end = next(e for e in events(world) if e["event"] == "paper_end")["data"]
    assert end["outcome"] == "rejected" and end["kb_rows_after"] == 0


def test_run_two_reuses_the_kb_with_the_full_agent_and_the_same_papers_are_still_ready(world):
    demo(world, "--mode", "mock", "--approve", "auto")
    kb = world["work"] / "kb" / "opkc.csv"
    after_one = sha(kb)
    proc = demo(world, "--mode", "mock", "--approve", "auto", "--continue")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    starts = [e for e in events(world) if e["event"] == "run_start"]
    assert [s["data"]["agent"] for s in starts] == ["empty-kb", "full"]
    assert starts[1]["data"]["kb"]["rows"] > 4 and starts[1]["data"]["kb"]["sha256"] == after_one
    assert starts[0]["data"]["papers"] == starts[1]["data"]["papers"]       # intake saw the same papers again
    run2 = [e for e in events(world) if e["run_id"] == starts[1]["run_id"] and e["event"] == "paper_end"
            and e["paper"] == DOI001]
    assert run2[0]["data"]["outcome"] == "no_change" and sha(kb) == after_one
    assert audit.verify(world["work"] / "audit.jsonl") == (True, None)


@pytest.fixture
def scenario_world(tmp_path):
    """A private screener folder holding the four scenario papers, each with a usable data source."""
    import run_demo_empty as r
    screening = tmp_path / "screening"
    screening.mkdir()
    wanted = set(r.SCENARIO_RUN1 + [r.SCENARIO_NEW])
    # Map each scenario DOI onto one of the three bundled fixtures (any DE record with a tabular source works).
    donors = ["000", "001", "006"]
    for i, doi in enumerate(sorted(wanted)):
        data = json.loads((FIXTURES / donors[i % len(donors)]).with_suffix(".json").read_text())
        rec = data["record"]
        data["doi"] = doi
        rec["paper"]["doi"] = doi
        rec["paper"]["title"] = f"SARS-CoV-2 viral kinetics, scenario paper {doi}"   # pathogen in the title
        # a relevant source review so the scripted model can read Units and AssayType
        rec["source_reviews"] = {"locator-0-1": {"status": "relevant", "reader": {
            "relevance": "relevant", "biomarker": "Ct", "units": "Ct value", "assay": "RT-qPCR"}}}
        src = rec["data_access"]["sources"][0]
        rec["paper_id"] = f"scn{i}_{rec['paper_id']}"   # unique id, so the fixtures don't collide on disk
        src["location"] = {"file": f"{rec['paper_id']}/data/{i}.csv", "sheet": None}
        src["columns"] = {"individual_id": "PersonID", "time": "TestDateIndex", "measurement": "CtT1"}
        rec["data_access"]["sources"] = [src]            # one series, so the plan is clean
        f = screening / "data" / rec["paper_id"] / src["location"]["file"]
        f.parent.mkdir(parents=True)
        f.write_text(CSV001)
        src["location"]["sha256"] = sha(f)
        (screening / f"scn{i}.json").write_text(json.dumps(data))
    return {"screening": screening, "work": tmp_path / "demo"}


def test_scenario_recruits_three_then_mixes_an_existing_and_a_new_paper(scenario_world):
    import run_demo_empty as r
    kb = scenario_world["work"] / "kb" / "opkc.csv"

    out1 = demo(scenario_world, "--scenario", "--approve", "auto")
    assert out1.returncode == 0, out1.stdout + out1.stderr
    by1 = _by(scenario_world)
    run1 = next(e for e in by1["run_start"])
    assert run1["data"]["agent"] == "empty-kb" and run1["data"]["papers"] == r.SCENARIO_RUN1
    # three recruits, three writes, nothing rejected
    adds1 = [e for e in by1["paper_end"] if e["data"]["outcome"] == "rows_added"]
    assert len(adds1) == 3 and len(by1["kb_write"]) == 3
    rows_after_1 = empty_kb.kb_row_count(kb)
    assert rows_after_1 == sum(e["data"]["rows_added"] for e in by1["kb_write"]) > 0

    out2 = demo(scenario_world, "--scenario", "--approve", "auto", "--continue")
    assert out2.returncode == 0, out2.stdout + out2.stderr
    starts = [e for e in events(scenario_world) if e["event"] == "run_start"]
    run2 = starts[1]
    assert run2["data"]["agent"] == "full"                    # KB has rows now
    assert run2["data"]["papers"] == [r.SCENARIO_ALREADY, r.SCENARIO_NEW]
    r2 = run2["run_id"]
    ends2 = {e["paper"]: e["data"]["outcome"] for e in events(scenario_world)
             if e["run_id"] == r2 and e["event"] == "paper_end"}
    assert ends2[r.SCENARIO_ALREADY] == "no_change"           # already in the KB: no duplicate
    assert ends2[r.SCENARIO_NEW] == "rows_added"              # genuinely new: recruited
    # the already-in-KB paper added no rows; the new one did
    writes2 = {e["paper"] for e in events(scenario_world) if e["run_id"] == r2 and e["event"] == "kb_write"}
    assert writes2 == {r.SCENARIO_NEW}
    import pandas as pd
    df = pd.read_csv(kb, dtype=str, keep_default_na=False)
    assert (df["DOI"] == r.SCENARIO_ALREADY).sum() == (df["DOI"] == r.SCENARIO_RUN1[0]).sum()  # unchanged count
    assert empty_kb.kb_row_count(kb) > rows_after_1
    assert audit.verify(scenario_world["work"] / "audit.jsonl") == (True, None)


def test_scenario_check_shows_the_plan_and_writes_nothing(scenario_world):
    out = demo(scenario_world, "--scenario", "--check")
    assert out.returncode == 0 and "recruit three new papers" in out.stdout
    assert not scenario_world["work"].exists()


def test_fresh_archives_the_old_kb_instead_of_deleting_it(world):
    demo(world, "--mode", "mock", "--approve", "auto")
    old = sha(world["work"] / "kb" / "opkc.csv")
    proc = demo(world, "--mode", "mock", "--approve", "reject", "--fresh")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert empty_kb.kb_row_count(world["work"] / "kb" / "opkc.csv") == 0
    archived = list((world["work"] / "archive").rglob("opkc.csv"))
    assert len(archived) == 1 and sha(archived[0]) == old
    assert [e for e in events(world) if e["event"] == "run_start"][-1]["data"]["kb_reset_archived_to"]


def test_a_model_run_without_a_key_fails_early_with_a_clear_message(world):
    """Model mode must not crash with a traceback when no key is set: it should say what to do."""
    import os as _os
    env = {k: v for k, v in _os.environ.items()
           if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "KB_API_KEY", "KB_VERIFIER_API_KEY")}
    proc = demo(world, "--provider", "openai", "--paper", DOI001, env=env)
    assert proc.returncode == 1
    assert "Cannot start a model run" in proc.stdout + proc.stderr
    assert "OPENAI_API_KEY" in proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr               # a clean message, not a stack trace
    assert not (world["work"] / "audit.jsonl").exists()  # nothing was run or logged


def test_verify_audit_passes_then_fails_after_tampering(world):
    demo(world, "--mode", "mock", "--approve", "auto", "--paper", DOI001)
    assert demo(world, "--verify-audit").returncode == 0
    log = world["work"] / "audit.jsonl"
    lines = log.read_text().splitlines()
    lines[3] = lines[3].replace("node", "NODE", 1)
    log.write_text("\n".join(lines) + "\n")
    proc = demo(world, "--verify-audit")
    assert proc.returncode == 1 and "BROKEN" in proc.stdout
