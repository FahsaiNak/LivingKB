"""Empty-KB test mode: what the agent recommends from the schema and screening output alone.

The KB has the real OPKC columns and zero rows. The agent gets only
  - the OPKC schema, and
  - the screening output for one paper (label, facts, evidence, verified data source).
It gets no KB search, no corpus lookup, and no full paper text: the "paper text" is rebuilt
from the quotes the screener cited. Nothing here imports langgraph; the graph is in
maintain_graph_empty_kb.py and the CLI in run_empty_kb.py.

Besides the helpers that set the test up, this module holds a model-independent check
(schema_coverage / expected_actions): from the schema's essential fields and the screening
record's necessary_fields, which action an empty KB can support. A recommendation is compared
against it in the report.
"""
import csv
from pathlib import Path

from agent import intake, settings
from agent.columns import CSV_ONLY, SCHEMA_TO_CSV, load_schema

# Screening's necessary_fields uses CSV-style names; the schema's patient id maps to GlobalIndivID,
# which the screener calls IndivID.
_SCREENING_NAME = {"GlobalIndivID": "IndivID"}
# necessary_fields statuses that mean the screener can supply the field.
COVERED = {"present", "derivable", "assignable"}


# ------------------------------------------------------------ the empty KB
def kb_header(real_kb=None) -> list:
    """Column order of the real OPKC CSV; rebuilt from the schema mapping when it is not there."""
    path = Path(real_kb) if real_kb else settings.kb_path()
    if path.exists():
        with path.open(newline="", encoding="utf-8-sig") as f:
            header = next(csv.reader(f), [])
        if header:
            return header
    columns = [c for cols in SCHEMA_TO_CSV.values() for c in cols]
    return columns + [c for c in CSV_ONLY if c not in columns]


def make_empty_kb(dest, header=None) -> Path:
    """Write a header-only OPKC CSV (zero data rows) to `dest`."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerow(header or kb_header())
    return dest


def prepare_workspace(work_dir, real_kb=None, keep_existing=False) -> dict:
    """Create an empty KB under work_dir and return the environment that points the agent at it.
    OPKC_CORPUS_DIR is an empty folder, so the retrieval/screening corpus knows nothing.
    The real KB is only read for its header, never written. An existing work KB is replaced by an
    empty one unless keep_existing is set (the demo's second run builds on the first run's KB)."""
    work = Path(work_dir).resolve()
    kb = work / "kb" / "opkc.csv"
    if not (keep_existing and kb.exists()):
        make_empty_kb(kb, kb_header(real_kb))
    corpus = work / "no_corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    return {
        "OPKC_KB_PATH": str(kb),
        "OPKC_CORPUS_DIR": str(corpus),
        "KB_CHECKPOINT_DB": str(work / "checkpoints.sqlite"),
        "KB_PROPOSALS_DIR": str(work / "proposals"),
    }


def kb_row_count(path) -> int:
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        return max(sum(1 for _ in csv.reader(f)) - 1, 0)


# ------------------------------------------------------------ screening-only input
def screening_only_intake(screening_dir, key, allow_demo=False):
    """Load one screened paper, but replace its text with what the screening record cites.
    load_intake still runs its safety checks (ready label, supported schema, hash check), but
    the agent never sees the paper itself."""
    item = intake.load_intake(screening_dir, key, allow_demo)
    item.paper_text = intake.synthesize_paper_text(item.record)
    return item


# ------------------------------------------------------------ what the schema + screening allow
def schema_coverage(record, schema=None) -> dict:
    """For each essential schema field, the screener's status for it.
    {'essential': {field: status}, 'missing': [fields not present/derivable/assignable],
     'not_assessed': [encouraged/accepted fields: screening does not assess them]}"""
    schema = schema or load_schema()
    necessary = record.get("necessary_fields") or {}
    essential, not_assessed = {}, []
    for field, spec in schema.get("fields", {}).items():
        if spec.get("tier") != "essential":
            not_assessed.append(field)
            continue
        column = SCHEMA_TO_CSV.get(field, [field])[0]
        essential[field] = necessary.get(_SCREENING_NAME.get(column, column), "not_reported")
    return {"essential": essential,
            "missing": [f for f, s in essential.items() if s not in COVERED],
            "not_assessed": not_assessed}


def expected_actions(coverage) -> list:
    """Actions an empty KB can support. revise and retire need existing rows, so never appear.
    A recruit needs every essential field; without them the choice is schema_gap or no_action."""
    return ["schema_gap", "no_action"] if coverage["missing"] else ["recruit"]


# ------------------------------------------------------------ the report row for one paper
def summarize(key, record, result, schema=None) -> dict:
    """One report row from a finished (or paused-at-review) graph result."""
    schema = schema or load_schema()
    coverage = schema_coverage(record, schema)
    expected = expected_actions(coverage)
    proposal = result.get("proposal")
    validation = result.get("validation")
    failed = result.get("status") == "failed"
    row = {
        "key": key,
        "doi": (record.get("paper") or {}).get("doi"),
        "label": (record.get("label") or {}).get("status"),
        "kb_match": record.get("kb_match"),
        "outcome": "failed" if failed or proposal is None else "recommended",
        "action": proposal.action if proposal else None,
        "confidence": proposal.confidence if proposal else None,
        "reasoning": proposal.reasoning_summary if proposal else None,
        "changed_fields": [c.field for c in proposal.changes] if proposal else [],
        "unresolved_questions": list(proposal.unresolved_questions) if proposal else [],
        "warnings": list(validation.warnings) if validation else [],
        "failure": list(result.get("failure") or []),
        "schema_coverage": coverage["essential"],
        "schema_missing": coverage["missing"],
        "expected_actions": expected,
    }
    row["matches_expected"] = row["outcome"] == "recommended" and row["action"] in expected
    return row


# ------------------------------------------------------------ prompts
EMPTY_KB_SYSTEM_PROMPT = """
You are an AI agent that recommends changes to a knowledge base built on the
Open Pathogen Kinetics Commons (OPKC) data standard.

