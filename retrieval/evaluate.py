"""Evaluate LangGraph retrieval on OPKC: conversion, rediscovery, versions, datasets, report."""
import argparse
import csv
import hashlib
import importlib.metadata
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from agent import ROOT, make_deps, run_agent
from core import retrieve, sources
from core.benchmark import split_corpus, discovery_metrics, compare_artifact
from run import make_model, usage_summary

OPKC = ROOT / "fixtures/opkc/opkc_papers.csv"
OUT = ROOT / "outputs/eval"


def load_opkc():
    with OPKC.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def provenance(args):
    return {"framework": "langgraph", "langgraph_version": importlib.metadata.version("langgraph"),
            "model": args.model, "dataset_sha256": hashlib.sha256(OPKC.read_bytes()).hexdigest(),
            "cutoff": args.cutoff, "max_papers": args.max_papers, "request_limit": args.request_limit,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "domain_sha256": hashlib.sha256((ROOT / "domains/opkc.toml").read_bytes()).hexdigest()}


def save(folder, results, args):
    folder.mkdir(parents=True, exist_ok=True)
    data = {"provenance": provenance(args), "results": results}
    (folder / "results.json").write_text(json.dumps(data, indent=2, default=str) + "\n")
    summary = "# " + args.experiment + "\n\n```json\n" + json.dumps(data, indent=2, default=str) + "\n```\n"
    (folder / "summary.md").write_text(summary)
    print(f"Results: {folder / 'results.json'}")
    return data


def dependencies(args, folder, kb=None, with_data=False):
    if kb is None:
        kb = folder / "empty_kb.csv"
        kb.parent.mkdir(parents=True, exist_ok=True)
        kb.write_text("study_id,doi,title,cohort,status\n")
    deps = make_deps(ROOT / "domains/opkc.toml", folder / "inbox", kb_index=kb,
                     cache_dir=args.cache_dir, offline=args.offline, verbose=not args.quiet)
    # No full OPKC index, curator labels or prior inbox/status is visible to this run.
    deps.domain.max_papers = args.max_papers
    deps.domain.max_model_requests = args.request_limit
    deps.with_data = with_data
    return deps


def execute(prompt, deps, args, folder):
    model = make_model(args.model)
    start = time.monotonic()
    result, error = None, None
    try:
        result = run_agent(prompt, deps, model)
    except Exception as exc:
        error = {"error": type(exc).__name__, "message": str(exc)}
    usage = usage_summary(result, model, deps, time.monotonic() - start)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trace.json").write_text(json.dumps(deps.trace, indent=2, default=str) + "\n")
    (folder / "usage.json").write_text(json.dumps(usage, indent=2) + "\n")
    (folder / "prompt.txt").write_text(prompt)
    return result.output.model_dump() if result else None, usage, error


def conversion(args, folder):
    deps = dependencies(args, folder)
    pdf_deps = dependencies(args, folder / "pdf")
    results = []
    for row in load_opkc()[:args.limit or None]:
        item = {"doi": row["doi"], "label": row["label"]}
        try:
            rep = retrieve.retrieve(deps, row["doi"])
            item.update(rep)
            item["failure_category"] = (None if rep["delivered"] else
                "no_open_route" if not rep["routes_available"] else "conversion_or_contract_failure")
            if rep.get("route", "").startswith("jats") and "pdf" in rep["routes_available"]:
                try:
                    item["pdf_comparison"] = retrieve.retrieve(pdf_deps, row["doi"], route="pdf")
                except Exception as exc:
                    item["pdf_comparison"] = {"delivered": False, "error": str(exc)}
        except Exception as exc:
            item.update(delivered=False, failure_category="fetch_or_conversion_error", error=str(exc))
        results.append(item)
        print(row["doi"], "delivered" if item["delivered"] else item["failure_category"], flush=True)
    available = [r for r in results if r.get("routes_available")]
    return {"papers": results, "total": len(results), "delivered": sum(r["delivered"] for r in results),
            "with_routes": len(available),
            "coverage_given_routes": sum(r["delivered"] for r in available) / len(available) if available else None,
            "note": "Full-text fidelity and contract compliance are not scientific correctness guarantees."}


