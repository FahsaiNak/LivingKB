"""Evaluate the Retrieval agent against OPKC's hand-curated literature list.

OPKC curators found and labeled ~130 papers by hand (fixtures/opkc/opkc_papers.csv,
from scripts/import_opkc.py). We use that list as ground truth in three ways:

  python evaluate.py conversion           # no LLM: can every OPKC paper be fetched and
                                          # converted to valid screener markdown? JATS vs PDF.
  python evaluate.py rediscovery          # LLM: KB = OPKC papers before a cutoff date; does the
                                          # agent find the OPKC papers published after it?
  python evaluate.py versions             # LLM: OPKC preprints; does the agent find and link
                                          # the journal version, and avoid false links?

Results go to outputs/eval/<experiment>/: results.json (per item) and summary.md (tables),
including model calls, tokens and cost for the LLM experiments.
"""
import argparse
import csv
import json
import os
import shutil
import time
from collections import Counter, defaultdict
from pathlib import Path

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from pydantic_ai.usage import UsageLimits  # noqa: E402

from agent import ROOT, agent, make_deps  # noqa: E402
from core import sources  # noqa: E402
from core.retrieve import retrieve  # noqa: E402
from run import make_model, usage_summary  # noqa: E402
from scripts.import_opkc import KB_COLUMNS, kb_row  # noqa: E402

OPKC = ROOT / "fixtures/opkc/opkc_papers.csv"
OUT = ROOT / "outputs/eval"
USEFUL = {"DE", "DE-NEA", "DME", "DIGESTED"}  # labels where the paper holds (or may hold) data


def load_opkc():
    with open(OPKC, newline="") as f:
        return list(csv.DictReader(f))


def write_kb(rows, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(KB_COLUMNS)
        w.writerows(kb_row(r) for r in rows)


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def save(name, results, summary):
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "results.json").write_text(json.dumps(results, indent=2, default=str) + "\n")
    (folder / "summary.md").write_text(summary + "\n")
    print(summary)
    print(f"\nWritten to {folder}")


# ------------------------------------------------------------------ 1. conversion

