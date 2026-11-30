"""A stand-in for the screener's output folder, built from its REAL fixtures.

The papers, repos.json and kb_index.csv are read in place from the screening
project (see screening_project.py); nothing is copied into this repo. The records
are modelled on the peer's mock script (fixtures/mock_responses.json) and on
steps.finalize(): same fact values, same evidence, same tool-call ids, same
label rules. Tool results are computed from the real fixtures, not invented.

This snapshot is a fast, hermetic regression test. It is NOT the screener's
output: the "live" variant of the tests runs the screener itself, and is the
check that this snapshot has not drifted from reality.
"""
import csv
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import screening_project
from agent.checks import normalize

URL_RE = re.compile(r"https?://[^\s)>\]]+")
FERRET = "https://github.com/example-lab/ferret-shedding"
FICT = "https://github.com/example-lab/fictcohort-vl"


# ------------------------------------------------------------ fixture helpers
def _sections(text):
    out, name, buf = {}, "Title", []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*)", line)
        if m:
            out[name] = "\n".join(buf).strip()
            name, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    out[name] = "\n".join(buf).strip()
    return {k: v for k, v in out.items() if v}


def _find_data_links(text):
    secs = _sections(text)
    links = [{"section": s, "url": u.rstrip(".,")} for s, b in secs.items() for u in URL_RE.findall(b)]
    da = next((v for k, v in secs.items() if "availability" in k.lower()), None)
    return {"links": links, "data_availability_statement": da}


def _kb_lookup(query):
    q = normalize(query)
    rows = list(csv.DictReader((screening_project.fixtures_dir() / "kb_index.csv").open()))
    return {"matches": [r for r in rows
                        if any(f and (normalize(f) in q or q in normalize(f))
                               for f in (r["doi"], r["title"], r["cohort"]))]}


def _repo(url):
    return json.loads((screening_project.fixtures_dir() / "repos.json").read_text())[url]


def _tool(tid, tool, args, result):
    return {"id": tid, "agent": tid.split("-")[0], "tool": tool, "args": args, "result": result}


def Q(quote, section):
    return {"quote": quote, "section": section}


def T(tool_call_id):
    return {"tool_call_id": tool_call_id}


def _fact(value, owner, *evidence):
    return {"value": value, "owner": owner, "evidence": list(evidence)}


ALL_PRESENT = {k: "present" for k in ["pathogen", "time_relative_to_day0", "pathogen_load", "units",
                                      "assay_type", "study_identifier", "individual_id_and_species"]}


