"""Demo: the maintenance agent builds an OPKC KB from an EMPTY start, from real screened papers.
Intake: the READY papers in a screener output folder (default ../screening/outputs/desk/opkc_v3).
For each one the agent proposes, the checks run, and a PERSON approves or rejects. Approved changes
are written to the demo KB (data/demo_empty/kb/opkc.csv). The screening folder is never written to, so
every paper stays READY and the same folder can be run again, against the KB the first run built.
Everything is recorded in data/demo_empty/audit.jsonl (see agent/audit.py): every model prompt and
response, tool call, graph step and routing decision, check result, human decision and KB write.
  python run_demo_empty.py --check                          # what would run; no model, nothing written
  python run_demo_empty.py --mode mock --approve auto       # whole flow, scripted model, no key
  python run_demo_empty.py --provider openai                # real model; you approve each change
  python run_demo_empty.py --provider openai --continue     # RUN 2: same papers, against the KB run 1 built
  python run_demo_empty.py --scenario --approve auto         # scripted story, RUN 1: recruit 3 new papers
  python run_demo_empty.py --scenario --approve auto --continue   # RUN 2: one paper already in the KB + one new paper
  python run_demo_empty.py --fresh ...                      # start again from an empty KB (old one is backed up)
  python run_demo_empty.py --verify-audit                   # check the audit log has not been altered
Agent: 'empty-kb' (schema + screening output only) while the KB has no rows, else 'full' (all KB tools,
the corpus reference and the paper text), so run 2 exercises the whole workflow. Force with --agent.
--approve auto approves every proposal whose checks pass, and the log records that as a POLICY decision,
not a person's. Without a data file (e.g. Git-LFS stubs not pulled) rows come from the screener's stored
preview and are marked PARTIAL; --no-preview refuses that.
"""
import argparse
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from agent import audit, empty_kb, intake, recruit, settings   # noqa: E402
from run_empty_kb import _apply_model_env, _model_args         # noqa: E402

DEFAULT_SCREENING = ROOT.parent / "screening" / "outputs" / "desk" / "opkc_v3"
WORK = ROOT / "data" / "demo_empty"
REAL_KB = ROOT / "data" / "kb" / "opkc.csv"      # read only, for its column header
PATHOGEN_WORDS = (("sars-cov-2", "SARS-CoV-2"), ("covid", "SARS-CoV-2"), ("dengue", "Dengue"),
                  ("influenza", "Influenza"), ("h5n1", "Influenza"), ("avian", "Influenza"),
                  ("west nile", "West Nile virus"))
ANIMAL_WORDS = ("cattle", "cow", "calves", "calf", "dairy", "mice", "mouse", "hamster", "macaque", "ferret")


# ------------------------------------------------------------ small helpers
def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprint(screening_dir) -> dict:
    """Hash of the screener's top-level JSON files (records and index). Equal before and after = untouched."""
    h, n = hashlib.sha256(), 0
    for p in sorted(Path(screening_dir).glob("*.json")):
        if p.name.startswith("._"):
            continue
        h.update(p.name.encode())
        h.update(p.read_bytes())
        n += 1
    return {"sha256": h.hexdigest(), "files": n}


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, timeout=10).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def kb_state(path) -> dict:
    return {"rows": empty_kb.kb_row_count(path), "sha256": _sha(path)}


# ------------------------------------------------------------ the scripted model (mock mode)
def mock_proposal(record, kb_df):
    """What a scripted 'model' proposes: values read from the screening record, never invented.
    A value it cannot read (e.g. pathogen not in the title) is left out, so the checks refuse the rows."""
    from agent import scripted
    from agent.models import FieldChange, KBChangeProposal
    paper = record.get("paper") or {}
    if len(kb_df) and (kb_df["DOI"] == paper.get("doi")).any():
        return scripted.no_action_proposal("The KB already holds rows for this DOI.")
    title = (paper.get("title") or "").lower()
    reader = next((((s or {}).get("reader") or {}) for s in (record.get("source_reviews") or {}).values()
                   if ((s or {}).get("reader") or {}).get("relevance") == "relevant"), {})
    units, assay = str(reader.get("units") or ""), str(reader.get("assay") or "")
    fields = {"Pathogen": next((p for k, p in PATHOGEN_WORDS if k in title), None),
              "IndivSpecies": "Dairy cattle" if any(w in title for w in ANIMAL_WORDS) else "Human",
              "Biomarker": "pathogen load",
              "AssayType": "RT-qPCR" if "pcr" in assay.lower() else None,
              "Units": ("log10(copies/mL)" if "log10" in units.lower() else "Ct" if "ct" in units.lower()
                        else "copies/mL" if "copies" in units.lower() else None)}
    evidence, ids = scripted._evidence(record)
    return KBChangeProposal(
        action="recruit", confidence=0.6, evidence=evidence,
        reasoning_summary="SCRIPTED: study-level values read from the screening record; rows come from the "
                          "screener-verified data table.",
        changes=[FieldChange(field=f, new_value=v, evidence_ids=ids) for f, v in fields.items() if v])


