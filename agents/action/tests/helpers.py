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


def repoint_p4(root, row):
    """The peer's p4 is matched to a synthetic study that is not in the real KB.
    Re-point the (private copy of the) record at a real study so a revise has real rows to hit."""
    path = Path(root) / "outputs" / "p4.json"
    rec = json.loads(path.read_text())
    rec["kb_match"].update(study_id=row["StudyID"], doi=row["DOI"], cohort=None,
                           title=f"{row['StudyID']} (a real KB study)")
    path.write_text(json.dumps(rec))
    return rec
