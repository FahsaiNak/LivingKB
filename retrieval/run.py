"""Run the Retrieval agent once.

  python run.py --goal "Find recent human challenge studies with daily viral load"
  python run.py --seed-doi 10.1038/s41467-023-41941-z      # chase citations of a KB paper
  python run.py --doi 10.1101/2020.03.09.20032896          # handle one specific paper

Options:
  --model claude-cli:sonnet   (default) your Claude subscription via `claude -p`;
                              also claude-cli:opus, claude-cli:haiku
  --model anthropic:claude-opus-5-5   an Anthropic API key (ANTHROPIC_API_KEY)
  --model ollama:qwen3:8b             a local or cluster Ollama server (pip install "pydantic-ai-slim[openai]")
  --domain domains/opkc.toml  what to look for and which KB to check (copy it for another field)
  --inbox outputs/inbox       where paper.md + meta.json are written for the screener

Each run writes outputs/runs/<time>/: report.json (the agent's answer), trace.json (every
tool call) and usage.json (model calls, tokens, cost, time).
"""
import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded  # noqa: E402
from pydantic_ai.usage import UsageLimits  # noqa: E402

from agent import ROOT, agent, make_deps  # noqa: E402
from claude_cli_model import claude_cli_model  # noqa: E402


def make_model(spec):
    if spec.startswith("claude-cli"):
        return claude_cli_model(spec.partition(":")[2] or "sonnet")
    if spec.startswith("ollama:"):
        check_ollama(spec.partition(":")[2])
    return spec  # any Pydantic AI model string, e.g. "anthropic:claude-opus-5-5"


def check_ollama(model):
    """Fail early, with the fix, if the Ollama server or model is missing.

    The agent's conversations reach tens of thousands of tokens, and Ollama's OpenAI-style
    endpoint ignores per-request context settings, so the server itself must be started with a
    large window, e.g.  OLLAMA_CONTEXT_LENGTH=32768 ollama serve
    """
    import httpx

    base = os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    try:
        tags = httpx.get(base.removesuffix("/v1") + "/api/tags", timeout=5).json()
    except Exception as e:
        raise SystemExit(f"Cannot reach Ollama at {base} ({e}).\n"
                         f"Start it with:  OLLAMA_CONTEXT_LENGTH=32768 ollama serve")
    have = {m["name"] for m in tags.get("models", [])}
    have |= {n.removesuffix(":latest") for n in have}
    if model not in have:
        raise SystemExit(f"Ollama has no model {model!r}. Run:  ollama pull {model}")
    print("Note: start Ollama with OLLAMA_CONTEXT_LENGTH=32768 (or more); otherwise long "
          "prompts are silently truncated.")


def build_prompt(args):
    if args.doi:
        return (f"Handle this one paper: {args.doi}. Check whether it is known, look for other "
                f"versions if it is a preprint, and retrieve the right version if appropriate.")
    if args.seed_doi:
        return (f"Find new papers related to the KB paper {args.seed_doi} by following its "
                f"citations (both directions), and retrieve the ones in scope.")
    return args.goal or "Find recent papers in scope that are not yet in the KB, and retrieve them."


def usage_summary(result, model, deps, seconds):
    u = result.usage() if callable(result.usage) else result.usage
    out = {"model": getattr(model, "model_name", str(model)), "model_requests": u.requests,
           "tool_calls": len(deps.trace), "input_tokens": u.input_tokens,
           "cache_read_tokens": u.cache_read_tokens, "cache_write_tokens": u.cache_write_tokens,
           "output_tokens": u.output_tokens, "wall_seconds": round(seconds, 1),
           "http_requests": len(deps.http.log),
           "http_from_cache": sum(1 for _, _, cached in deps.http.log if cached),
           "papers_delivered": len(deps.delivered)}
    calls = getattr(getattr(model, "function", None), "calls", None)
    if calls is not None:
        out["cost_usd"] = round(sum(c["cost_usd"] for c in calls), 4)
        out["model_seconds"] = round(sum(c["seconds"] for c in calls), 1)
        out["per_call"] = calls
    if deps.delivered and out.get("cost_usd") is not None:
        out["cost_usd_per_paper"] = round(out["cost_usd"] / len(deps.delivered), 4)
    return out


def run(args):
    model = make_model(args.model)
    deps = make_deps(args.domain, args.inbox, offline=args.offline, verbose=not args.quiet,
                     kb_index=args.kb_index)
    if args.max_papers:
        deps.domain.max_papers = args.max_papers
    deps.single_paper = bool(args.doi)
    prompt = build_prompt(args)
    print(f"Retrieval agent | domain {deps.domain.name} | model {args.model}\nGoal: {prompt}\n")

    t0 = time.time()
    out = ROOT / "outputs/runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    try:
        result = agent.run_sync(prompt, deps=deps, model=model,
                                usage_limits=UsageLimits(request_limit=deps.domain.max_model_requests))
    except (UnexpectedModelBehavior, UsageLimitExceeded) as e:
        # The agent gave up (malformed answers, or out of model calls). Keep the trace: a failed
        # run is a data point for the model benchmark, not a crash.
        (out / "trace.json").write_text(json.dumps(deps.trace, indent=2, default=str) + "\n")
        (out / "error.json").write_text(json.dumps({
            "error": type(e).__name__, "message": str(e), "model": args.model,
            "tool_calls": len(deps.trace), "papers_delivered": len(deps.delivered),
            "wall_seconds": round(time.time() - t0, 1)}, indent=2) + "\n")
        print(f"\nAgent failed: {type(e).__name__}: {e}\nRun files: {out}")
        raise SystemExit(1)
    seconds = time.time() - t0

    report = result.output.model_dump()
    usage = usage_summary(result, model, deps, seconds)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "trace.json").write_text(json.dumps(deps.trace, indent=2, default=str) + "\n")
    (out / "usage.json").write_text(json.dumps(usage, indent=2) + "\n")

    print(f"\n{report['summary']}\n")
    for d in report["delivered"]:
        print(f"  DELIVERED {d['doi']:<38} -> {args.inbox}/{d['paper_id']}/")
    for s in report["skipped"]:
        print(f"  skipped   {s['doi']:<38} {s['reason']}: {s['detail'][:70]}")
    for v in report["version_links"]:
        print(f"  version   {v['preprint_doi']} -> {v['published_doi']}")
    for q in report["questions_for_curator"]:
        print(f"  QUESTION  {q}")
    cost = f", ${usage['cost_usd']}" if "cost_usd" in usage else ""
    print(f"\n{usage['model_requests']} model calls, {usage['tool_calls']} tool calls, "
          f"{usage['input_tokens']:,} input / {usage['output_tokens']:,} output tokens{cost}, "
          f"{usage['wall_seconds']} s.  Run files: {out}")
    return report, usage, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--goal")
    ap.add_argument("--seed-doi")
    ap.add_argument("--doi")
    ap.add_argument("--model", default="claude-cli:sonnet")
    ap.add_argument("--domain", default=str(ROOT / "domains/opkc.toml"))
    ap.add_argument("--inbox", default=str(ROOT / "outputs/inbox"))
    ap.add_argument("--kb-index", help="override the domain's KB index CSV")
    ap.add_argument("--max-papers", type=int)
    ap.add_argument("--offline", action="store_true", help="use cached HTTP responses only")
    ap.add_argument("--quiet", action="store_true")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