# ------------------------------------------------------------ the human decision
def _show(key, payload, plan):
    p = payload["proposal"]
    print(f"\n{'=' * 72}\n{key}   label {payload.get('screening_label')}   action {p['action'].upper()} "
          f"(confidence {p['confidence']})\n{'=' * 72}\n{p['reasoning_summary']}")
    for c in p["changes"]:
        print(f"  {c['field']}: {c['old_value']!r} -> {c['new_value']!r}")
    for q in p.get("unresolved_questions") or []:
        print("  open question:", q)
    v = payload["verification"]
    print(f"verifier: {'approved' if v['approved'] else 'REJECTED'} - {v['summary']}")
    for w in payload.get("warnings") or []:
        print("  WARNING:", w)
        if w.startswith("RECRUIT does not set essential") and plan is not None and plan.ok:
            print("     (TimeDays, BiomarkerQuantity and GlobalIndivID are filled from the data table below; "
                  "DOI and StudyID from the paper.)")
    if plan is not None:
        s = plan.summary()
        print(f"\nROWS THAT WOULD BE ADDED: {s['rows']} ({s['rows_source'] or 'no data'}; "
              f"{s['file'] or '-'}; columns {s['columns']})")
        for k, v in s["constants"].items():
            print(f"    {k} = {v!r}")
        for r in s["sample_rows"]:
            print("    e.g.", {k: r[k] for k in ("GlobalIndivID", "TimeDays", "BiomarkerQuantity") if k in r})
        for w in plan.warnings:
            print("  WARNING:", w)
        for i in plan.issues:
            print("  CANNOT APPLY:", i)


def decide(ctx, key, payload, plan):
    """(decision, decided_by, reason). 'ask' = a person; 'auto' / 'reject' = a policy, recorded as such."""
    action = payload["proposal"]["action"]
    if ctx.approve == "ask":
        _show(key, payload, plan)
        while True:
            answer = ctx.input_fn("\nApprove this change? [approve/reject]: ").strip().lower()
            if answer in ("approve", "a", "y", "yes", "reject", "r", "n", "no"):
                break
        reason = ctx.input_fn("Reason (optional): ").strip()
        return ("approve" if answer in ("approve", "a", "y", "yes") else "reject",
                f"human:{getpass.getuser()}", reason)
    if ctx.approve == "reject":
        return "reject", "policy:reject-all", "demo policy: reject everything"
    if action == "recruit" and (plan is None or not plan.ok):
        return "reject", "policy:auto-approve", "rows cannot be applied: " + "; ".join(plan.issues if plan else ["no plan"])
    if action == "recruit" and plan.review_warnings():
        return "reject", "policy:auto-approve", "needs a person: " + "; ".join(plan.review_warnings())
    return "approve", "policy:auto-approve", "demo policy: the checks and the verifier passed"


