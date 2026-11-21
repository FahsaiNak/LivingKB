"""Empty-KB test run of the maintenance agent.
For each screened paper, the agent recommends a KB action from the OPKC schema and the screening
output ONLY, against a KB that has the OPKC columns and zero rows. Nothing is applied and the
screener's folder is never written to (no status write-back). The report compares each
recommendation with the action the schema and the screener's necessary_fields allow.
  python run_empty_kb.py --screening-dir DIR --check              # list READY papers, no model
  python run_empty_kb.py --screening-dir DIR --mode mock          # scripted model: plumbing check only
  python run_empty_kb.py --screening-dir DIR --provider openai    # the real model, every READY paper
  python run_empty_kb.py --screening-dir DIR --paper 10.7554/elife.81849 --provider anthropic
Output goes to --out (default data/empty_kb_runs/<timestamp>): report.json, report.md, kb/opkc.csv.
The real KB (data/kb/opkc.csv) is only read for its column header.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from agent import empty_kb, intake, settings   # noqa: E402  (no langgraph needed for these)


def _model_args():
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    g = p.add_argument_group("model selection")
    g.add_argument("--provider", choices=["ollama", "openai", "anthropic"])
    g.add_argument("--model")
    g.add_argument("--base-url")
    g.add_argument("--verifier-provider", choices=["ollama", "openai", "anthropic"])
    g.add_argument("--verifier-model")
    return p


def _apply_model_env(args):
    for value, name in ((args.provider, "KB_PROVIDER"), (args.model, "KB_MODEL"),
                        (args.base_url, "KB_BASE_URL"), (args.verifier_provider, "KB_VERIFIER_PROVIDER"),
                        (args.verifier_model, "KB_VERIFIER_MODEL")):
        if value:
            os.environ[name] = value


def _keys(screening_dir, paper):
    ready, skipped = intake.list_ready(screening_dir)
    if paper in (None, "all"):
        return ready, skipped
    return [paper], skipped


def run_one(g, screening_dir, key, mock):
    """Run the graph on one paper; return its report row (the graph pauses at human review)."""
    from agent import scripted
    item = empty_kb.screening_only_intake(screening_dir, key)
    if mock:
        scripted.install(g, [scripted.recruit_proposal(item.record)])
    thread_id = f"empty-kb-{item.record['record_id']}-{int(time.time())}"
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 80}
    state = {
        "paper_path": str(item.record_path), "paper_text": item.paper_text,
        "screening": item.record, "screening_dir": str(screening_dir), "screening_key": item.key,
        "screening_record_id": item.record["record_id"],
        "attempt": 0, "max_attempts": 3, "agent_feedback": [], "status": "running",
    }
    for name, value in (("envelope", item.envelope), ("data_acquisition", item.data_acquisition),
                        ("preparation", item.preparation)):
        if value:
            state[name] = value
    error = None
    try:
        result = g.graph.invoke(state, config)
    except Exception as e:   # e.g. the model is unreachable; keep the schema/screening columns in the row
        error = f"{type(e).__name__}: {e}"
        result = {"status": "failed", "failure": [error]}
    row = empty_kb.summarize(item.key, item.record, result)
    row["thread_id"] = thread_id
    if error:
        row.update(outcome="error", error=error)
    if result.get("proposal") is not None:
        row["proposal"] = result["proposal"].model_dump()
    return row


def markdown(rows, meta) -> str:
    lines = [
        "# Empty-KB maintenance test", "",
        f"- screening dir: `{meta['screening_dir']}`",
        f"- model: {meta['model']}" + (" (scripted: plumbing check, not a recommendation)" if meta["mock"] else ""),
        f"- KB rows before / after: {meta['kb_rows_before']} / {meta['kb_rows_after']}",
        f"- papers: {len(rows)}; recommendation matches what schema + screening allow: "
        f"{sum(1 for r in rows if r.get('matches_expected'))}", "",
        "| paper | label | action | expected | match | essential fields missing | warnings |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append("| {key} | {label} | {action} | {expected} | {match} | {missing} | {warn} |".format(
            key=r["key"], label=r.get("label"), action=r.get("action") or r["outcome"],
            expected="/".join(r.get("expected_actions", [])), match="yes" if r.get("matches_expected") else "NO",
            missing=", ".join(r.get("schema_missing", [])) or "-", warn=len(r.get("warnings", []))))
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[_model_args()])
    ap.add_argument("--screening-dir", default=os.environ.get("SCREENING_DIR", "../screening"))
    ap.add_argument("--paper", help="a DOI/key from the status index, or 'all' (default)")
    ap.add_argument("--mode", choices=["model", "mock"], default="model",
                    help="mock = scripted model, checks the wiring only")
    ap.add_argument("--out", help="folder for the report and the empty KB")
    ap.add_argument("--real-kb", help="real OPKC CSV, read only for its header (default data/kb/opkc.csv)")
    ap.add_argument("--check", action="store_true", help="list READY papers and exit")
    a = ap.parse_args()
    _apply_model_env(a)

    keys, skipped = _keys(a.screening_dir, a.paper)
    if a.check:
        print("READY:" + ("" if keys else " (none)"))
        for k in keys:
            print(f"  {k}")
        print("SKIPPED:")
        for k, why in skipped:
            print(f"  {k}: {why}")
        return
    if not keys:
        sys.exit("No READY papers in " + str(a.screening_dir))

    work = Path(a.out) if a.out else ROOT / "data" / "empty_kb_runs" / time.strftime("%Y%m%d-%H%M%S")
    env = empty_kb.prepare_workspace(work, a.real_kb)
    os.environ.update(env)   # BEFORE importing the graph: it reads these at import time
    kb_file = env["OPKC_KB_PATH"]
    import maintain_graph_empty_kb as g   # noqa: E402
    from agent import llm
    model = f"{llm.describe('main')} | verifier {llm.describe('verifier')}"
    print(f"Model: {model}\nEmpty KB: {kb_file} ({empty_kb.kb_row_count(kb_file)} rows)")

    rows = []
    for key in keys:
        try:
            row = run_one(g, a.screening_dir, key, a.mode == "mock")
        except Exception as e:   # intake failed (not ready, bad file): one paper must not stop the batch
            row = {"key": key, "outcome": "error", "error": f"{type(e).__name__}: {e}",
                   "matches_expected": False, "expected_actions": [], "schema_missing": [], "warnings": []}
        rows.append(row)
        print(f"  {key}: {row.get('action') or row['outcome']}"
              f" (expected {'/'.join(row.get('expected_actions', [])) or '?'})")

    meta = {"screening_dir": str(a.screening_dir), "model": model, "mock": a.mode == "mock",
            "schema": str(settings.schema_path()), "kb_rows_before": 0,
            "kb_rows_after": empty_kb.kb_row_count(kb_file)}
    (work / "report.json").write_text(json.dumps({"meta": meta, "papers": rows}, indent=2, default=str))
    (work / "report.md").write_text(markdown(rows, meta))
    print(f"\nKB rows after the run: {meta['kb_rows_after']} (must be 0)\nReport: {work / 'report.md'}")
    if meta["kb_rows_after"]:
        sys.exit("The empty KB gained rows: that must not happen in test mode.")
    errored = [r["key"] for r in rows if r["outcome"] == "error"]
    if errored:
        sys.exit(f"{len(errored)} paper(s) errored (see report): " + ", ".join(errored))


if __name__ == "__main__":
    main()
