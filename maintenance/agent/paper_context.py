"""Per-run access to the paper under review and its screening record, for the
paper-reading tools.

The LangChain tools are bound once at import, so they cannot take the record as an
argument. The graph sets the current paper here at the start of each run; the tools
read it. One run at a time (the agent is sequential), like the KB tools' reliance on
the KB path in the environment.
"""
from threading import local

_ctx = local()


def set_paper(paper_text: str, record: dict | None):
    _ctx.paper_text = paper_text or ""
    _ctx.record = record or {}


def clear():
    _ctx.paper_text = ""
    _ctx.record = {}


def paper_text() -> str:
    return getattr(_ctx, "paper_text", "")


def record() -> dict:
    return getattr(_ctx, "record", {})
