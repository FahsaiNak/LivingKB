"""Small readers shared by the hand-off and graph-flow tests."""
import json
from pathlib import Path

from agent import intake

PIDS = ["p1", "p2", "p3", "p4", "p5"]


def papers(root):
    return json.loads((Path(root) / "fixtures" / "papers.json").read_text())


def doi(root, pid):
    return papers(root)[pid]["doi"]


def record(root, pid):
    return json.loads((Path(root) / "outputs" / f"{pid}.json").read_text())


def index(root):
    return json.loads((Path(root) / "outputs" / "paper_status_index.json").read_text())


def paper_text(root, pid):
    return intake._paper_text(root, pid)


def quotes(rec):
    """Every exact paper quote the screener cited, in fact order."""
    return [e["quote"] for f in rec["facts"].values() for e in f["evidence"] if e.get("quote")]


def tool_ids(rec, fact):
    return [e["tool_call_id"] for e in rec["facts"][fact]["evidence"] if e.get("tool_call_id")]