def conversion(args):
    """Fetch + convert + validate every OPKC paper (no LLM). Also run the PDF route on papers
    that have structured XML, to measure what PDF conversion loses on the same paper."""
    rows = load_opkc()[: args.limit or None]
    inbox = OUT / "conversion/inbox"
    shutil.rmtree(inbox, ignore_errors=True)
    deps = make_deps(ROOT / "domains/opkc.toml", inbox, kb_index="/dev/null",
                     gold_labels={r["doi"]: r["label"] for r in rows})
    pdf_deps = make_deps(ROOT / "domains/opkc.toml", OUT / "conversion/inbox_pdf",
                         kb_index="/dev/null")
    results = []
    for i, r in enumerate(rows, 1):
        t0 = time.time()
        try:
            rep = retrieve(deps, r["doi"])
        except Exception as e:  # one bad paper must not stop the evaluation
            rep = {"delivered": False, "reason": f"error: {e}", "attempts": [], "routes_available": []}
        item = {"doi": r["doi"], "name": r["name"], "label": r["label"],
                "routes_available": rep.get("routes_available", []),
                "delivered": rep["delivered"], "route": rep.get("route"),
                "fidelity": rep.get("fidelity"), "reason": rep.get("reason"),
                "availability_found": any("availab" in s.lower() for s in rep.get("sections", [])),
                "n_sections": len(rep.get("sections", [])),
                "warnings": rep.get("warnings", []), "seconds": round(time.time() - t0, 1)}
        if rep.get("route", "").startswith("jats") and "pdf" in item["routes_available"]:
            try:
                p = retrieve(pdf_deps, r["doi"], route="pdf")
                att = p["attempts"][-1] if p["attempts"] else {}
                item["pdf_comparison"] = {
                    "delivered": p["delivered"], "fidelity": att.get("fidelity"),
                    "availability_found": any("availab" in s.lower() for s in p.get("sections", [])),
                    "n_sections": len(p.get("sections", [])),
                    "issues": [x["code"] for x in att.get("issues", [])] or att.get("error")}
            except Exception as e:
                item["pdf_comparison"] = {"delivered": False, "issues": f"error: {e}"}
        results.append(item)
        print(f"[{i}/{len(rows)}] {r['doi']:<40} {r['label']:<9} "
              f"{'OK ' + str(item['route']) if item['delivered'] else 'FAIL ' + str(item['reason'])[:50]}"
              f" fid={item['fidelity']}", flush=True)

    n = len(results)
    delivered = [x for x in results if x["delivered"]]
    by_route = Counter(x["route"] for x in delivered)
    no_text = sum(1 for x in results if not x["routes_available"])
    by_label = defaultdict(lambda: [0, 0])
    for x in results:
        by_label[x["label"]][0] += 1
        by_label[x["label"]][1] += x["delivered"]
    fids = [x["fidelity"] for x in delivered if x["fidelity"] is not None]
    pairs = [x for x in results if x.get("pdf_comparison")]

    def mean(v):
        v = [x for x in v if x is not None]
        return round(sum(v) / len(v), 3) if v else "n/a"

    s = [f"# Conversion over the OPKC literature list ({n} papers)\n",
         md_table(["outcome", "papers", "share"], [
             ["delivered to the screener", len(delivered), f"{len(delivered) / n:.0%}"],
             ["  via PMC XML (jats_pmc)", by_route["jats_pmc"], ""],
             ["  via preprint XML (jats_preprint)", by_route["jats_preprint"], ""],
             ["  via PDF", by_route["pdf"], ""],
             ["no open full text anywhere", no_text, f"{no_text / n:.0%}"],
             ["full text found but failed validation", n - len(delivered) - no_text, ""],
             ["delivered with a '## ...availability' section",
              sum(x["availability_found"] for x in delivered), ""],
             ["mean abstract fidelity of delivered papers", mean(fids), ""]]),
         "\n## By OPKC label\n",
         md_table(["label", "papers", "delivered"],
                  [[k, v[0], v[1]] for k, v in sorted(by_label.items())])]
    if pairs:
        s += [f"\n## Same papers, structured XML vs PDF ({len(pairs)} papers with both)\n",
              md_table(["measure", "XML route", "PDF route"], [
                  ["passes validation", len(pairs), sum(p["pdf_comparison"]["delivered"] for p in pairs)],
                  ["mean abstract fidelity", mean(p["fidelity"] for p in pairs),
                   mean(p["pdf_comparison"].get("fidelity") for p in pairs)],
                  ["availability section found", sum(p["availability_found"] for p in pairs),
                   sum(bool(p["pdf_comparison"].get("availability_found")) for p in pairs)],
                  ["mean '##' sections", mean(p["n_sections"] for p in pairs),
                   mean(p["pdf_comparison"].get("n_sections") for p in pairs)]])]
    save("conversion", results, "\n".join(s))


# ------------------------------------------------------------------ 2. rediscovery

def add_dates(rows, deps):
    for r in rows:
        rec = sources.epmc_by_doi(deps.http, r["doi"]) or {}
        if not rec.get("date"):
            oa, _ = sources.openalex_work(deps.http, r["doi"])
            rec = {**rec, "date": (oa or {}).get("date"), "title": (oa or {}).get("title")}
        r["date"], r["title"] = rec.get("date") or "", rec.get("title") or ""
    return rows


def run_agent(prompt, deps, model_spec, request_limit):
    model = make_model(model_spec)
    t0 = time.time()
    result = agent.run_sync(prompt, deps=deps, model=model,
                            usage_limits=UsageLimits(request_limit=request_limit))
    return result.output.model_dump(), usage_summary(result, model, deps, time.time() - t0)


