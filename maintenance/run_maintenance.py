"""KB-maintenance agent CLI.

  python run_maintenance.py queue                      # which screened papers are ready
  python run_maintenance.py run-screened KEY           # KEY = DOI or paper_id from the index
  python run_maintenance.py run-screened --all --interactive
  python run_maintenance.py run paper.md               # standalone, no screening context
  python run_maintenance.py approve THREAD_ID          # resume a paused review
  python run_maintenance.py reject  THREAD_ID

Choose the model (flags go before the command; the key comes from agent/keys.py or the environment):
  python run_maintenance.py --provider openai --model gpt-4o-mini run-screened KEY
  python run_maintenance.py --provider anthropic run-screened --all
  python run_maintenance.py --provider openai --base-url http://localhost:1234/v1 --model my-model run paper.md
  python run_maintenance.py --verifier-provider anthropic run-screened KEY   # independent verifier

The screener's folder comes from --screening-dir or $SCREENING_DIR.
Papers whose label was copied from the gold fixture (demo_auto_curator)
are skipped unless --allow-demo is given.
"""
import argparse
import os
import time
from pathlib import Path

from langgraph.types import Command


# >>> NEW: model flags. They must be applied BEFORE maintain_graph is imported, because the
# model is built at import time, so they are pre-parsed here and written to the environment.
# API keys are deliberately NOT a flag (they would end up in shell history): use agent/keys.py or env vars.
# allow_abbrev=False matters: otherwise "--mode" (run_demo.py) would be read as "--model".
def _model_args():
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    g = p.add_argument_group("model selection (put these BEFORE the command)")
    g.add_argument("--provider", choices=["ollama", "openai", "anthropic"], help="default: $KB_PROVIDER or ollama")
    g.add_argument("--model", help="model name, default: $KB_MODEL or the provider's default")
    g.add_argument("--base-url", help="custom endpoint, e.g. http://localhost:1234/v1")
    g.add_argument("--verifier-provider", choices=["ollama", "openai", "anthropic"])
    g.add_argument("--verifier-model")
    return p


if __name__ == "__main__":   # when imported (e.g. by run_demo.py) the importer sets the environment itself
    _pre, _ = _model_args().parse_known_args()
    for _value, _env in ((_pre.provider, "KB_PROVIDER"), (_pre.model, "KB_MODEL"), (_pre.base_url, "KB_BASE_URL"),
                         (_pre.verifier_provider, "KB_VERIFIER_PROVIDER"), (_pre.verifier_model, "KB_VERIFIER_MODEL")):
        if _value:
            os.environ[_env] = _value

from agent import intake, llm   # noqa: E402  >>> CHANGED: + llm
from maintain_graph import graph   # noqa: E402

# processing_status values this agent writes into the screener's index.
STATUS_MAP = {
    "applied": "kb_updated",
    "approved_manual": "kb_proposal_approved",   # saved to data/proposals/, apply by hand
    "rejected": "kb_proposal_rejected",
    "no_change": "kb_no_change",
    "failed": "kb_agent_failed",
}


def _config(thread_id):
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 80}


def _new_thread(label):
    return f"{label}-{int(time.time())}"   # fresh thread each run: no stale messages


def print_result(result):
    print("\n" + "=" * 70 + "\nWORKFLOW RESULT\n" + "=" * 70)
    print("Status:", "awaiting review" if result.get("__interrupt__") else result.get("status"))
    p = result.get("proposal")
    if p:
        print(f"\nACTION: {p.action}\n\nREASONING:\n{p.reasoning_summary}\n\nCONFIDENCE: {p.confidence}\n\nCHANGES:")
        for c in p.changes:
            print(f"  {c.field}: {c.old_value!r} -> {c.new_value!r}")
    v = result.get("validation")
    if v:
        print("\nVALIDATION:", v.valid)
        for x in v.errors:
            print("  ERROR:", x)
        for x in v.warnings:
            print("  WARNING:", x)
    v = result.get("verification")
    if v:
        print("\nVERIFICATION:", v.approved, "\n  ", v.summary)
        for x in v.errors:
            print("  ERROR:", x)
    for x in result.get("failure") or []:
        print("  FAILURE:", x)
    if result.get("proposal_path"):
        print("\nProposal saved:", result["proposal_path"])


def _ask_human(result, config):
    """Prompt in-process, resume the graph, repeat until it stops pausing."""
    while result.get("__interrupt__"):
        payload = result["__interrupt__"][0].value
        print_result(result)
        for w in payload.get("warnings", []):
            print("  WARNING:", w)
        answer = input("\nApprove this change? [approve/reject]: ").strip().lower()
        result = graph.invoke(Command(resume="approve" if answer == "approve" else "reject"), config)
    return result


