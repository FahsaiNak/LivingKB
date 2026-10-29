"""A/B evaluation of routing strategies (after LangChain's "model router in the harness").

Compares, on the same papers:
  A  router: confidence (one screen + token-probability threshold) + model tiers   <- proposed
  B  router: 3-screen vote + model tiers                                            <- ablation
  C  no router: always the full loop on the large models                            <- control

Reports per configuration:
  - agent accuracy: the label the agents derived, BEFORE any curator correction
  - McNemar exact test vs. the control on paired per-paper correctness
  - escalation rate (papers sent to the curator)
  - cost: LLM calls and a model-size-weighted proxy (median, p90); in Ollama mode
    also tokens and seconds
  - consistency: share of papers whose derived label is identical across --repeats

  python evaluate.py --mode mock                 # checks the harness; mock answers are fixed
  python evaluate.py --mode ollama --repeats 5   # the real experiment on local models

Mock mode replays scripted answers, so accuracy and consistency are 1.0 by
construction; only the cost columns are informative there.
"""
import argparse
import math
import statistics
from pathlib import Path

from config import MODEL_SIZE_B, Config
from core.paper import list_paper_ids, load_paper
from run_demo import ROOT, run

CONFIGS = {
    "A_confidence_router": dict(router_mode="confidence", tiering=True),
    "B_vote_router": dict(router_mode="vote", tiering=True),
    "C_full_loop_large": dict(router_mode="off", tiering=False, default_tier="large"),
}
CONTROL = "C_full_loop_large"


def mcnemar_exact(a_correct, c_correct):
    """Two-sided exact McNemar p-value on paired booleans."""
    b = sum(x and not y for x, y in zip(a_correct, c_correct))
    c = sum(y and not x for x, y in zip(a_correct, c_correct))
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(0, min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def p90(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, math.ceil(0.9 * len(xs)) - 1)]


def cost_units(usage):
    return sum(MODEL_SIZE_B.get(m, 10) * n for m, n in usage.get("by_model", {}).items())


def evaluate(mode, paper_ids, repeats, out_dir):
    gold = {pid: load_paper(pid)["meta"]["gold_label"] for pid in paper_ids}
    results = {}
    for name, overrides in CONFIGS.items():
        runs = []
        for r in range(repeats):
            recs = run(mode, paper_ids, cfg=Config(**overrides), quiet=True,
                       out_dir=Path(out_dir) / name / f"rep{r}")
            runs.append({rec["paper_id"]: rec for rec in recs})
        results[name] = runs

    rows = []
    for name, runs in results.items():
        first = runs[0]
        correct = [first[p]["label"]["derived"] == gold[p] for p in paper_ids]
        ctrl = [results[CONTROL][0][p]["label"]["derived"] == gold[p] for p in paper_ids]
        all_recs = [rec for run_ in runs for rec in run_.values()]
        calls = [rec["usage"]["calls"] for rec in all_recs]
        units = [cost_units(rec["usage"]) for rec in all_recs]
        consistent = [len({run_[p]["label"]["derived"] for run_ in runs}) == 1 for p in paper_ids]
        row = {
            "config": name,
            "accuracy": sum(correct) / len(correct),
            "mcnemar_p": "-" if name == CONTROL else f"{mcnemar_exact(correct, ctrl):.2f}",
            "escalated": sum(first[p]["review"]["required"] for p in paper_ids) / len(paper_ids),
            "fast_path": sum(first[p]["path"]["route"] == "fast" for p in paper_ids) / len(paper_ids),
            "calls_med": statistics.median(calls), "calls_p90": p90(calls),
            "units_med": statistics.median(units), "units_p90": p90(units),
            "consistency": sum(consistent) / len(consistent),
        }
        if mode == "ollama":
            toks = [rec["usage"]["prompt_tokens"] + rec["usage"]["output_tokens"] for rec in all_recs]
            secs = [rec["usage"]["seconds"] for rec in all_recs]
            row.update(tokens_med=statistics.median(toks), seconds_med=round(statistics.median(secs), 1))
        rows.append(row)

    base = next(r for r in rows if r["config"] == CONTROL)
    for r in rows:
        r["units_saved_vs_C"] = f"{1 - r['units_med'] / base['units_med']:.0%}" if base["units_med"] else "-"
    return rows


def to_markdown(rows, mode, n_papers, repeats):
    cols = list(rows[0].keys())
    fmt = lambda v: f"{v:.2f}" if isinstance(v, float) else str(v)
    lines = [f"# Routing A/B ({mode} mode, {n_papers} papers x {repeats} repeats)", "",
             "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(fmt(r[c]) for c in cols) + " |" for r in rows]
    lines += ["", "accuracy = agents' derived label vs gold, before the curator; "
              "units = calls weighted by model size (B params), a hardware-free cost proxy."]
    if mode == "mock":
        lines.append("Mock mode: answers are scripted, so accuracy/consistency are fixed; read the cost columns.")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["mock", "ollama"], default="mock")
    ap.add_argument("--repeats", type=int, default=1)
    a = ap.parse_args()
    ids = list_paper_ids()
    rows = evaluate(a.mode, ids, a.repeats, ROOT / "outputs" / "eval")
    md = to_markdown(rows, a.mode, len(ids), a.repeats)
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "outputs" / f"eval_{a.mode}.md").write_text(md)
    print(md)
