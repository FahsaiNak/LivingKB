"""Explicit LangGraph orchestration: model -> serial tools -> model -> validated report."""
import json
import time
import xml.etree.ElementTree as ET
from typing import Annotated, TypedDict

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from pydantic import ValidationError

from core.sources import normalize_doi


class RetrievalState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    model_calls: int
    tool_errors: int
    report_errors: int
    structured_response: object


def build_graph(deps, model, tools, instructions):
    from agent import RetrievalReport

    report_tool = StructuredTool.from_function(name="RetrievalReport",
        description="Finish retrieval with the typed report, using only actual tool results.",
        func=lambda **kwargs: kwargs, args_schema=RetrievalReport)
    bound_model = model.bind_tools([*tools, report_tool])
    by_name = {t.name: t for t in tools}
    instructions += "\nWhen finished, call RetrievalReport alone with your final report."

    def call_model(state):
        calls = state.get("model_calls", 0)
        if calls >= deps.domain.max_model_requests:
            raise RuntimeError(f"model request limit reached ({calls})")
        deps.model_attempts += 1
        response = bound_model.invoke([SystemMessage(content=instructions), *state["messages"]])
        if not isinstance(response, AIMessage):
            raise TypeError("model must return an AIMessage")
        deps.model_messages.append(response)
        return {"messages": [response], "model_calls": calls + 1}

    def choose_next(state):
        msg = state["messages"][-1]
        if msg.invalid_tool_calls or any(c["name"] != "RetrievalReport" for c in msg.tool_calls):
            return "tools"
        return "validate_report"

    def call_tools(state):
        msg = state["messages"][-1]
        responses, errors = [], state.get("tool_errors", 0)
        # Explicit serial execution, including batches generated in the same model response.
        for call in [*msg.tool_calls, *msg.invalid_tool_calls]:
            name, args = call["name"], call["args"]
            if name == "RetrievalReport":
                responses.append(ToolMessage(content="Report deferred: read pending tool results, then submit it alone.",
                                             name=name, tool_call_id=call["id"]))
                continue
            before, started = len(deps.trace), time.monotonic()
            status = "success"
            try:
                if name not in by_name:
                    raise ValueError(f"unknown tool {name}")
                if not isinstance(args, dict):
                    raise ValueError("tool arguments must be a JSON object")
                by_name[name].args_schema.model_validate(args)
            except (ValidationError, ValueError) as exc:
                errors += 1
                status, result = "error", {"error": type(exc).__name__, "message": str(exc)}
            else:
                try:
                    result = by_name[name].invoke(args)
                except (ValueError, OSError, httpx.HTTPError, ET.ParseError) as exc:
                    # Valid calls can fail because a source is down or an artifact is unusable.
                    # Return evidence to the model, without spending argument-repair retries.
                    status, result = "error", {"error": type(exc).__name__, "message": str(exc)}
            if len(deps.trace) == before:
                deps.trace.append({"tool": name, "args": args,
                                   "seconds": round(time.monotonic() - started, 2), "result": result})
            deps.trace[-1].update(tool_call_id=call["id"], status=status)
            responses.append(ToolMessage(content=json.dumps(result, default=str), name=name,
                                         tool_call_id=call["id"], status=status))
            if errors > 3:
                raise RuntimeError("tool validation failed after three recovery attempts")
        return {"messages": responses, "tool_errors": errors}

    def validate_report(state):
        msg = state["messages"][-1]
        calls = msg.tool_calls
        try:
            if calls:
                if len(calls) != 1:
                    raise ValueError("submit one RetrievalReport at a time")
                report = RetrievalReport.model_validate(calls[0]["args"])
            else:
                # Accept a complete JSON report from models that finish without a tool call.
                report = RetrievalReport.model_validate_json(msg.content)
            actual = {(r["doi"], r["paper_id"]) for r in deps.delivered_records}
            for item in report.delivered:
                if (normalize_doi(item.doi), item.paper_id) not in actual:
                    raise ValueError(f"not delivered by retrieve_paper: {item.doi}")
            if deps.with_data:
                for delivered in deps.delivered_records:
                    pid = delivered["paper_id"]
                    discovery = [s for s in deps.trace if s["tool"] == "discover_data_sources"
                                 and s["args"].get("paper_id") == pid and s.get("status") == "success"]
                    if not discovery:
                        raise ValueError(f"Inspect data links with discover_data_sources(paper_id={pid!r}) first")
                    linked_repositories = [u for u in deps.data_sources.get(pid, [])
                                           if "github.com/" in u or "zenodo.org/records/" in u]
                    inspection_attempted = any(s["tool"] == "discover_data_sources"
                        and s["args"].get("paper_id") == pid
                        and s["args"].get("url") in linked_repositories for s in deps.trace)
                    if linked_repositories and not inspection_attempted:
                        raise ValueError(f"Inspect a linked repository with discover_data_sources(paper_id={pid!r}, "
                                         f"url=...). Available links: {linked_repositories[:8]}")
            return {"structured_response": report}
        except (ValidationError, ValueError) as exc:
            errors = state.get("report_errors", 0) + 1
            if errors > 3:
                raise RuntimeError("structured report validation failed after three recovery attempts") from exc
            text = (f"Invalid report: {exc}. Call the RetrievalReport tool with valid arguments, or return "
                    'a JSON object such as {"summary":"what happened","delivered":[],"skipped":[],'
                    '"version_links":[],"questions_for_curator":[]}. Use actual tool results; no Markdown.')
            responses = ([ToolMessage(content=text, name=c["name"], tool_call_id=c["id"], status="error")
                          for c in calls] if calls else [HumanMessage(content=text)])
            return {"messages": responses, "report_errors": errors}

    graph = StateGraph(RetrievalState)
    graph.add_node("model", call_model)
    graph.add_node("tools", call_tools)
    graph.add_node("validate_report", validate_report)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", choose_next, {"tools": "tools", "validate_report": "validate_report"})
    graph.add_edge("tools", "model")
    graph.add_conditional_edges("validate_report",
        lambda state: "done" if state.get("structured_response") is not None else "retry",
        {"done": END, "retry": "model"})
    return graph.compile()