# ------------------------------------------------------------ one paper
def run_paper(g, ctx, key, n):
    """Intake -> graph -> (pause) -> plan -> decision -> resume -> KB write. Returns the report row."""
    from langgraph.types import Command
    log = ctx.log
    log.paper = key
    row = {"key": key, "agent": ctx.agent, "outcome": None}
    try:
        item = (empty_kb.screening_only_intake(ctx.screening_dir, key) if ctx.agent == "empty-kb"
                else intake.load_intake(ctx.screening_dir, key))
        record = item.record
        row.update(label=(record.get("label") or {}).get("status"), doi=(record.get("paper") or {}).get("doi"))
        log.record("paper_intake", key=key, record_id=record.get("record_id"), doi=row["doi"], label=row["label"],
                   record_file=str(item.record_path), record_file_sha256=_sha(item.record_path),
                   content_hash=(record.get("paper") or {}).get("content_hash"),
                   paper_text_chars=len(item.paper_text),
                   paper_text_source="rebuilt from screening quotes"
                   if item.paper_text == intake.synthesize_paper_text(record) else "paper file",
                   agent=ctx.agent)
        import pandas as pd
        kb_df = pd.read_csv(settings.kb_path(), dtype=str, keep_default_na=False)
        if ctx.mock:
            proposal = mock_proposal(record, kb_df)
            from agent import scripted
            scripted.install(g, [proposal])
            log.record("scripted_proposal", note="scripted model: no model call was made",
                       proposal=proposal.model_dump())
        thread_id = f"demo-{ctx.run_id}-{n}"
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 80,
                  "callbacks": [audit.AuditHandler(log)]}
        state = {"paper_path": str(item.record_path), "paper_text": item.paper_text, "screening": record,
                 "screening_dir": str(ctx.screening_dir), "screening_key": item.key,
                 "screening_record_id": record["record_id"], "attempt": 0, "max_attempts": 3,
                 "agent_feedback": [], "status": "running"}
        for name, value in (("envelope", item.envelope), ("data_acquisition", item.data_acquisition),
                            ("preparation", item.preparation)):
            if value:
                state[name] = value
        before = kb_state(settings.kb_path())
        result = g.graph.invoke(state, config)
        proposal = result.get("proposal")
        row.update(thread_id=thread_id, action=proposal.action if proposal else None,
                   warnings=list(result["validation"].warnings) if result.get("validation") else [])
        plan = None
        if result.get("__interrupt__"):
            payload = result["__interrupt__"][0].value
            if payload["proposal"]["action"] == "recruit":
                plan = recruit.build_plan(proposal, record, ctx.data_root, empty_kb.kb_header(settings.kb_path()),
                                          kb_df, allow_preview=ctx.allow_preview, vocab=ctx.vocab)
                s = plan.summary(sample=3)
                log.record("rows_planned", **s, rows_sha256=audit.sha256_text(json.dumps(plan.rows, sort_keys=True)))
                row.update(rows_planned=len(plan.rows), rows_source=(plan.series or {}).get("rows_source"))
            decision, who, reason = decide(ctx, key, payload, plan)
            partial = bool(plan and (plan.series or {}).get("rows_source") == "screener_preview")
            log.record("human_decision", decision=decision, decided_by=who, reason=reason, action=payload["proposal"]["action"],
                       plan_ok=plan.ok if plan else None, partial_data=partial,
                       verifier_approved=payload["verification"]["approved"], warnings=payload.get("warnings"))
            row.update(decision=decision, decided_by=who)
            backup_dir = ctx.work / "backups"
            pre_copy = None
            if decision == "approve" and payload["proposal"]["action"] != "recruit":
                backup_dir.mkdir(parents=True, exist_ok=True)
                pre_copy = backup_dir / f"opkc_before_{ctx.run_id}_{n}.csv"
                shutil.copy2(settings.kb_path(), pre_copy)
            result = g.graph.invoke(Command(resume=decision), config)
            row["graph_status"] = result.get("status")
            if decision == "approve" and payload["proposal"]["action"] == "recruit":
                try:
                    written = recruit.apply_plan(plan, backup_dir)
                    log.record("kb_write", via="recruit.apply_plan", paper=key, rows_source=(plan.series or {}).get("rows_source"),
                               partial_data=partial, file=(plan.series or {}).get("file"), **written)
                    row.update(outcome="rows_added", rows_added=written["rows_added"])
                except (ValueError, RuntimeError) as e:
                    log.record("kb_not_written", paper=key, reason=str(e))
                    row.update(outcome="approved_not_applied", reason=str(e))
            elif decision == "approve" and payload["proposal"]["action"] == "no_action":
                row["outcome"] = "no_change"           # a person agreed that the KB needs nothing
                log.record("kb_not_written", paper=key, reason="approved no_action: nothing to change")
            elif decision == "approve":
                from agent.database import diff_kb
                diff = diff_kb(pre_copy, settings.kb_path())
                if diff.get("changed_cells"):
                    log.record("kb_write", via="graph.apply_node (database.apply_proposal)", paper=key, diff=diff,
                               kb_sha256_before=_sha(pre_copy), kb_sha256_after=_sha(settings.kb_path()),
                               backup=str(pre_copy))
                    row["outcome"] = "kb_revised"
                else:
                    row["outcome"] = "approved_not_applied"
                    row["reason"] = "; ".join(result.get("failure") or []) or "no change to the KB"
                    log.record("kb_not_written", paper=key, reason=row["reason"])
            else:
                row["outcome"] = "rejected"
        else:
            row["graph_status"] = result.get("status")
            row["outcome"] = {"no_change": "no_change", "failed": "failed"}.get(result.get("status"), result.get("status"))
            if result.get("status") == "failed":
                row["reason"] = "; ".join(result.get("failure") or [])
        after = kb_state(settings.kb_path())
        log.record("paper_end", outcome=row["outcome"], reason=row.get("reason"), kb_rows_before=before["rows"],
                   kb_rows_after=after["rows"], kb_sha256_after=after["sha256"])
    except Exception as e:   # a failure on one paper is recorded and the batch goes on
        row.update(outcome="error", reason=f"{type(e).__name__}: {e}")
        log.record("paper_error", error=row["reason"])
    return row