def rediscovery(args):
    """Time split: the KB holds OPKC papers published before --cutoff; targets are the OPKC
    papers published on or after it. The agent searches without being told the targets."""
    probe = make_deps(ROOT / "domains/opkc.toml", OUT / "probe", kb_index="/dev/null")
    rows = add_dates(load_opkc(), probe)
    kb_rows = [r for r in rows if r["date"] and r["date"] < args.cutoff]
    targets = [r for r in rows if r["date"] >= args.cutoff]
    useful_targets = {r["doi"] for r in targets if r["label"] in USEFUL}
    label_of = {r["doi"]: r["label"] for r in rows}

    folder = OUT / f"rediscovery_{args.model.replace(':', '_')}{args.tag}"
    shutil.rmtree(folder / "inbox", ignore_errors=True)
    write_kb(kb_rows, folder / "kb_index.csv")
    deps = make_deps(ROOT / "domains/opkc.toml", folder / "inbox", kb_index=folder / "kb_index.csv",
                     gold_labels=label_of, verbose=True)
    deps.domain.max_papers = args.max_papers
    year = args.cutoff[:4]
    prompt = (f"Monitoring run: find papers in scope published since {args.cutoff} "
              f"(Europe PMC: PUB_YEAR:[{year} TO 2026] or FIRST_PDATE:[{args.cutoff} TO 2026-12-31]) "
              f"that are not yet in the KB, and retrieve up to {args.max_papers} of the most "
              f"promising. Use several different searches and citation chasing from KB papers.")
    print(f"KB: {len(kb_rows)} OPKC papers before {args.cutoff}; targets: {len(targets)} "
          f"after it ({len(useful_targets)} with data labels {sorted(USEFUL)})\n")
    report, usage = run_agent(prompt, deps, args.model, args.request_limit)

    # Baseline without an agent: the domain's fixed seed queries, same date filter, 25 hits each.
    baseline = set()
    for q in deps.domain.seed_queries:
        baseline |= {r["doi"] for r in sources.epmc_search(
            deps.http, f"({q}) AND FIRST_PDATE:[{args.cutoff} TO 2026-12-31]", 25)}

    delivered = [sources.normalize_doi(d["doi"]) for d in report["delivered"]]
    seen = deps.seen
    tried_known = [s for s in deps.trace if s["tool"] == "retrieve_paper"
                   and deps.known.lookup(s["args"]["doi"]) and s["args"]["doi"] not in delivered]
    in_opkc = [d for d in delivered if d in label_of]
    results = {"cutoff": args.cutoff, "kb_size": len(kb_rows), "targets": [r["doi"] for r in targets],
               "useful_targets": sorted(useful_targets), "report": report, "usage": usage,
               "seen": sorted(seen), "baseline_seen": sorted(baseline), "delivered": delivered,
               "trace": deps.trace}
    usage_rows = [[k, usage.get(k)] for k in ("model", "model_requests", "tool_calls", "input_tokens",
                                             "cache_read_tokens", "output_tokens", "cost_usd",
                                             "cost_usd_per_paper", "wall_seconds", "http_requests")]
    s = [f"# Rediscovery: KB = OPKC before {args.cutoff}, targets = OPKC after it\n",
         md_table(["measure", "value"], [
             ["OPKC papers in the KB", len(kb_rows)],
             ["OPKC targets after the cutoff (data labels)", f"{len(targets)} ({len(useful_targets)})"],
             ["targets the agent saw in its searches", f"{len(seen & {r['doi'] for r in targets})}"
              f" / {len(targets)}"],
             ["data-label targets the agent saw", f"{len(seen & useful_targets)} / {len(useful_targets)}"],
             ["  baseline: fixed seed queries, no agent (all / data labels)",
              f"{len(baseline & {r['doi'] for r in targets})} / "
              f"{len(baseline & useful_targets)} (of {len(baseline)} results)"],
             ["candidates the agent saw", len(seen)],
             ["papers delivered", len(delivered)],
             ["delivered papers that are OPKC targets", len(in_opkc)],
             ["  of which OPKC labels", ", ".join(f"{label_of[d]}" for d in in_opkc) or "-"],
             ["delivered papers OPKC has not listed (new candidates)", len(delivered) - len(in_opkc)],
             ["attempts to retrieve a paper already in the KB", len(tried_known)],
             ["skipped as already known / version of known",
              sum(x["reason"] in ("already_known", "version_of_known") for x in report["skipped"])],
             ["skipped as out of scope", sum(x["reason"] == "out_of_scope" for x in report["skipped"])]]),
         "\n## Cost\n", md_table(["measure", "value"], usage_rows),
         "\n## Delivered\n",
         md_table(["doi", "OPKC label", "why in scope"],
                  [[d["doi"], label_of.get(sources.normalize_doi(d["doi"]), "not in OPKC"),
                    d["why_in_scope"][:90]] for d in report["delivered"]])]
    save(folder.name, results, "\n".join(s))


# ------------------------------------------------------------------ 3. versions