def rediscovery(args, folder):
    kb, targets, missing = split_corpus(load_opkc(), args.cutoff)
    kb_path = folder / "kb_index.csv"
    folder.mkdir(parents=True, exist_ok=True)
    with kb_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["study_id", "doi", "title", "cohort", "status", "date", "pathogen", "tags"])
        writer.writeheader()
        writer.writerows(kb)
    deps = dependencies(args, folder, kb_path)
    today = datetime.now(timezone.utc).date().isoformat()
    prompt = (f"Find in-scope studies published since {args.cutoff} through {today}, using Europe PMC "
              f"FIRST_PDATE:[{args.cutoff} TO {today}]. Survey broadly and chase citations from KB papers. "
              f"Retrieve up to {args.max_papers} promising new papers.")
    report, usage, error = execute(prompt, deps, args, folder)
    delivered = {r["doi"] for r in deps.delivered_records}
    attempted = {sources.normalize_doi(s["args"]["doi"]) for s in deps.trace if s["tool"] == "retrieve_paper"}
    baseline = set()
    for query in deps.domain.seed_queries:
        try:
            baseline.update(r["doi"] for r in sources.epmc_search(deps.http,
                f"({query}) AND FIRST_PDATE:[{args.cutoff} TO {today}]", 40) if r.get("doi"))
        except Exception as exc:
            error = {"baseline_error": str(exc), "agent_error": error}
            break
    return {"kb_size": len(kb), "targets": [r["doi"] for r in targets],
            "missing_dates": [r["doi"] for r in missing],
            "metrics": discovery_metrics(targets, deps.seen, deps.abstract_reads, attempted, delivered),
            "fixed_query_baseline": {"queries": len(deps.domain.seed_queries), "max_hits_per_query": 40,
                "targets_seen": len(baseline & {r["doi"] for r in targets})},
            "report": report, "usage": usage, "error": error}


VERSION_CASES = [('10.1101/2020.03.09.20032896', '10.1038/s41591-020-0877-5', 'Kujawski 2020: medRxiv preprint, later Nature Medicine under a different title; no server records the link'), ('10.1101/2020.03.06.20031856', '10.1016/j.micinf.2020.05.008', 'Liu 2020: medRxiv serology preprint; medRxiv records its Microbes and Infection version'), ('10.1101/2022.02.10.479935', '10.1126/scitranslmed.abo5019', 'Waickman 2022: bioRxiv preprint whose Sci Transl Med version OPKC has already digested; expected: link it and skip as version_of_known'), ('10.1101/2025.02.01.636082', None, 'Eales 2025: OPKC marks it DAI because its data come from three Nature papers; those are different studies, not versions of it')]


def versions(args, folder):
    results = []
    rows = load_opkc()
    for i, (preprint, expected, note) in enumerate(VERSION_CASES[:args.limit or None]):
        case_dir = folder / str(i)
        # Known titles/DOIs are available, but curator labels are not.
        kb, _, _ = split_corpus([r for r in rows if r["doi"] != preprint], "9999-12-31")
        kb_path = case_dir / "kb.csv"
        case_dir.mkdir(parents=True, exist_ok=True)
        with kb_path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(kb[0]))
            writer.writeheader()
            writer.writerows(kb)
        deps = dependencies(args, case_dir, kb_path)
        deps.single_paper = True
        report, usage, error = execute(f"Handle the preprint {preprint}. Find other versions, "
            "check whether any are known, and retrieve the appropriate new version if justified.", deps, args, case_dir)
        links = {sources.normalize_doi(r["published_doi"]) for r in (report or {}).get("version_links", [])
                 if sources.normalize_doi(r["preprint_doi"]) == preprint}
        correct = report is not None and (links == {expected} if expected else not links)
        known_version = expected and any(r["doi"] == expected for r in kb)
        if known_version:
            correct = correct and not any(r["doi"] in (expected, preprint) for r in deps.delivered_records)
            correct = correct and any(r["reason"] == "version_of_known" for r in (report or {}).get("skipped", []))
        results.append({"doi": preprint, "expected": expected, "linked": sorted(links), "correct": bool(correct),
                        "known_version_skip_required": bool(known_version), "report": report, "note": note,
                        "usage": usage, "error": error})
    return results


