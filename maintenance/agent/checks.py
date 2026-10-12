"""Deterministic checks on a KBChangeProposal (no LLM involved).

validate() returns (errors, warnings).
 - errors   -> the agent is sent back to fix them
 - warnings -> shown to the verifier and the human reviewer; the agent
               cannot fix them (e.g. the KB disagrees with the screener)

The evidence rule mirrors the screening stage: every Evidence item must be
an exact quote from the paper or a valid upstream tool call id.
Field and target names may be schema names ("Time") or CSV names ("TimeDays");
they are resolved against the real KB columns first (agent.columns).
"""
import json
import re

from agent import settings
from agent.columns import (NUMERIC_COLUMNS, essential_columns, is_number, load_schema,
                           normalize_proposal, values_equal)
from agent.database import count_duplicates, kb_columns, select

_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                         "\u2013": "-", "\u2014": "-", "\u00a0": " "})

MAX_ROWS_WARN = 100


def normalize(s):
    s = s.translate(_QUOTES).replace("**", "").casefold()
    return re.sub(r"\s+", " ", s).strip()


def quote_in_paper(quote, paper_text):
    """Same test the screener uses: verbatim after whitespace/quote normalisation."""
    q = normalize(quote).rstrip(".")
    return len(q) >= 12 and q in normalize(paper_text)


def valid_tool_ids(record):
    """Upstream tool calls that exist and did not error."""
    ids = set()
    for e in (record or {}).get("tool_log", []):
        res = e.get("result")
        if not (isinstance(res, dict) and "error" in res):
            ids.add(e["id"])
    return ids


def validate(proposal, paper_text, record=None):
    errors, warnings = [], []
    columns = kb_columns()
    proposal, problems = normalize_proposal(proposal, columns)
    errors += problems
    evidence = {e.evidence_id: e for e in proposal.evidence}
    tool_ids = valid_tool_ids(record)

    # ---- every evidence item must be verifiable
    for ev in evidence.values():
        ok_quote = bool(ev.quote) and quote_in_paper(ev.quote, paper_text)
        ok_tool = bool(ev.tool_call_id) and ev.tool_call_id in tool_ids
        if not (ok_quote or ok_tool):
            errors.append(
                f"Evidence {ev.evidence_id} is not verifiable: give 'quote' as an exact "
                f"sentence copied from the paper, or 'tool_call_id' of an upstream tool call.")

    # ---- changes need evidence
    editing = proposal.action in ("recruit", "revise")
    if editing and not proposal.changes:
        errors.append(f"{proposal.action.upper()} requires at least one change.")
    for c in proposal.changes:
        if editing and not c.evidence_ids:
            errors.append(f"Change to {c.field} has no evidence_ids.")
        for eid in c.evidence_ids:
            if eid not in evidence:
                errors.append(f"Change to {c.field} references missing evidence {eid}.")
        if c.field in NUMERIC_COLUMNS and c.new_value not in (None, "") and not is_number(c.new_value):
            warnings.append(f"{c.field} is a number in the schema, but the new value is {c.new_value!r}.")
    if proposal.action == "retire" and not proposal.evidence:
        errors.append("RETIRE requires evidence.")

    # ---- a recruit should describe the essential fields rows need
    if proposal.action == "recruit":
        try:
            needed = essential_columns(load_schema(), columns)
        except (FileNotFoundError, ValueError, json.JSONDecodeError):
            needed = []
        missing = [c for c in needed if c not in {ch.field for ch in proposal.changes}]
        if missing:
            warnings.append("RECRUIT does not set essential column(s): " + ", ".join(missing)
                            + ". Rows cannot be added without them.")

    # ---- targets: must exist, be reasonably narrow, and old values must match the live KB
    if proposal.action in ("revise", "retire"):
        limit = settings.max_rows_per_target()
        if not proposal.target_rows:
            errors.append(f"{proposal.action.upper()} requires target_rows.")
        for t in proposal.target_rows:
            try:
                total, rows = select(t.match, limit=limit + 1)
            except ValueError as e:
                errors.append(f"Target {t.match}: {e}")
                continue
            if total == 0:
                errors.append(f"Target row {t.match} does not exist in the KB.")
                continue
            if total > limit:
                errors.append(f"Target {t.match} selects {total} rows (limit {limit}). "
                              f"Narrow it with more identifying columns.")
                continue
            if total > MAX_ROWS_WARN:
                warnings.append(f"Target {t.match} selects {total} rows; check this is intended.")
            if proposal.action == "revise":
                for c in proposal.changes:
                    if c.field not in rows[0]:
                        continue                      # already reported as an unknown column
                    numeric = c.field in NUMERIC_COLUMNS
                    bad = next((r[c.field] for r in rows if not values_equal(r[c.field], c.old_value, numeric)), None)
                    if bad is not None:
                        expected = "" if c.old_value is None else str(c.old_value)
                        errors.append(f"Change to {c.field}: old_value {expected!r} does not "
                                      f"match the KB value {bad!r}.")

    # ---- cross-checks against the screener (warnings only)
    if proposal.action == "recruit" and (proposal.source_doi or proposal.study_id):
        n = count_duplicates(doi=proposal.source_doi, study_id=proposal.study_id)
        if n:
            warnings.append(f"RECRUIT, but the KB already has {n} row(s) for this "
                            f"DOI/StudyID. Check for duplicates.")
    if record:
        label = record["label"]["status"]
        if label == "DE" and proposal.action in ("revise", "retire"):
            warnings.append(f"Screening label is DE (new data) but action is {proposal.action}.")
        if label == "DAI" and proposal.action == "recruit":
            warnings.append("Screening label is DAI (already in KB) but action is recruit.")
        if label == "DE" and proposal.action == "no_action":
            warnings.append("Screening label is DE (new data) but action is no_action.")
        match = record.get("kb_match")
        if match and match.get("study_id") and "StudyID" in columns:
            if select({"StudyID": match["study_id"]}, limit=0)[0] == 0:
                warnings.append(f"Screening matched KB study {match['study_id']}, but the OPKC CSV has "
                                f"no rows for it. The screener's KB index and the OPKC CSV disagree.")

    return list(dict.fromkeys(errors)), warnings
