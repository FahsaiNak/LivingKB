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

from agent import corpus, settings
from agent.columns import (NUMERIC_COLUMNS, _clone, essential_columns, is_number, load_schema,
                           normalize_proposal, values_equal)
from agent.database import count_duplicates, kb_columns, select
from agent.models import Evidence

_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                         "\u2013": "-", "\u2014": "-", "\u00a0": " "})

MAX_ROWS_WARN = 100

# Per-STUDY essentials this corpus expresses through the verified measurement data table
# (the assay's measurement method and its units), not through paper prose. The paper rarely
# states them as a clean, quotable cell value (e.g. AssayType "RT-qPCR", Units "Ct"), so the
# model cannot ground them with a verbatim paper quote and there is no upstream tool_call_id
# for them in necessary_evidence. When a verified tabular source is present, these are
# derivable from that table's column mapping, so they are not warned-as-missing in that case.
# recruit.build_plan remains the authoritative apply gate for all essentials.
DATA_SOURCE_BACKED = {"AssayType", "Units"}


def normalize(s):
    s = s.translate(_QUOTES).replace("**", "").casefold()
    return re.sub(r"\s+", " ", s).strip()


# A quote whose verbatim prefix of at least this many characters is in the paper
# counts as grounded. This handles paper text that the screener stored truncated
# (sentences cut mid-word, trailing spaces): the model quotes the whole sentence,
# whose beginning matches. The prefix must still be present verbatim, so a
# fabricated quote (no matching prefix) is still rejected.
MIN_QUOTE_CHARS = 12
MIN_PREFIX_CHARS = 40


def _norm_num(value, numeric):
    """Canonical form for de-duplicating current values: numbers compare by value."""
    if numeric and is_number(value):
        return float(value)
    return "" if value is None else str(value)


