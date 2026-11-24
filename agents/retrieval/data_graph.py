"""Data-first LangGraph: deterministic public-source traversal and artifact acquisition."""
import json
from typing import TypedDict

import httpx
from langgraph.graph import StateGraph, START, END

from core import datasets
from core.acquisition import prepare_paper, prioritize_paper_links, find_related_deposits
from core.archives import unpack_data_files
from pathlib import Path
from core.http import check_public_url
from core.data_links import download_filename


class AcquisitionState(TypedDict):
    doi: str
    paper_id: str
    screening_handoff_ready: bool
    queue: list
    inspected: list
    source_errors: list
    candidates: list
    attempted_files: list
    artifacts: list
    resource_limited: bool
    report: dict


def build_acquisition_graph(deps,write_report=True):
    def prepare(state):
        pid, ready = prepare_paper(deps, state.get("doi"), state.get("paper_id"))
        prioritize_paper_links(deps, pid)
        return {"paper_id": pid, "screening_handoff_ready": ready, "inspected": [],
                "source_errors": [], "attempted_files": [], "artifacts": [], "resource_limited": False}

    def discover(state):
        meta = datasets._paper(deps, state['paper_id'])
        errors = list(state['source_errors'])
        try:
            related = find_related_deposits(deps, meta['doi'])
            meta['data_source_urls'] = list(dict.fromkeys(meta.get('data_source_urls', []) + related))
            deps.acquisition_papers[state['paper_id']] = meta
        except (ValueError, OSError, httpx.HTTPError) as exc:
            errors.append({'stage':'metadata_lookup', 'url':'https://api.datacite.org', 'error':str(exc)})
        meta['data_source_urls'] = list(dict.fromkeys(meta.get('data_source_urls', []) + ([meta['publisher_url']] if meta.get('publisher_url') else []) + [f"https://doi.org/{meta['doi']}"]))
        deps.acquisition_papers[state['paper_id']] = meta
        result = datasets.discover_data_sources(deps, state["paper_id"])
        direct = set(deps.data_candidates.get(state["paper_id"], {}))
        return {"queue": [u for u in result["sources"] if u not in direct], "source_errors": errors}

    def inspect(state):
        queue = list(state["queue"])
        url = queue.pop(0)
        inspected = [*state["inspected"], url]
        errors = list(state["source_errors"])
        limited = state["resource_limited"]
        try:
            result = datasets.discover_data_sources(deps, state["paper_id"], url)
            errors.extend(result.get("source_errors", []))
            limited |= result.get("truncated", False)
            for related in result.get("related_sources", []):
                if related in deps.data_candidates.get(state["paper_id"], {}):
                    continue
                if related not in inspected and related not in queue:
                    queue.append(related)
        except (ValueError, OSError, httpx.HTTPError) as exc:
            errors.append({"stage": "inspect", "url": url, "error": str(exc)})
        return {"queue": queue, "inspected": inspected, "source_errors": errors, "resource_limited": limited}

    def after_inspection(state):
        if not state["queue"]:
            return "download"
        if len(state["inspected"]) >= getattr(deps.domain, "max_data_sources", 64):
            return "download"
        return "inspect"

    def download(state):
        attempted, artifacts, errors = list(state["attempted_files"]), list(state["artifacts"]), list(state["source_errors"])
        queue = list(state["queue"])
        candidates = list(deps.data_candidates.get(state["paper_id"], {}).values())
        limited = state["resource_limited"]
        for candidate in candidates:
            url = candidate["url"]
            if url in attempted:
                continue
            attempted.append(url)
            try:
                result = datasets.retrieve_dataset(deps, state["paper_id"], url)
                artifacts.append(result)
                if result["filename"].lower().endswith((".zip", ".gz", ".bz2")):
                    destination = deps.inbox / state["paper_id"] / "data" / (Path(result["file"]).name + "_members")
                    expanded = unpack_data_files(deps.inbox / result["file"], destination, url,
                        max_bytes=getattr(deps.domain, "max_archive_bytes", 500_000_000),
                        original_filename=result["filename"])
                    for related in expanded.get('related_sources', []):
                        try:
                            check_public_url(related, resolve=False)
                        except ValueError:
                            continue
                        deps.data_sources[state['paper_id']].add(related)
                        direct = datasets._candidate(deps, state['paper_id'], related,
                            download_filename(related), url)
                        if direct:
                            continue
                        if related not in state['inspected'] and related not in queue:
                            queue.append(related)
                    for item in expanded["artifacts"]:
                        item["file"] = (destination / item["file"]).relative_to(deps.inbox).as_posix()
                        item["source_url"] = url
                        artifacts.append(item)
                    for warning in expanded["warnings"]:
                        errors.append({"stage":"archive", "url":url, "error":warning})
                        limited |= "budget" in warning
            except (ValueError, OSError, httpx.HTTPError) as exc:
                errors.append({"stage": "download", "url": url, "error": str(exc)})
                if "budget" in str(exc):
                    limited = True
        return {"attempted_files": attempted, "artifacts": artifacts,
                "source_errors": errors, "resource_limited": limited, "queue": queue}

    def finish(state):
        from core.human_data import human_artifacts
        # Files a person supplied after the publisher blocked download (uploads/data requests).
        known = {a.get("file") for a in state["artifacts"]}
        state = {**state, "artifacts": state["artifacts"] + [a for a in human_artifacts(deps.inbox, state["paper_id"])
                                                            if a["file"] not in known]}
        remaining = state["queue"]
        limited = state["resource_limited"] or bool(remaining)
        data_files = [a for a in state["artifacts"] if a.get("data_candidate", True)]
        status = ("resource_limited" if limited else "partial" if state["source_errors"] else
                  "acquired" if data_files else "no_data_files_found")
        meta = datasets._paper(deps, state["paper_id"])
        report = {"paper_id": state["paper_id"], "doi": meta["doi"], "status": status,
            "screening_handoff_ready": state["screening_handoff_ready"],
            "source_traversal_complete": not limited, "inspected_sources": state["inspected"],
            "remaining_sources": remaining, "source_errors": state["source_errors"],
            "data_files_downloaded": len(data_files), "source_artifacts_downloaded": len(state["artifacts"]),
            "artifacts": state["artifacts"], "empirical_eligibility_verified": False}
        if write_report:
            path = deps.inbox / state["paper_id"] / "acquisition.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2) + "\n")
        return {"report": report}

    graph = StateGraph(AcquisitionState)
    graph.add_node("prepare_paper", prepare)
    graph.add_node("discover_sources", discover)
    graph.add_node("inspect_source", inspect)
    graph.add_node("download_files", download)
    graph.add_node("finalize_acquisition", finish)
    graph.add_edge(START, "prepare_paper")
    graph.add_edge("prepare_paper", "discover_sources")
    routes = {"inspect": "inspect_source", "download": "download_files", "finish": "finalize_acquisition"}
    graph.add_conditional_edges("discover_sources", after_inspection, routes)
    graph.add_conditional_edges("inspect_source", after_inspection, routes)
    graph.add_conditional_edges("download_files", lambda state:
        "download" if any(u not in state['attempted_files'] for u in deps.data_candidates.get(state['paper_id'], {})) else
        "inspect" if state['queue'] and len(state['inspected']) < getattr(deps.domain, 'max_data_sources', 64) else "finish", routes)
    graph.add_edge("finalize_acquisition", END)
    return graph.compile()


def run_acquisition(deps, doi=None, paper_id=None,write_report=True):
    graph = build_acquisition_graph(deps,write_report=write_report)
    return graph.invoke({"doi": doi, "paper_id": paper_id},
        config={"recursion_limit": getattr(deps.domain, "max_data_sources", 64) * 2 + 10})["report"]