# ------------------------------------------------------------ the five papers
def _specs(texts):
    kb_new = lambda pid, query: [_tool("librarian-0-1", "kb_lookup", {"query": query}, _kb_lookup(query))]
    kb_p4 = _kb_lookup("FICTCOHORT")
    return {
        "p1": dict(label="DE", rule="R4: exists + open + Necessary fields satisfied", route="full",
                   tier="small", conf=0.62, study_type="animal", necessary=ALL_PRESENT, review=None,
                   facts={
                       "in_domain": _fact("yes", "reader", Q("Twelve adult ferrets were inoculated intranasally with influenza A(H3N2) on day 0.", "Methods")),
                       "empirical": _fact("new_data", "reader", Q("Nasal washes were collected daily from day 1 to day 14 after inoculation.", "Methods")),
                       "granularity": _fact("individual_longitudinal", "reader", Q("Each animal was identified by a unique ear tag (F01 to F12).", "Methods")),
                       "data_exists": _fact("yes", "locator", Q("Figure 2 shows the viral load trajectory of each ferret over time.", "Results")),
                       # the Locator first said extract_from_figure; the Critic's challenge
                       # made it check the repository, so the final access cites its new calls
                       "access": _fact("open_machine_readable", "locator", T("locator-d-1"), T("locator-d-2")),
                       "kb_relation": _fact("new", "librarian", T("librarian-0-1")),
                   },
                   tools=[_tool("reader-0-1", "read_section", {"name": "Methods"}, _sections(texts["p1"])["Methods"]),
                          _tool("locator-0-1", "find_data_links", {}, _find_data_links(texts["p1"])),
                          *kb_new("p1", "ferret influenza H3N2 nasal shedding"),
                          _tool("locator-d-1", "list_repo_files", {"url": FERRET}, {"files": _repo(FERRET)["files"]}),
                          _tool("locator-d-2", "peek_table", {"url": FERRET, "file": "shedding_per_animal.csv"},
                                {"head": _repo(FERRET)["tables"]["shedding_per_animal.csv"]})]),
        "p2": dict(label="DE-NEA", rule="R5: exists, needs extraction or a request", route="fast",
                   tier="large", conf=0.93, study_type="cohort", necessary=ALL_PRESENT, review=None,
                   facts={
                       "in_domain": _fact("yes", "reader", Q("Household contacts self-collected anterior nasal swabs every day for 21 days.", "Methods")),
                       "empirical": _fact("new_data", "reader", Q("Swabs were tested by RT-qPCR targeting the N gene and results are reported as Ct values.", "Methods")),
                       "granularity": _fact("individual_longitudinal", "reader", Q("Figure 3 shows the Ct value trajectory of each of the 40 participants.", "Results")),
                       "data_exists": _fact("yes", "locator", Q("Data are available from the corresponding author upon reasonable request.", "Data availability")),
                       "access": _fact("on_request", "locator", Q("Data are available from the corresponding author upon reasonable request.", "Data availability")),
                       "kb_relation": _fact("new", "librarian", T("librarian-0-1")),
                   },
                   tools=kb_new("p2", "viral rna trajectories household transmission cohort")),
        "p3": dict(label="MO", rule="R2: no new empirical data", route="fast", tier="small", conf=0.91,
                   study_type="modeling", necessary={k: "missing" for k in ALL_PRESENT}, review=None,
                   facts={
                       "in_domain": _fact("yes", "reader", Q("We develop a target-cell-limited model of influenza infection and estimate the viral clearance rate.", "Abstract")),
                       "empirical": _fact("model_only", "reader",
                                          Q("We fitted our model to previously published viral titer data from a human challenge study [12].", "Methods"),
                                          Q("No new samples were collected for this work.", "Methods")),
                       "kb_relation": _fact("new", "librarian", T("librarian-0-1")),
                   },
                   leads=[{"type": "REF", "citation": "[12]", "why": "data source of a re-analysis",
                           "quote": "We fitted our model to previously published viral titer data from a human challenge study [12]."}],
                   tools=kb_new("p3", "within-host model influenza viral kinetics")),
        "p4": dict(label="DAI", rule="R3: KB relation = same_cohort", route="fast", tier="large", conf=0.9,
                   study_type="cohort", necessary=ALL_PRESENT,
                   review=dict(required=True, reasons=["KB match: a curator confirms how it relates"],
                               question="Paper p4 matches KB study Doe2025. Confirm DAI?",
                               curator={"decision": "accept", "label": "DAI"}),
                   facts={
                       "in_domain": _fact("yes", "reader", Q("This preprint reports longitudinal SARS-CoV-2 viral loads from the FICTCOHORT household study, measured daily in 85 participants.", "Abstract")),
                       "empirical": _fact("new_data", "reader", Q("Participants in the FICTCOHORT household study collected daily nasal swabs for 14 days after enrolment.", "Methods")),
                       "granularity": _fact("individual_longitudinal", "reader", Q("Figure 1 shows the daily viral load of each participant.", "Results")),
                       "data_exists": _fact("yes", "locator", Q("Individual-level data are available at https://github.com/example-lab/fictcohort-vl.", "Data availability")),
                       "access": _fact("open_machine_readable", "locator", T("locator-0-1")),
                       "kb_relation": _fact("same_cohort", "librarian", T("librarian-0-1"),
                                            Q("Participants in the FICTCOHORT household study collected daily nasal swabs for 14 days after enrolment.", "Methods")),
                   },
                   kb_match={"study_id": kb_p4["matches"][0]["study_id"], "doi": kb_p4["matches"][0]["doi"],
                             "title": kb_p4["matches"][0]["title"], "cohort": kb_p4["matches"][0]["cohort"] or None,
                             "kb_status": kb_p4["matches"][0]["status"], "relation": "same_cohort",
                             "found_by": "librarian-0-1"},
                   tools=[_tool("locator-0-1", "find_data_links", {}, _find_data_links(texts["p4"])),
                          _tool("librarian-0-1", "kb_lookup", {"query": "FICTCOHORT"}, kb_p4)]),
        "p5": dict(label="NA", rule="R1b: aggregate data only (no individual kinetics)", route="full",
                   tier="large", conf=0.55, study_type="vector_surveillance",
                   necessary={**ALL_PRESENT, "time_relative_to_day0": "missing"}, review=None,
                   open_questions=["Necessary field time_relative_to_day0 is missing"],
                   facts={
                       "in_domain": _fact("yes", "reader", Q("We report West Nile virus RNA detected in pooled mosquito samples collected by a county surveillance program over one season.", "Abstract")),
                       "empirical": _fact("new_data", "reader", Q("Mosquitoes were collected weekly with CO2 light traps at 30 sites.", "Methods")),
                       "granularity": _fact("aggregate", "reader", Q("Mosquitoes were pooled by trap and species, with up to 50 mosquitoes per pool.", "Methods")),
                       "kb_relation": _fact("new", "librarian", T("librarian-0-1")),
                   },
                   tools=kb_new("p5", "west nile virus pooled mosquito")),
    }


