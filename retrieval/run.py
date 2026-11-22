"""Acquire original data with LangGraph: --doi DOI or --paper-id ID; --mode literature enables discovery."""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain.chat_models import init_chat_model

from agent import ROOT, make_deps, run_agent


def make_model(spec):
    if spec.startswith("ollama:"):
        from langchain_ollama import ChatOllama
        base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").removesuffix("/v1")
        return ChatOllama(model=spec.partition(":")[2], base_url=base, temperature=0,
                          num_ctx=32768, num_predict=4096, reasoning=False if "gpt-oss" not in spec else "low",
                          client_kwargs={"timeout": 120})
    return init_chat_model(spec, temperature=0)


def build_prompt(args):
    if args.doi:
        prompt = f"Handle this one paper: {args.doi}. Check known papers and other versions; retrieve the appropriate version."
    elif args.seed_doi:
        prompt = f"Find in-scope papers related to {args.seed_doi}, following citations in both directions."
    else:
        prompt = args.goal or "Find recent papers in scope that are not yet in the KB."
    if args.with_data:
        prompt += " For delivered papers, discover linked data sources and download relevant original data files."
    return prompt


def usage_summary(result, model, deps, seconds):
    messages = deps.model_messages
    usage = [getattr(m, "usage_metadata", None) or {} for m in messages]
    return {"framework": "langgraph", "model": getattr(model, "model", None) or getattr(model, "model_name", None),
            "model_requests": deps.model_attempts, "tool_calls": len(deps.trace),
            "input_tokens": sum(u.get("input_tokens", 0) for u in usage),
            "output_tokens": sum(u.get("output_tokens", 0) for u in usage),
            "wall_seconds": round(seconds, 2), "cost_usd": None,
            "http_requests": len(deps.http.log),
            "http_from_cache": sum(cached for _, _, cached in deps.http.log),
            "papers_delivered": len(deps.delivered)}


def run(args):
    model = None
    deps = make_deps(args.domain, args.inbox, cache_dir=args.cache_dir, offline=args.offline,
                     verbose=not args.quiet, kb_index=args.kb_index)
    if args.max_papers is not None:
        deps.domain.max_papers = args.max_papers
    if args.request_limit is not None:
        deps.domain.max_model_requests = args.request_limit
    if deps.domain.max_papers < 1 or deps.domain.max_model_requests < 1:
        raise ValueError("paper and model-request budgets must be positive")
    deps.single_paper = bool(args.doi)
    deps.with_data = args.with_data
    out = Path(args.runs_dir) / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    try:
        if args.mode == "acquire":
            from data_graph import run_acquisition
            report = run_acquisition(deps, doi=args.doi, paper_id=args.paper_id)
            (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
            print(f"{report['status']}: {report['data_files_downloaded']} data candidates downloaded. Run files: {out}")
            return report, usage_summary(None, model, deps, time.monotonic() - t0), out
        model = make_model(args.model)
        result = run_agent(build_prompt(args), deps, model)
    except Exception as exc:
        (out / "error.json").write_text(json.dumps({"error": type(exc).__name__, "message": str(exc)}, indent=2))
        raise
    finally:
        (out / "trace.json").write_text(json.dumps(deps.trace, indent=2, default=str) + "\n")
        usage = usage_summary(None, model, deps, time.monotonic() - t0)
        (out / "usage.json").write_text(json.dumps(usage, indent=2) + "\n")
    report = result.output.model_dump()
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['summary']}\nDelivered: {len(report['delivered'])}. Run files: {out}")
    return report, usage, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    trigger = parser.add_mutually_exclusive_group()
    trigger.add_argument("--goal")
    trigger.add_argument("--doi")
    trigger.add_argument("--seed-doi")
    parser.add_argument("--mode", choices=["acquire", "literature"], default="acquire")
    trigger.add_argument("--paper-id", help="acquire data from an existing inbox paper")
    parser.add_argument("--model", default="ollama:qwen3:8b")
    parser.add_argument("--domain", default=str(ROOT / "domains/opkc.toml"))
    parser.add_argument("--inbox", default=str(ROOT.parent / "desk" / "inbox"), help="prepared papers (default: %(default)s)")
    parser.add_argument("--runs-dir", default=str(ROOT / "outputs/runs"))
    parser.add_argument("--cache-dir", default=str(ROOT / ".cache/http"))
    parser.add_argument("--kb-index")
    parser.add_argument("--max-papers", type=int)
    parser.add_argument("--request-limit", type=int)
    parser.add_argument("--with-data", action="store_true", help="discover and download linked datasets")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    if args.mode == "acquire" and not (args.doi or args.paper_id):
        parser.error("data acquisition requires --doi or --paper-id; use --mode literature for discovery")
    run(args)


if __name__ == "__main__":
    main()