def quote_in_paper(quote, paper_text):
    """Grounded-quote check, like the screener's but tolerant of truncated source text.

    Passes when the normalised quote is a verbatim substring of the paper, or when a
    long verbatim prefix of it is. The second case covers paper text the screener
    stored truncated: the model quotes the whole sentence, whose beginning matches.
    A fabricated quote has no matching prefix, so it is still rejected."""
    paper = normalize(paper_text)
    q = normalize(quote).rstrip(".")
    if len(q) < MIN_QUOTE_CHARS:
        return False
    if q in paper:
        return True
    # The model quoted a fuller sentence than the stored (truncated) one: accept if a
    # long leading span of the quote is present verbatim (never below MIN_PREFIX_CHARS).
    if len(q) >= MIN_PREFIX_CHARS:
        cut = max(MIN_PREFIX_CHARS, len(q) * 3 // 4)
        return q[:cut] in paper
    return False



def valid_tool_ids(record):
    """Upstream tool calls that exist and did not error."""
    ids = set()
    for e in (record or {}).get("tool_log", []):
        res = e.get("result")
        if not (isinstance(res, dict) and "error" in res):
            ids.add(e["id"])
    return ids


def link_tool_evidence(proposal, record):
    """Repair the common LLM mistake of putting an upstream tool-call id directly in
    a change's evidence_ids (instead of an Evidence.evidence_id).

    For any evidence_id that is not an existing Evidence but IS a real upstream
    tool_call_id, synthesize an Evidence that cites that tool call. Integrity is
    preserved: a fabricated id matches nothing here and is still rejected downstream.
    Returns the proposal unchanged when there is nothing to repair.
    """
    tool_ids = valid_tool_ids(record)
    if not tool_ids:
        return proposal
    known = {e.evidence_id for e in proposal.evidence}
    # evidence ids referenced by changes that we cannot resolve but that name a real tool call
    to_add = {eid for c in proposal.changes for eid in c.evidence_ids
              if eid not in known and eid in tool_ids}
    if not to_add:
        return proposal
    new_evidence = list(proposal.evidence) + [
        Evidence(evidence_id=eid, claim="upstream tool result", tool_call_id=eid)
        for eid in sorted(to_add)
    ]
    return _clone(proposal, evidence=new_evidence)


def _evidence_ok(ev, paper_text, tool_ids):
    ok_quote = bool(ev.quote) and quote_in_paper(ev.quote, paper_text)
    ok_tool = bool(ev.tool_call_id) and ev.tool_call_id in tool_ids
    return ok_quote or ok_tool


def prune_unverifiable_evidence(proposal, paper_text, record):
    """Drop evidence that cannot be verified, and any change left with no verifiable
    evidence. Returns (proposal, warnings).

    This keeps the KB honest without failing an otherwise-sound proposal over a few
    over-reached fields: unsupported evidence is removed (never accepted), and a change
    is dropped rather than applied on evidence that is not in the paper or a real tool
    call. The essential-column and no-change checks downstream then decide whether what
    remains is still actionable.
    """
    if proposal.action not in ("recruit", "revise"):
        return proposal, []
    tool_ids = valid_tool_ids(record)
    good_ids = {e.evidence_id for e in proposal.evidence if _evidence_ok(e, paper_text, tool_ids)}
    if good_ids == {e.evidence_id for e in proposal.evidence} and all(
            all(eid in good_ids for eid in c.evidence_ids) for c in proposal.changes):
        return proposal, []   # nothing to prune

    warnings = []
    kept_changes = []
    for c in proposal.changes:
        supported = [eid for eid in c.evidence_ids if eid in good_ids]
        if supported:
            kept_changes.append(_clone(c, evidence_ids=supported))
        else:
            warnings.append(f"Dropped change to {c.field}: its evidence could not be verified "
                            f"against the paper or an upstream tool call.")
    kept_evidence = [e for e in proposal.evidence if e.evidence_id in good_ids]
    return _clone(proposal, changes=kept_changes, evidence=kept_evidence), warnings


def repair_proposal(proposal, paper_text, record=None):
    """Deterministic clean-up applied to a fresh proposal before it is validated:
      1. link_tool_evidence: a tool-call id put straight in evidence_ids becomes an Evidence.
      2. prune_unverifiable_evidence: drop evidence not backed by the paper or a real tool
         call, and any change left unsupported.
    Returns (proposal, warnings). Never invents or accepts evidence.
    """
    proposal = link_tool_evidence(proposal, record)
    proposal, warnings = prune_unverifiable_evidence(proposal, paper_text, record)
    return proposal, warnings


# Numeric columns the KB keeps STRICTLY numeric: a non-numeric value there is wrong.
# BiomarkerQuantity is excluded because the KB legitimately stores 'Neg'/'Pos' for
# qualitative results, so a non-number there is only a warning.
STRICT_NUMERIC_COLUMNS = NUMERIC_COLUMNS - {"BiomarkerQuantity"}


def _value_rule_errors(changes, columns):
    """Enforce each field's declared type (its metric category rule) on new values.
    Returns (errors, warnings).

    - strictly-numeric columns (TimeDays, LOD_min/max, Age, ...) must get a number -> error
    - BiomarkerQuantity may be numeric OR a qualitative result like 'Neg'/'Pos' -> warning only
    - boolean columns must get a boolean-like value -> error
    """
    from agent.columns import BOOLEAN_VALUES, column_types
    try:
        types = column_types()
    except (FileNotFoundError, ValueError, json.JSONDecodeError):
        types = {}
    errors, warnings = [], []
    for c in changes:
        v = c.new_value
        if v in (None, ""):
            continue
        t = types.get(c.field)
        if t == "number" and not is_number(v):
            if c.field in STRICT_NUMERIC_COLUMNS:
                errors.append(f"Change to {c.field}: this is a NUMBER field, but new_value {v!r} is "
                              f"not numeric. Give the measured number, not a label or sentence.")
            else:
                warnings.append(f"{c.field} is usually a number, but new_value is {v!r}; only a "
                                f"qualitative result (e.g. 'Neg'/'Pos') belongs here.")
        elif t == "boolean" and str(v).strip().lower() not in BOOLEAN_VALUES:
            errors.append(f"Change to {c.field}: this is a BOOLEAN field; new_value {v!r} is not "
                          f"true/false. Use a boolean value.")
    return errors, warnings


def validate(proposal, paper_text, record=None):
    errors, warnings = [], []
    columns = kb_columns()
    proposal = link_tool_evidence(proposal, record)   # idempotent; proposal_node already did this
    proposal, problems = normalize_proposal(proposal, columns)
    errors += problems
    evidence = {e.evidence_id: e for e in proposal.evidence}
    tool_ids = valid_tool_ids(record)

    # ---- every evidence item must be verifiable
    tool_id_hint = (" Available tool_call_ids: " + ", ".join(sorted(tool_ids)[:8]) + "."
                    if tool_ids else "")
    for ev in evidence.values():
        if not _evidence_ok(ev, paper_text, tool_ids):
            errors.append(
                f"Evidence {ev.evidence_id} is not verifiable. Copy a 'quote' EXACTLY as it "
                f"appears in the SOURCE PAPER text above (do not fix typos, truncation or "
                f"spacing), or set 'tool_call_id' to one of the upstream tool calls."
                + tool_id_hint)

    # ---- changes need evidence
    editing = proposal.action in ("recruit", "revise")
    if editing and not proposal.changes:
        errors.append(f"{proposal.action.upper()} requires at least one change with verifiable evidence.")
    for c in proposal.changes:
        if editing and not c.evidence_ids:
            errors.append(f"Change to {c.field} has no evidence_ids.")
        for eid in c.evidence_ids:
            if eid not in evidence:
                errors.append(
                    f"Change to {c.field} references evidence {eid!r}, which is not in the "
                    f"'evidence' list. Add an Evidence item with evidence_id={eid!r} that has a "
                    f"'quote' from the paper or a real upstream 'tool_call_id', or point this "
                    f"change at an existing evidence_id.")
    # ---- new values must obey the field's type/category (schema rules per metric)
    rule_errors, rule_warnings = _value_rule_errors(proposal.changes, columns)
    errors += rule_errors
    warnings += rule_warnings
    if proposal.action == "retire" and not proposal.evidence:
        errors.append("RETIRE requires evidence.")

    # ---- a recruit should describe the essential fields rows need
    if proposal.action == "recruit":
        try:
            needed = essential_columns(load_schema(), columns)
        except (FileNotFoundError, ValueError, json.JSONDecodeError):
            needed = []
        missing = [c for c in needed if c not in {ch.field for ch in proposal.changes}]
        # A verified tabular data source supplies the per-row essentials (recruit.PER_ROW)
        # via recruit.build_plan, so do not warn for those when such a source is present.
        # It also pins down the two per-study essentials in DATA_SOURCE_BACKED (AssayType,
        # Units): for this corpus the assay's measurement method and units come from the
        # verified measurement table's column mapping, not the paper prose, so the model has
        # no clean quotable value for them -- yet build_plan can still derive them. Drop those
        # too so the warning does not block a well-formed recruit on AssayType/Units alone.
        # Pathogen/Biomarker/DOI/IndivSpecies are NOT relaxed: they must stay grounded in paper
        # evidence and are still warned when missing.
        # recruit is imported lazily to avoid an import cycle (recruit does not import checks).
        # With no verified source (or no record), behaviour is exactly as before: all missing
        # essentials, including the per-row and data-source-backed ones, are warned. build_plan
        # remains the authoritative block that stops a recruit whose essentials truly cannot be
        # filled.
        from agent import recruit
        if record is not None and recruit.tabular_series(record)[0]:
            missing = [c for c in missing
                       if c not in recruit.PER_ROW and c not in DATA_SOURCE_BACKED]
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
                    current_values = {r[c.field] for r in rows}

                    # A target that holds DIFFERENT values for this field cannot take one
                    # old->new change. This is the usual cause of a flood of mismatch errors.
                    if len({_norm_num(v, numeric) for v in current_values}) > 1:
                        sample = ", ".join(sorted(str(v) for v in current_values)[:4])
                        errors.append(
                            f"Change to {c.field}: the {total} targeted rows hold different values "
                            f"({sample}...), so one old->new edit cannot apply. Target a SINGLE row "
                            f"(StudyID + Patient Identifier + Time, and InfectionID if needed) per change.")
                        continue

                    current = next(iter(current_values))
                    if not values_equal(current, c.old_value, numeric):
                        expected = "" if c.old_value is None else str(c.old_value)
                        errors.append(f"Change to {c.field}: old_value {expected!r} does not match the "
                                      f"KB value {current!r}. Set old_value to {current!r} (the current "
                                      f"value; use get_opkc_record on this row to read it).")
                    elif values_equal(current, c.new_value, numeric):
                        errors.append(f"Change to {c.field} is a no-op: new_value {c.new_value!r} already "
                                      f"equals the KB value {current!r}. A REVISE must change something. "
                                      f"Propose a different value the paper supports, drop this change, "
                                      f"or use no_action if the KB is already correct.")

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

    # ---- cross-check against the wider corpus (retrieval + screening reference data)
    doi = (record.get("paper") or {}).get("doi") if record else None
    doi = doi or proposal.source_doi
    if doi:
        info = corpus.lookup(doi)
        if info.get("known") and info.get("already_in_kb") and proposal.action == "recruit":
            warnings.append(
                f"Corpus reference marks {doi} as already represented in the KB "
                f"(status {info.get('corpus_status')}"
                + (f", study_id {info['study_id']!r}" if info.get("study_id") else "")
                + "). A recruit would duplicate it; prefer revise or no_action.")

    return list(dict.fromkeys(errors)), warnings