VERSION_CASES = [
    # (preprint doi, expected journal doi or None, note)
    ("10.1101/2020.03.09.20032896", "10.1038/s41591-020-0877-5",
     "Kujawski 2020: medRxiv preprint, later Nature Medicine under a different title; "
     "no server records the link"),
    ("10.1101/2020.03.06.20031856", "10.1016/j.micinf.2020.05.008",
     "Liu 2020: medRxiv serology preprint; medRxiv records its Microbes and Infection version"),
    ("10.1101/2022.02.10.479935", "10.1126/scitranslmed.abo5019",
     "Waickman 2022: bioRxiv preprint whose Sci Transl Med version OPKC has already digested; "
     "expected: link it and skip as version_of_known"),
    ("10.1101/2025.02.01.636082", None,
     "Eales 2025: OPKC marks it DAI because its data come from three Nature papers; "
     "those are different studies, not versions of it"),
]


def versions(args):
    rows = load_opkc()
    results, usages = [], []
    for pre, expected, note in VERSION_CASES:
        folder = OUT / f"versions_{args.model.replace(':', '_')}" / sources.normalize_doi(pre).replace("/", "_")
        shutil.rmtree(folder, ignore_errors=True)
        kb = [r for r in rows if r["doi"] != pre]  # everything OPKC knows except this preprint
        write_kb(kb, folder / "kb_index.csv")
        deps = make_deps(ROOT / "domains/opkc.toml", folder / "inbox", kb_index=folder / "kb_index.csv",
                         verbose=True)
        deps.single_paper = True
        print(f"\n=== {pre}: {note}")
        report, usage = run_agent(
            f"Handle this one paper: {pre}. Check whether it is known, look for other versions "
            f"since it is a preprint, and retrieve the right version if appropriate.",
            deps, args.model, 15)
        links = {(sources.normalize_doi(v["preprint_doi"]), sources.normalize_doi(v["published_doi"]))
                 for v in report["version_links"]}
        linked_to = sorted({b for a, b in links if a == pre})
        correct = (expected in linked_to) if expected else not linked_to
        results.append({"preprint": pre, "expected": expected, "linked_to": linked_to,
                        "correct": correct, "delivered": [d["doi"] for d in report["delivered"]],
                        "questions": report["questions_for_curator"], "usage": usage, "note": note})
        usages.append(usage)
    s = [f"# Version linking ({len(results)} OPKC preprints)\n",
         md_table(["preprint", "expected journal version", "agent linked", "correct", "delivered",
                   "calls", "cost $"],
                  [[r["preprint"], r["expected"] or "none (different studies)",
                    ", ".join(r["linked_to"]) or "none", "yes" if r["correct"] else "NO",
                    ", ".join(r["delivered"]) or "-", r["usage"]["model_requests"],
                    r["usage"].get("cost_usd")] for r in results]),
         f"\nCorrect: {sum(r['correct'] for r in results)}/{len(results)}. "
         f"Total cost ${round(sum(u.get('cost_usd') or 0 for u in usages), 3)}."]
    save(f"versions_{args.model.replace(':', '_')}", results, "\n".join(s))


# ------------------------------------------------------------------ report

def _total_cost(results):
    costs = [r["usage"].get("cost_usd") for r in results]
    return "n/a (local model)" if any(c is None for c in costs) else round(sum(costs), 3)