# ------------------------------------------------------------ the scripted scenario
# A fixed, two-run story for the demo (mock mode). The papers are READY DE papers in opkc_v3 whose
# screener-verified source maps cleanly to OPKC rows, so each recruit actually adds rows.
#   run 1 (empty KB):   recruit THREE new papers
#   run 2 (KB has rows): one paper ALREADY in the KB (expect no_action, no duplicate) + one NEW paper
# run 2 reuses two of run 1's papers as the "already added" case and one held-back paper as the "new" case,
# so the same screening folder drives both runs with no edits to it.
SCENARIO_RUN1 = ["10.1038/s41467-023-41941-z", "10.1016/s2213-2600(22)00226-0", "10.1126/science.abi5273"]
SCENARIO_NEW = "10.1038/s41586-024-08166-6"          # held back from run 1; recruited in run 2
SCENARIO_ALREADY = "10.1126/science.abi5273"         # recruited in run 1; revisited in run 2


def scenario_keys(screening_dir, kb_has_rows):
    """(keys, note) for the --scenario demo. The run is chosen by whether the KB already has rows,
    so `--continue` gives run 2 automatically."""
    ready, _ = intake.list_ready(screening_dir)
    present = set(ready)
    missing = [k for k in SCENARIO_RUN1 + [SCENARIO_NEW] if k not in present]
    if missing:
        sys.exit("Scenario papers are not all READY in this screening folder: " + ", ".join(missing))
    if kb_has_rows:
        return [SCENARIO_ALREADY, SCENARIO_NEW], (
            f"run 2: {SCENARIO_ALREADY} is already in the KB (expect no_action, no duplicate); "
            f"{SCENARIO_NEW} is new (expect a recruit).")
    return list(SCENARIO_RUN1), "run 1: recruit three new papers into the empty KB."


# ------------------------------------------------------------ the run
def keys_to_run(screening_dir, paper):
    ready, skipped = intake.list_ready(screening_dir)
    if paper in (None, "all"):
        return ready, skipped
    return [paper], skipped


def preflight_model():
    """A clear, early error for a real-model run, instead of a traceback when the graph is imported
    (the model is built at import time). Checks each role (main, and the verifier if it differs)."""
    from agent import settings
    problems = []
    for role in ("main", "verifier"):
        if role == "verifier" and settings.provider("verifier") == settings.provider("main") \
                and not os.environ.get("KB_VERIFIER_API_KEY"):
            continue                                   # verifier reuses the main model
        provider = settings.provider(role)
        if provider in ("openai", "anthropic") and not (settings.api_key(role) or settings.base_url(role)):
            env = settings.KEY_ENV.get(provider, "KB_API_KEY")
            problems.append(f"{role}: no {provider} API key. Set {env} (or KB_API_KEY), or add agent/keys.py, "
                            f"or use a local --base-url.")
        elif provider == "ollama":
            url = (settings.base_url(role) or "http://localhost:11434").rstrip("/")
            tags = url + ("" if url.endswith("/v1") else "/api/tags")
            try:
                import urllib.request
                urllib.request.urlopen(tags.replace("/v1/api/tags", "/api/tags"), timeout=3).read(1)
            except Exception:
                problems.append(f"{role}: Ollama is not reachable at {url}. Start it (`ollama serve`) and "
                                f"pull the model (`ollama pull {settings.model_name(role)}`), or use "
                                f"--provider openai/anthropic with a key.")
    if problems:
        sys.exit("Cannot start a model run:\n  " + "\n  ".join(problems))