def datasets(args, folder):
    manifest = json.loads(Path(args.manifest).read_text())
    results = []
    for i, case in enumerate(manifest["cases"][:args.limit or None]):
        case_dir = folder / str(i)
        deps = dependencies(args, case_dir, with_data=True)
        deps.single_paper = True
        report, usage, error = execute(f"Retrieve the paper {case['doi']}, then follow its data availability "
            "and supplementary links to discover and download relevant original empirical data files. "
            "Explain inaccessible data or ambiguous relevance; do not execute repository code.", deps, args, case_dir)
        discovered = {u for links in deps.data_sources.values() for u in links}
        candidates = [c for items in deps.data_candidates.values() for c in items.values()]
        downloaded = [d for f in deps.inbox.glob("*/datasets.json") for d in json.loads(f.read_text())["datasets"]]
        checks = []
        for expected in case["artifacts"]:
            candidates_for_reference = [d for d in downloaded if d["filename"] == expected["filename"]
                or ("archive_member_suffix" in expected and d["filename"].endswith(".zip"))]
            check = {"matched": False, "reason": "not_downloaded"}
            present = False
            for artifact in candidates_for_reference:
                candidate_check = compare_artifact(deps.inbox / artifact["file"], expected, args.opkc_root)
                if candidate_check["reason"] != "archive_member_missing_or_ambiguous":
                    present, check = True, candidate_check
                if candidate_check["matched"] is True:
                    break
            checks.append({"filename": expected["filename"], "downloaded": present, **check})
        results.append({"doi": case["doi"], "reference_status": case["reference_status"],
            "repository_found": any(u.rstrip("/") == case["expected_repository"].rstrip("/")
                or u.startswith(case["expected_repository"].rstrip("/") + "/") for u in discovered),
            "candidate_count": len(candidates), "downloaded_files": len(downloaded), "artifacts": checks,
            "report": report, "usage": usage, "error": error})
    verified = [r for r in results if r["reference_status"] == "verified"]
    return {"manifest_sha256": hashlib.sha256(Path(args.manifest).read_bytes()).hexdigest(),
            "reference_opkc_commit": manifest["opkc_commit"], "cases": results,
            "verified_cases": len(verified), "provisional_cases": len(results) - len(verified),
            "verified_repository_recall": sum(r["repository_found"] for r in verified) / len(verified) if verified else None,
            "verified_file_retrieval_recall": _artifact_rate(verified, "downloaded"),
            "verified_content_match_rate": _artifact_rate(verified, "matched"),
            "note": "Provisional references are shown but excluded from validated benchmark rates."}


def _artifact_rate(results, field):
    checks = [c for r in results for c in r["artifacts"]]
    return sum(c[field] is True for c in checks) / len(checks) if checks else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("experiment", choices=["conversion", "rediscovery", "versions", "datasets", "report"])
    ap.add_argument("--model", default="ollama:qwen3:8b")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--cutoff", default="2024-01-01")
    ap.add_argument("--max-papers", type=int, default=8)
    ap.add_argument("--request-limit", type=int, default=40)
    ap.add_argument("--cache-dir", default=str(ROOT / ".cache/http"))
    ap.add_argument("--manifest", default=str(ROOT / "fixtures/opkc/data_manifest.json"))
    ap.add_argument("--opkc-root", type=Path)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    if args.max_papers < 1 or args.request_limit < 1 or (args.limit is not None and args.limit < 1):
        ap.error("budgets and limit must be positive")
    if args.experiment == "report":
        files = sorted(OUT.glob("*/results.json"))
        output = "# LangGraph OPKC runs\n\n" + "\n".join(f"- [{f.parent.name}]({f.relative_to(ROOT).as_posix()})" for f in files)
        (ROOT / "LANGGRAPH_RESULTS.md").write_text(output + "\n")
        print(output)
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = OUT / f"{args.experiment}_{stamp}{args.tag}"
    result = globals()[args.experiment](args, folder)
    save(folder, result, args)


if __name__ == "__main__":
    main()