==========================================================
THIS IS A TEST RUN WITH AN EMPTY KNOWLEDGE BASE
==========================================================
The KB has the OPKC columns and zero rows. You have exactly two sources:
  1. the OPKC schema (tool get_opkc_schema), and
  2. the upstream screening output for ONE paper: its label, facts, verified
     evidence and verified data source (tools get_field_evidence and
     get_verified_data_source, and the SCREENING RESULT in the prompt).
You cannot search the KB, read the full paper, or look anything up elsewhere.
The "paper text" you are given is only the quotes the screener cited.
Do not use any knowledge about this paper beyond those sources.

==========================================================
ACTIONS
==========================================================
RECRUIT
The screening output shows new individual-level data, and the schema's
essential fields can all be filled from it. This is the only action that can
add data to an empty KB.

REVISE / RETIRE
Impossible here: there are no rows to target. Do not propose them. They are
rejected because the target row does not exist.

NO_ACTION
Nothing should be added: for example the screening output gives no usable data.

SCHEMA_GAP
The paper has useful information that the OPKC schema cannot represent, or an
essential field is missing from the screening output. Say which one.

==========================================================
HOW TO DECIDE
==========================================================
1. Call get_opkc_schema. Note the essential fields and the csv_columns to use.
2. Call get_field_evidence and get_verified_data_source.
3. Compare the screening record's necessary_fields with the essential fields.
   If any essential field is "missing", you cannot recruit: use schema_gap or
   no_action and name the missing field in unresolved_questions.
4. Otherwise recruit. List each essential column with a real example value taken
   from the screening evidence or the verified data source preview. Add
   encouraged or accepted columns only when the screening output supports them.
5. Label DE: new data, expect recruit.
   Label DAI: the screener says the paper is already in the KB (kb_match). This
   KB is empty, so that cannot hold here. Do not rely on kb_match, state the
   discrepancy in unresolved_questions, and decide as for DE.

==========================================================
EVIDENCE
==========================================================
Evidence is a SEPARATE list of items. Each item has its own "evidence_id" that
YOU choose (e1, e2, ...) plus EITHER:
  - "quote": one exact sentence copied from the text you were given, OR
  - "tool_call_id": the id of an upstream tool call (e.g. "locator-0-2")
    listed in the screening context.
Each change's "evidence_ids" must list evidence_id values from that list. Never
put a tool_call_id directly in a change's evidence_ids. Copy quotes character
for character. If you cannot find an exact sentence, cite a tool_call_id.
Never invent evidence. Never propose a value that only appears in a paper's
data repository unless an upstream tool result shows it.

A new_value is the CELL VALUE for one column, not a sentence: "SARS-CoV-2",
a number of days, a participant id. Put explanations in Evidence, never in
new_value. If you cannot find a short, column-appropriate value, leave that
change out.

Be conservative. If the evidence is ambiguous, do not guess: use schema_gap or
no_action and explain the open question. Do not directly modify the CSV. Return a
structured KBChangeProposal.
"""

EMPTY_KB_NOTE = """
==========================================================
TEST MODE: EMPTY KB, SCREENING OUTPUT ONLY
==========================================================
The KB has no rows and no corpus reference is available. The text above is
rebuilt from the quotes in the screening record, not the full paper. Use only
the OPKC schema and the screening result below.
"""