def print_table(rows):
    print(f"\n{'paper':<34}{'action':<10}{'decision':<9}{'outcome':<22}{'rows':>6}")
    for r in rows:
        print(f"{r['key'][:33]:<34}{(r.get('action') or '-'):<10}{(r.get('decision') or '-'):<9}"
              f"{(r.get('outcome') or '-'):<22}{r.get('rows_added') or '':>6}")


def verify_audit(path):
    if not Path(path).exists():
        sys.exit(f"No audit log at {path}")
    ok, problem = audit.verify(path)
    events = audit.read_events(path)
    counts = {}
    for e in events:
        counts[e["event"]] = counts.get(e["event"], 0) + 1
    print(f"{path}: {len(events)} events, {len({e['run_id'] for e in events})} run(s), chain "
          + ("INTACT" if ok else f"BROKEN ({problem})"))
    for name, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {n:>6}  {name}")
    sys.exit(0 if ok else 1)


def main(argv=None, input_fn=input):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[_model_args()])
    ap.add_argument("--screening-dir", default=os.environ.get("SCREENING_DIR", str(DEFAULT_SCREENING)))
    ap.add_argument("--work", default=str(WORK), help="demo folder: kb/, audit.jsonl, proposals/, backups/, runs/")
    ap.add_argument("--paper", help="one DOI/key, or 'all' (default)")
    ap.add_argument("--scenario", action="store_true",
                    help="scripted two-run story: run 1 recruits 3 new papers; run 2 (with --continue) "
                         "pairs a paper already in the KB with a new one. Implies --mode mock.")
    ap.add_argument("--limit", type=int, help="only the first N READY papers")
    ap.add_argument("--mode", choices=["model", "mock"], default="model")
    ap.add_argument("--agent", choices=["auto", "empty-kb", "full"], default="auto")
    ap.add_argument("--approve", choices=["ask", "auto", "reject"], default="ask")
    ap.add_argument("--fresh", action="store_true", help="start from an empty KB (the old one is backed up first)")
    ap.add_argument("--continue", dest="cont", action="store_true", help="reuse the KB from the last run (default if one exists)")
    ap.add_argument("--no-preview", action="store_true", help="refuse rows built from the screener's stored preview")
    ap.add_argument("--data-root", help="where the screener's downloaded data is (default <screening-dir>/data)")
    ap.add_argument("--check", action="store_true", help="show what would run, then exit (writes nothing)")
    ap.add_argument("--verify-audit", action="store_true")
    a = ap.parse_args(argv)
    work = Path(a.work)
    if a.verify_audit:
        verify_audit(work / "audit.jsonl")
    if a.scenario:
        a.mode = "mock"                              # the scenario is a scripted story
    _apply_model_env(a)
    screening_dir = Path(a.screening_dir)
    kb_file = work / "kb" / "opkc.csv"
    scenario_note = None
    if a.scenario:
        kb_has_rows = kb_file.exists() and empty_kb.kb_row_count(kb_file) > 0 and not a.fresh
        keys, scenario_note = scenario_keys(screening_dir, kb_has_rows)
        _, skipped = intake.list_ready(screening_dir)
    else:
        keys, skipped = keys_to_run(screening_dir, a.paper)
    if a.limit:
        keys = keys[:a.limit]
    if a.check:
        rows = empty_kb.kb_row_count(kb_file) if kb_file.exists() else 0
        print(f"Screening: {screening_dir}\nDemo KB: {kb_file} ({rows} rows{'' if kb_file.exists() else ', not created yet'})")
        if scenario_note:
            print("Scenario:", scenario_note)
        print(f"READY ({len(keys)}):" + ("" if keys else " none"))
        for k in keys:
            print(f"  {k}")
        print(f"SKIPPED: {len(skipped)} (not DE/DAI, not screened, or awaiting review)")
        return []
    if not keys:
        sys.exit(f"No READY papers in {screening_dir}")

    # ---- the KB and the environment (read by the graph at import, so before importing it)
    os.environ.setdefault("OPKC_SCHEMA_PATH", str(ROOT / "schemas" / "opkc_schema.json"))
    reset = None
    if a.fresh and kb_file.exists() and empty_kb.kb_row_count(kb_file):
        archive = work / "archive" / time.strftime("%Y%m%d-%H%M%S")
        archive.mkdir(parents=True)
        shutil.move(str(kb_file), archive / "opkc.csv")      # never deleted: the old KB is kept
        reset = str(archive / "opkc.csv")
    env = empty_kb.prepare_workspace(work, REAL_KB, keep_existing=not a.fresh)
    os.environ.update(env)
    if a.mode == "model":
        preflight_model()                            # fail clearly BEFORE the graph builds the model
    rows_now = empty_kb.kb_row_count(kb_file)
    agent = a.agent if a.agent != "auto" else ("empty-kb" if rows_now == 0 else "full")
    if agent == "full":
        os.environ.pop("OPKC_CORPUS_DIR", None)          # the full agent may use the corpus reference
    if agent == "full":
        import maintain_graph as g
    else:
        import maintain_graph_empty_kb as g
    from agent import llm
    run_id = time.strftime("%Y%m%d-%H%M%S")
    log = audit.AuditLog(work / "audit.jsonl", run_id)
    model = "scripted (mock)" if a.mode == "mock" else f"{llm.describe('main')} | verifier {llm.describe('verifier')}"
    fp_before = fingerprint(screening_dir)
    log.record("run_start", argv=sys.argv[1:], user=getpass.getuser(), git_commit=_git_commit(), agent=agent,
               model=model, approve_policy=a.approve, screening_dir=str(screening_dir), screening_fingerprint=fp_before,
               kb_path=str(kb_file), kb=kb_state(kb_file), schema_sha256=_sha(settings.schema_path()),
               papers=keys, skipped_count=len(skipped), allow_preview=not a.no_preview, kb_reset_archived_to=reset,
               scenario=scenario_note)
    print(f"Run {run_id} | agent: {agent} | model: {model} | approve: {a.approve}\nDemo KB: {kb_file} ({rows_now} rows)"
          f"\nAudit log: {work / 'audit.jsonl'}\nPapers: {len(keys)}")
    if scenario_note:
        print("Scenario:", scenario_note)
    ctx = SimpleNamespace(log=log, screening_dir=screening_dir, work=work, run_id=run_id, agent=agent,
                          mock=a.mode == "mock", approve=a.approve, allow_preview=not a.no_preview,
                          data_root=Path(a.data_root) if a.data_root else screening_dir / "data", input_fn=input_fn,
                          vocab=recruit.vocabulary(REAL_KB))
    rows = []
    for n, key in enumerate(keys, 1):
        print(f"\n[{n}/{len(keys)}] {key}")
        row = run_paper(g, ctx, key, n)
        rows.append(row)
        print(f"  -> {row['outcome']}" + (f" ({row.get('reason')})" if row.get("reason") else ""))
    log.paper = None
    fp_after = fingerprint(screening_dir)
    final = kb_state(kb_file)
    summary = {}
    for r in rows:
        summary[r["outcome"]] = summary.get(r["outcome"], 0) + 1
    log.record("run_end", outcomes=summary, kb=final, screening_unchanged=fp_after == fp_before,
               screening_fingerprint=fp_after)
    ok, problem = audit.verify(work / "audit.jsonl")
    (work / "runs").mkdir(exist_ok=True)
    (work / "runs" / f"{run_id}.json").write_text(json.dumps(
        {"run_id": run_id, "agent": agent, "model": model, "approve": a.approve, "kb": final,
         "screening_unchanged": fp_after == fp_before, "papers": rows}, indent=2, default=str))
    print_table(rows)
    print(f"\nKB rows: {rows_now} -> {final['rows']}   screening folder unchanged: {fp_after == fp_before}"
          f"   audit chain: {'intact' if ok else 'BROKEN: ' + str(problem)}"
          f"\nAll papers remain READY in the screening folder; run again with --continue to test run 2.")
    return rows


if __name__ == "__main__":
    main()