def report(args):
    """Combine every experiment under outputs/eval/ into RESULTS.md."""
    out = ["# Retrieval agent: results on the OPKC literature list", "",
           "Generated by `python evaluate.py report` from outputs/eval/*/results.json.", ""]

    conv = OUT / "conversion/summary.md"
    if conv.exists():
        out += ["## 1. Conversion (no model)", "",
                conv.read_text().split("\n", 1)[1].strip(), ""]

    ver = sorted(OUT.glob("versions_*/results.json"))
    if ver:
        out += ["## 2. Version linking", "",
                md_table(["model", "correct", "cases", "model calls", "cost $ (total)"],
                         [[f.parent.name.removeprefix("versions_").removeprefix("claude-cli_"),
                           sum(r["correct"] for r in json.loads(f.read_text())),
                           len(json.loads(f.read_text())),
                           sum(r["usage"]["model_requests"] for r in json.loads(f.read_text())),
                           _total_cost(json.loads(f.read_text()))]
                          for f in ver]), ""]
        first = json.loads(ver[0].read_text())
        out += [md_table(["preprint", "expected journal version", "case"],
                         [[r["preprint"], r["expected"] or "none", r["note"]] for r in first]), ""]

    runs = defaultdict(list)
    for f in sorted(OUT.glob("rediscovery_*/results.json")):
        r = json.loads(f.read_text())
        model = r["usage"]["model"].removeprefix("claude-cli:").removeprefix("ollama:")
        targets, useful = set(r["targets"]), set(r["useful_targets"])
        labels = {}
        with open(OPKC, newline="") as fh:
            labels = {x["doi"]: x["label"] for x in csv.DictReader(fh)}
        runs[model].append({
            "seen": len(set(r["seen"]) & targets), "seen_useful": len(set(r["seen"]) & useful),
            "baseline_useful": len(set(r.get("baseline_seen", [])) & useful),
            "candidates": len(r["seen"]), "delivered": len(r["delivered"]),
            "delivered_opkc": sum(d in labels for d in r["delivered"]),
            "calls": r["usage"]["model_requests"], "tools": r["usage"]["tool_calls"],
            "in_tok": r["usage"]["input_tokens"], "out_tok": r["usage"]["output_tokens"],
            "cost": r["usage"].get("cost_usd"), "secs": r["usage"]["wall_seconds"],
            "n_targets": len(targets), "n_useful": len(useful), "kb": r["kb_size"]})
    if runs:
        def stat(model, key):
            v = [x[key] for x in runs[model]]
            if any(x is None for x in v):
                return "n/a (local model)"
            m = sum(v) / len(v)
            fmt = (lambda x: f"{x:,.0f}") if m >= 100 else (lambda x: f"{x:.2f}" if key == "cost" else f"{x:.1f}")
            return fmt(m) + (f" ({fmt(min(v))}–{fmt(max(v))})" if len(v) > 1 else "")
        any_run = next(iter(runs.values()))[0]
        out += ["## 3. Rediscovery (time split at 2024-01-01)", "",
                f"KB = {any_run['kb']} OPKC papers published before 2024; targets = the "
                f"{any_run['n_targets']} OPKC papers published since ({any_run['n_useful']} with data "
                f"labels DE, DE-NEA, DME, DIGESTED). Means over runs, range in brackets.", "",
                md_table(["measure"] + [f"{m} (n={len(runs[m])})" for m in runs], [
                    ["data-label targets seen in searches"] + [stat(m, "seen_useful") for m in runs],
                    ["all targets seen"] + [stat(m, "seen") for m in runs],
                    ["fixed seed queries, no agent: data-label targets"] + [stat(m, "baseline_useful") for m in runs],
                    ["candidates surveyed"] + [stat(m, "candidates") for m in runs],
                    ["papers delivered"] + [stat(m, "delivered") for m in runs],
                    ["delivered papers that are in OPKC"] + [stat(m, "delivered_opkc") for m in runs],
                    ["model calls"] + [stat(m, "calls") for m in runs],
                    ["tool calls"] + [stat(m, "tools") for m in runs],
                    ["input tokens (incl. cache)"] + [stat(m, "in_tok") for m in runs],
                    ["output tokens"] + [stat(m, "out_tok") for m in runs],
                    ["cost $ (subscription-equivalent)"] + [stat(m, "cost") for m in runs],
                    ["wall time s"] + [stat(m, "secs") for m in runs]]), ""]
        out += ["Costs are what `claude -p` reports (API-equivalent dollars counted against a "
                "subscription). The single Opus run used an earlier wording of the claude -p adapter "
                "prompt ('tools' rather than 'actions'); the agent, tools and task were the same.", ""]
    (ROOT / "RESULTS.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experiment", choices=["conversion", "rediscovery", "versions", "report"])
    ap.add_argument("--model", default="claude-cli:sonnet")
    ap.add_argument("--limit", type=int, help="conversion: only the first N papers")
    ap.add_argument("--cutoff", default="2024-01-01", help="rediscovery: KB/target split date")
    ap.add_argument("--max-papers", type=int, default=8, help="rediscovery: delivery budget")
    ap.add_argument("--request-limit", type=int, default=40, help="rediscovery: model-call budget")
    ap.add_argument("--tag", default="", help="suffix for the output folder (repeated runs)")
    args = ap.parse_args()
    {"conversion": conversion, "rediscovery": rediscovery, "versions": versions,
     "report": report}[args.experiment](args)


if __name__ == "__main__":
    main()