def _record_status(result, thread_id):
    """Write this run's outcome into the screener's status index."""
    key = result.get("screening_key")
    if not key:
        return
    if result.get("__interrupt__"):
        status = "kb_review_pending"
    else:
        status = STATUS_MAP.get(result.get("status"), "kb_agent_failed")
    intake.mark_status(result["screening_dir"], key, result["screening_record_id"], status,
                       thread_id=thread_id, proposal_path=result.get("proposal_path"))
    print(f"Index: {key} -> {status}")


def _finish(result, thread_id):
    print_result(result)
    _record_status(result, thread_id)
    if result.get("__interrupt__"):
        print(f"\nPaused for review. Resume with:\n  python run_maintenance.py approve {thread_id}"
              f"\n  python run_maintenance.py reject {thread_id}")


def run_screened(screening_dir, key, allow_demo=False, interactive=False):
    item = intake.load_intake(screening_dir, key, allow_demo)
    thread_id = _new_thread(f"kb-{item.record['record_id']}")
    config = _config(thread_id)
    state = {
        "paper_path": str(item.record_path),
        "paper_text": item.paper_text,
        "screening": item.record,
        "screening_dir": str(screening_dir),
        "screening_key": item.key,
        "screening_record_id": item.record["record_id"],
        "attempt": 0, "max_attempts": 3, "agent_feedback": [], "status": "running",
    }
    if item.envelope:
        state["envelope"] = item.envelope
    if item.data_acquisition:
        state["data_acquisition"] = item.data_acquisition
    if item.preparation:
        state["preparation"] = item.preparation
    result = graph.invoke(state, config)
    if interactive:
        result = _ask_human(result, config)
    _finish(result, thread_id)
    return result


def run_standalone(paper_path, interactive=False):
    p = Path(paper_path)
    if p.suffix.lower() == ".json":
        try:
            import json as _json
            raw = _json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and ("record" in raw or "schema_version" in raw or "record_id" in raw):
                return run_screened(str(p.parent), p.name, allow_demo=True, interactive=interactive)
        except Exception:
            pass
    thread_id = _new_thread(p.stem)
    config = _config(thread_id)
    result = graph.invoke({
        "paper_path": str(paper_path), "paper_text": p.read_text(encoding="utf-8"),
        "attempt": 0, "max_attempts": 3, "agent_feedback": [], "status": "running",
    }, config)
    if interactive:
        result = _ask_human(result, config)
    _finish(result, thread_id)
    return result


def resume(thread_id, decision):
    result = graph.invoke(Command(resume=decision), _config(thread_id))
    _finish(result, thread_id)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[_model_args()])   # >>> CHANGED: + model flags
    ap.add_argument("--screening-dir", default=os.environ.get("SCREENING_DIR", "../screening"))
    sub = ap.add_subparsers(dest="command")

    q = sub.add_parser("queue")
    q.add_argument("--allow-demo", action="store_true")

    r = sub.add_parser("run-screened")
    r.add_argument("key", nargs="?", help="DOI or paper_id from the status index")
    r.add_argument("--all", action="store_true")
    r.add_argument("--allow-demo", action="store_true")
    r.add_argument("--interactive", action="store_true", help="prompt for approval in this process")

    s = sub.add_parser("run")
    s.add_argument("paper")
    s.add_argument("--interactive", action="store_true")

    sub.add_parser("approve").add_argument("thread_id")
    sub.add_parser("reject").add_argument("thread_id")

    a = ap.parse_args()
    if a.command in ("run-screened", "run"):   # >>> NEW: say which model is in use
        print(f"Model: {llm.describe('main')}  |  verifier: {llm.describe('verifier')}")

    if a.command == "queue":
        ready, skipped = intake.list_ready(a.screening_dir, a.allow_demo)
        print("READY:" + ("" if ready else " (none)"))
        for key in ready:
            print(f"  {key}")
        print("SKIPPED:")
        for key, why in skipped:
            print(f"  {key}: {why}")
    elif a.command == "run-screened":
        if a.all:
            keys = intake.list_ready(a.screening_dir, a.allow_demo)[0]
        elif a.key:
            key_path = Path(a.key)
            if key_path.is_file():
                keys = [key_path.name]
                a.screening_dir = str(key_path.parent)
            else:
                keys = [a.key]
        else:
            ap.error("give a KEY or --all")
        for key in keys:
            run_screened(a.screening_dir, key, a.allow_demo, a.interactive)
    elif a.command == "run":
        run_standalone(a.paper, a.interactive)
    elif a.command == "approve":
        resume(a.thread_id, "approve")
    elif a.command == "reject":
        resume(a.thread_id, "reject")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