# ------------------------------------------------------------ record assembly
def build_snapshot(dest):
    """Write <dest>/{fixtures,outputs}: a private, writable copy of the peer's
    fixtures (so tests may modify it) plus snapshot outputs. Returns dest."""
    fixtures = screening_project.fixtures_dir()
    dest = Path(dest)
    shutil.copytree(fixtures, dest / "fixtures")
    out = dest / "outputs"
    out.mkdir()

    papers = json.loads((fixtures / "papers.json").read_text(encoding="utf-8"))
    # Hash the paper text exactly as intake reads it: read_bytes().decode('utf-8'), NOT read_text.
    # read_text applies universal-newline translation (CRLF -> LF) on the checked-out fixtures, so
    # it would hash a different string than the reader sees and fail the content_hash check.
    texts = {pid: (fixtures / m["file"]).read_bytes().decode("utf-8") for pid, m in papers.items()}
    index = {}
    for pid, spec in _specs(texts).items():
        meta = papers[pid]
        rid = f"scr-{pid}-snapshot"
        rev = spec["review"] or dict(required=False, reasons=[], question=None, curator=None)
        record = {
            "schema_version": "1.0", "record_id": rid,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "paper_id": pid,
            "paper": {"doi": meta["doi"], "title": meta["title"], "is_preprint": meta["is_preprint"],
                      "version": meta["version"], "source_url": meta.get("source_url"),
                      "retrieved_at": meta.get("retrieved_at"),
                      "content_hash": "sha256:" + hashlib.sha256(texts[pid].encode()).hexdigest()},
            "label": {"status": spec["label"], "derived": spec["label"], "rule": spec["rule"]},
            "kb_match": spec.get("kb_match"),
            "facts": spec["facts"], "necessary_fields": spec["necessary"], "tags": [],
            "study_type": spec["study_type"], "leads": spec.get("leads", []),
            "open_questions": spec.get("open_questions", []),
            "confidence": {"score": spec["conf"], "signals": {}},
            "review": {**rev, "question": rev["question"], "curator": rev["curator"]},
            "routing": {"mode": "confidence", "confidence": spec["conf"], "tier": spec["tier"], "router_labels": []},
            "agent_versions": {"framework": "langgraph", "prompts": "snapshot", "rules": "snapshot", "models": {}},
            "usage": {},
            "path": {"route": spec["route"], "router_labels": [], "replans": 1 if pid == "p5" else 0,
                     "reflections": [], "debate": []},
            "tool_log": spec["tools"], "trace": [],
        }
        (out / f"{pid}.json").write_text(json.dumps(record, indent=2))
        # same rule as the screener's update_shared_index() in non-interactive mode
        review_status = "demo_auto_curator" if rev["curator"] else "auto_accepted"
        index[meta["doi"]] = {"paper_id": pid, "record_id": rid, "screening_label": spec["label"],
                              "review_status": review_status, "processing_status": "screened",
                              "record_path": f"{pid}.json", "updated_at": record["created_at"]}
    (out / "paper_status_index.json").write_text(json.dumps(index, indent=2))
    return dest
