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
                           normalize_proposal, resolve_column, values_equal)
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


# ------------------------------------------------------------ categorical normalization
# The KB's categorical vocabulary columns: a value the model proposes for one of these must
# match the KB's existing spelling (e.g. IndivSpecies "Human", AssayType "RT-qPCR"). The model
# often proposes a case variant or a well-known synonym ("human", "Homo sapiens"); when that
# resolves UNAMBIGUOUSLY to one existing KB value we rewrite it to the canonical spelling so the
# recruit is not failed over a spelling/synonym mismatch. Numeric columns (TimeDays,
# BiomarkerQuantity, LOD_*) and free identifiers (GlobalIndivID, DOI, StudyID) are never touched.
CATEGORICAL_VOCAB_COLUMNS = ("IndivSpecies", "AssayType", "Units", "Biomarker", "Pathogen",
                             "SampleSource")

# A deliberately TINY, explicit map of well-known synonyms -> the canonical KB value they stand
# for. Keyed by the normalized (casefolded, whitespace-collapsed) proposed value. Only safe,
# unambiguous cases belong here; the canonical value must itself be an observed KB value for the
# rewrite to happen (so an entry does nothing on a KB that doesn't use that value).
CATEGORICAL_SYNONYMS = {
    "IndivSpecies": {
        "homo sapiens": "Human",   # Linnaean name the model tends to emit for people
        "h. sapiens": "Human",
    },
}


def _vocab_norm(value):
    """Casefold + collapse whitespace, for case-insensitive / synonym matching of a cell value."""
    return re.sub(r"\s+", " ", str(value).translate(_QUOTES)).strip().casefold()


def kb_vocabulary(columns=None):
    """{csv_column: set(observed values)} for the KB's categorical vocabulary columns.

    Read directly from the KB CSV (cheap: only the categorical columns are loaded), mirroring
    recruit.vocabulary's pattern but covering SampleSource too. Returns {} when the KB cannot be
    read, so normalization simply no-ops rather than crashing on a missing/unreadable KB."""
    import pandas as pd
    want = set(CATEGORICAL_VOCAB_COLUMNS)
    try:
        df = pd.read_csv(settings.kb_path(), dtype=str, keep_default_na=False,
                         usecols=lambda c: c in want)
    except (OSError, ValueError):
        return {}
    return {c: set(df[c].unique()) - {""} for c in df.columns}


def kb_vocabulary_counts(columns=None):
    """{csv_column: {observed value: row count}} for the categorical vocabulary columns.

    Used only to pick the canonical spelling among case-variant duplicates (e.g. choose 'Human'
    over 'human' when 'Human' is the more frequent spelling). Reads the same cheap column subset
    as kb_vocabulary via one value_counts pass. Returns {} when the KB cannot be read, so the
    caller falls back to a Titlecase/first heuristic rather than crashing. Deterministic and
    side-effect-free."""
    import pandas as pd
    want = set(CATEGORICAL_VOCAB_COLUMNS)
    try:
        df = pd.read_csv(settings.kb_path(), dtype=str, keep_default_na=False,
                         usecols=lambda c: c in want)
    except (OSError, ValueError):
        return {}
    counts = {}
    for c in df.columns:
        vc = df[c].value_counts()
        counts[c] = {v: int(n) for v, n in vc.items() if v != ""}
    return counts


def _canonical_spelling(candidates, counts=None):
    """Pick one canonical spelling among observed values that differ ONLY by case.

    `candidates` are observed KB values already known to be casefold-equal. Prefer the most
    frequent spelling in the KB (when `counts` are available); on a tie or missing counts prefer
    a Titlecase form (e.g. 'Human' over 'human'/'HUMAN'); otherwise the first candidate. Order of
    `candidates` is preserved for determinism."""
    if len(candidates) == 1:
        return candidates[0]
    if counts:
        best = max(candidates, key=lambda v: counts.get(v, 0))
        if counts.get(best, 0) > max((counts.get(v, 0) for v in candidates if v != best),
                                     default=-1):
            return best
    titlecased = [v for v in candidates if v == v.title()]
    if titlecased:
        return titlecased[0]
    return candidates[0]


def _normalized_match(proposed, observed_values, synonyms, counts=None):
    """The single KB value `proposed` safely normalizes to, or None when it is ambiguous/unknown.

    An exact match (handled by the caller) keeps the value. Otherwise a value matches when it
    equals an observed value case-insensitively, or when a synonym maps it to a value that
    equals an observed value case-insensitively.

    Candidate observed values that differ ONLY by case (casefold-equal, e.g. 'Human' and 'human')
    are folded into ONE candidate for the ambiguity check and resolved to a single canonical
    spelling (the most frequent in the KB per `counts`, else Titlecase, else the first). So a KB
    that stores both 'Human' and 'human' still normalizes a synonym/case variant to the canonical
    'Human' instead of rejecting it as ambiguous. Genuinely DISTINCT candidates (not casefold-
    equal) remain ambiguous. Returns the canonical observed string only when the folded candidates
    resolve to EXACTLY ONE value; zero or several distinct candidates -> None (leave + warn)."""
    key = _vocab_norm(proposed)
    targets = {key}
    syn = synonyms.get(key)
    if syn is not None:
        targets.add(_vocab_norm(syn))
    candidates = list(dict.fromkeys(v for v in observed_values if _vocab_norm(v) in targets))
    if not candidates:
        return None
    # Fold candidates that differ only by case into one group, preserving first-seen order.
    groups = {}
    for v in candidates:
        groups.setdefault(_vocab_norm(v), []).append(v)
    if len(groups) != 1:
        return None                       # genuinely distinct candidates -> still ambiguous
    spellings = next(iter(groups.values()))
    return _canonical_spelling(spellings, counts)


def normalize_categorical(proposal, columns, vocab=None):
    """Deterministically fold a proposed CATEGORICAL value onto the KB's existing vocabulary when
    the match is safe and unambiguous. Returns (proposal, warnings). Pure: reads the KB vocab via
    kb_vocabulary(), never writes. Never changes a value to a wrong one -- an ambiguous or unknown
    value is left exactly as-is and a warning names the expected vocabulary.

    Only CATEGORICAL_VOCAB_COLUMNS are considered; numeric columns and free identifiers are never
    touched. Columns with no observed KB values (empty KB / a brand-new column) are skipped, so a
    recruit against an empty KB is never second-guessed.
    """
    if proposal.action not in ("recruit", "revise"):
        return proposal, []
    if vocab is None:
        vocab = kb_vocabulary(columns)
    if not vocab:
        return proposal, []

    # Per-column spelling counts, read once and only to break case-variant ties (e.g. prefer the
    # more frequent 'Human' over 'human'). Guarded: an unreadable KB yields {} and the canonical
    # choice falls back to a Titlecase/first heuristic.
    counts = kb_vocabulary_counts(columns)

    warnings = []
    new_changes = []
    changed = False
    for c in proposal.changes:
        col, _ = resolve_column(c.field, columns)
        observed = vocab.get(col) if col else None
        value = c.new_value
        if not observed or value in (None, ""):
            new_changes.append(c)
            continue
        synonyms = CATEGORICAL_SYNONYMS.get(col, {})
        canonical = _normalized_match(value, observed, synonyms, counts.get(col) if counts else None)
        # An exact observed match is kept ONLY when it is already the canonical spelling. When the
        # KB stores case-variant duplicates (e.g. 'Human' and 'human'), a non-canonical exact
        # match ('human') still folds to the canonical spelling ('Human') -- _normalized_match
        # returns the canonical value here, so we fall through to the rewrite below instead of
        # short-circuiting on the raw exact match (task 14.7).
        if any(str(value) == v for v in observed) and (canonical is None or canonical == str(value)):
            new_changes.append(c)          # already the canonical KB value
            continue
        if canonical is not None and canonical != str(value):
            new_changes.append(_clone(c, new_value=canonical))   # preserves evidence_ids etc.
            changed = True
        else:
            new_changes.append(c)
            vocab_list = ", ".join(sorted(observed)[:10])
            warnings.append(f"{col} {str(value)!r} is not a KB value; KB uses: {vocab_list}.")
    if not changed and not warnings:
        return proposal, []
    return _clone(proposal, changes=new_changes), warnings


# ------------------------------------------------------------ data-source-derived essentials
# When the screener verified an individual-level data table, its column mapping fixes the
# measurement column (e.g. "CtT1") and, with the KB vocabulary, determines the per-study
# essentials a recruit needs: Biomarker, AssayType and Units. The model sometimes omits these
# or supplies a wrong value (a column name like "CtT1" or a definition label like "Rebounds"),
# which blocks the recruit even though the code already holds the honest answer.
# derive_from_data_source fills the MISSING ones deterministically and conservatively, citing
# the data-source tool_call_id (which always verifies via valid_tool_ids).
#
# BIOMARKER -- derived from the KB VOCABULARY, never from the raw measurement column name.
#   The measurement column name ("CtT1") is a COLUMN NAME, not a KB Biomarker value: the real KB
#   stores Biomarker='pathogen load' for every row. So when the KB has a single dominant
#   Biomarker value we fill that exact observed spelling; when the KB vocabulary has several
#   Biomarker values we do NOT guess (leave + warn). The measurement column name is kept only as
#   evidence/context text, never as the cell value.
#
# ASSAYTYPE / UNITS -- filled via a TINY, DOCUMENTED measurement-type map grounded in KB observed
#   values. The map is deliberately small and only covers measurement types we can justify from
#   the KB's own dominant combinations, so it is a documented domain mapping, not a free guess:
#
#     Ct-type measurement  =>  AssayType='RT-qPCR', Units='Ct'
#
#   This mirrors the KB's dominant Ct combination: of the KB's 89,721 rows the combination
#   Biomarker='pathogen load' + AssayType='RT-qPCR' + Units='Ct' is by far the largest Ct group
#   (27,017 rows). A measurement is treated as Ct-type when the mapped measurement column NAME
#   contains "Ct" (case-insensitive, e.g. "CtT1") OR the preview measurement values are Ct-scale
#   numbers (roughly 10..45). AssayType/Units are filled ONLY when: (a) the field is missing/empty
#   in the proposal, (b) a verified source and a valid data-source tool_call_id exist, and (c) the
#   target value is actually an observed KB value for that column (checked via the KB vocabulary).
#   If the measurement type is NOT in the map (not Ct-type), AssayType/Units are LEFT UNSET and a
#   warning names them -- they are NEVER fabricated. recruit.build_plan remains the authoritative
#   apply gate for all essentials.

# The tiny, documented MEASUREMENT-TYPE -> (AssayType, Units) map. Keyed by a measurement-type
# tag this module determines from the verified source (currently only "Ct"). Each entry is tied
# to values already dominant in the KB; do NOT add speculative entries -- an unmapped measurement
# type leaves AssayType/Units unset (+ warn), never guessed.
CT_MEASUREMENT = {"AssayType": "RT-qPCR", "Units": "Ct"}
MEASUREMENT_TYPE_MAP = {"Ct": CT_MEASUREMENT}

# Ct values live on a cycle-threshold scale (lower = more template). Treat preview measurement
# values in this range as Ct-scale when the column name does not already say "Ct".
_CT_SCALE_MIN, _CT_SCALE_MAX = 5.0, 50.0


def _usable_change_value(proposal, field):
    """The non-empty new_value the proposal already supplies for `field`, else None.
    A field is 'usable' when some change targets it with a non-blank new_value; such a value is
    never overwritten by the data-source derivation."""
    for c in proposal.changes:
        if c.field == field and c.new_value not in (None, ""):
            return str(c.new_value)
    return None


def _data_source_tool_id(series, record):
    """A citable data-source tool_call_id for `series`, or None.

    Prefer an id the verified source itself records (evidence_tool_call_id / source_review_id);
    fall back to an upstream reader-*/locator-* id from the tool_log. The id MUST be in
    valid_tool_ids(record) so the synthesized Evidence verifies exactly like any other tool
    evidence. If no valid upstream id exists we return None and the derivation is skipped --
    a tool_call_id is NEVER fabricated."""
    valid = valid_tool_ids(record)
    if not valid:
        return None
    # ids the verified source associates with itself
    for key in ("evidence_tool_call_id", "source_review_id"):
        cid = (series or {}).get(key)
        if cid in valid:
            return cid
    # otherwise the first valid upstream data-source call (reader/locator), preserving log order
    for e in (record or {}).get("tool_log", []):
        if e.get("id") in valid and re.match(r"(reader|locator)-", str(e.get("id"))):
            return e["id"]
    return None


def _dominant_biomarker(vocab, counts):
    """The KB's single dominant Biomarker spelling, or None when the vocabulary is empty or has
    several distinct (not case-variant) values.

    'Dominant' means there is effectively ONE Biomarker value in the KB (the real KB stores
    'pathogen load' for all 89,721 rows). Case-variant duplicates of the same value are folded
    via _canonical_spelling; genuinely distinct values make the biomarker ambiguous, so we do
    NOT guess and return None (leave + warn). Pure: reads only the passed vocab/counts."""
    observed = (vocab or {}).get("Biomarker")
    if not observed:
        return None
    groups = {}
    for v in observed:
        groups.setdefault(_vocab_norm(v), []).append(v)
    if len(groups) != 1:
        return None                                   # several distinct Biomarker values -> ambiguous
    spellings = next(iter(groups.values()))
    return _canonical_spelling(spellings, (counts or {}).get("Biomarker"))


def _is_ct_scale(values):
    """True when a non-trivial share of the preview measurement `values` are Ct-scale numbers
    (roughly 5..50). Tolerant of blanks/NA; returns False when nothing numeric is present."""
    nums = []
    for v in values or []:
        text = str(v).strip()
        if text == "" or text.upper() in ("NA", "N/A", "NAN", "NULL", "NONE"):
            continue
        if is_number(text):
            nums.append(float(text))
    if not nums:
        return False
    in_range = sum(1 for n in nums if _CT_SCALE_MIN <= n <= _CT_SCALE_MAX)
    return in_range >= max(1, len(nums) // 2)


def _measurement_type(series):
    """The measurement-type tag for `series` (a key of MEASUREMENT_TYPE_MAP), or None.

    Ct-type when the mapped measurement COLUMN NAME contains 'ct' (case-insensitive, e.g.
    'CtT1') OR the source's preview measurement values are Ct-scale numbers. Only returns a tag
    that is actually in MEASUREMENT_TYPE_MAP, so an unknown measurement maps to None (no fill)."""
    cols = series.get("columns") or {}
    measurement = (cols.get("measurement") or "").strip()
    if re.search(r"ct", measurement, re.I):
        return "Ct"
    # fall back to the preview: find the measurement column and test its sampled values
    preview = series.get("preview")
    if isinstance(preview, list) and len(preview) > 1 and isinstance(preview[0], list):
        header = preview[0]
        if measurement in header:
            idx = header.index(measurement)
            vals = [row[idx] for row in preview[1:] if isinstance(row, list) and len(row) > idx]
            if _is_ct_scale(vals):
                return "Ct"
    return None


def derive_from_data_source(proposal, record, vocab=None, counts=None):
    """Fill MISSING per-study essentials (Biomarker, AssayType, Units) for a recruit from the
    verified tabular source + the KB vocabulary, when a valid data-source tool_call_id exists.
    Returns (proposal, warnings). Pure/deterministic: reads recruit.tabular_series(record) and
    the KB vocabulary, writes nothing to disk.

    Honest, KB-grounded derivation only; never invents a value and never overwrites a value the
    model already supplied:

      Biomarker -- the KB's single dominant Biomarker spelling (e.g. 'pathogen load'), NOT the
        raw measurement column name. If the KB vocabulary has several distinct Biomarker values
        the biomarker is ambiguous, so we leave it unset and warn. The measurement column name is
        kept only as evidence/context text.
      AssayType / Units -- from the tiny documented MEASUREMENT_TYPE_MAP (currently only a
        Ct-type measurement => AssayType='RT-qPCR', Units='Ct'), filled ONLY when the mapped
        value is itself an observed KB value for that column. An unmapped measurement type leaves
        both unset and warns.

    No-ops when there is no verified source, no valid upstream tool id, or the record/tool_log is
    missing. recruit.build_plan remains the authoritative apply gate for all essentials.
    """
    if proposal.action != "recruit" or not record:
        return proposal, []
    # recruit is imported lazily to avoid an import cycle (recruit does not import checks).
    from agent import recruit
    try:
        series_list, _ = recruit.tabular_series(record)
    except Exception:
        return proposal, []
    if not series_list:
        return proposal, []
    series = series_list[0]
    measurement = ((series.get("columns") or {}).get("measurement") or "").strip()
    if not measurement:
        return proposal, []

    # KB vocabulary + per-value counts, read once (guarded: an unreadable KB yields {}).
    if vocab is None:
        vocab = kb_vocabulary()
    if counts is None:
        counts = kb_vocabulary_counts()

    tool_id = _data_source_tool_id(series, record)

    from agent.models import FieldChange
    warnings = []
    new_changes = list(proposal.changes)
    new_evidence = list(proposal.evidence)
    changed = False

    def _cite(eid, claim):
        """Add (once) an Evidence citing the data-source tool id; reuse an existing one by id."""
        if not any(e.evidence_id == eid for e in new_evidence):
            new_evidence.append(Evidence(evidence_id=eid, claim=claim, tool_call_id=tool_id))

    # ---- 1. Biomarker: the KB's dominant observed value, never the measurement column name.
    if _usable_change_value(proposal, "Biomarker") is None:
        biomarker = _dominant_biomarker(vocab, counts)
        if biomarker is None:
            # No single KB Biomarker value to derive from (empty vocab or several distinct
            # values): do NOT guess the column name. Leave it unset; the essentials warning stands.
            warnings.append(
                "Biomarker is not set and the KB has no single dominant Biomarker value to derive "
                f"from (measurement column {measurement!r} is a column name, not a KB Biomarker "
                "value); leaving it unset.")
        elif tool_id is None:
            warnings.append("Biomarker is not set and the verified data source has no citable "
                            "upstream tool_call_id to derive it from; leaving it unset.")
        else:
            eid = f"ds-biomarker-{tool_id}"
            _cite(eid, f"Biomarker is the KB's dominant value {biomarker!r}; the verified data "
                       f"source's measurement column is {measurement!r}")
            new_changes.append(FieldChange(field="Biomarker", old_value=None,
                                           new_value=biomarker, evidence_ids=[eid]))
            changed = True

    # ---- 2. AssayType / Units: from the tiny documented measurement-type map, KB-observed only.
    mtype = _measurement_type(series)
    mapped = MEASUREMENT_TYPE_MAP.get(mtype) if mtype else None
    for field in ("AssayType", "Units"):
        if _usable_change_value(proposal, field) is not None:
            continue                                  # never overwrite a model-supplied value
        if mapped is None:
            # Unknown measurement type: do NOT fabricate AssayType/Units; leave + warn.
            warnings.append(
                f"{field} is not set and the measurement {measurement!r} is not a mapped "
                f"measurement type, so it cannot be derived; leaving it unset.")
            continue
        if tool_id is None:
            warnings.append(f"{field} is not set and the verified data source has no citable "
                            f"upstream tool_call_id to derive it from; leaving it unset.")
            continue
        target = mapped[field]
        observed = (vocab or {}).get(field)
        if not observed or not any(_vocab_norm(v) == _vocab_norm(target) for v in observed):
            # The mapped value is not (yet) an observed KB value for this column: stay honest and
            # do not introduce a value the KB does not use. Leave it + warn.
            warnings.append(
                f"{field} is not set and the derived value {target!r} is not an observed KB value "
                f"for {field}; leaving it unset.")
            continue
        # Use the KB's exact observed spelling for the mapped value.
        value = next(v for v in observed if _vocab_norm(v) == _vocab_norm(target))
        eid = f"ds-{field.lower()}-{tool_id}"
        _cite(eid, f"{field} derived for a {mtype}-type measurement ({measurement!r}) from the "
                   f"KB's observed values")
        new_changes.append(FieldChange(field=field, old_value=None,
                                        new_value=value, evidence_ids=[eid]))
        changed = True

    if not changed and not warnings:
        return proposal, []
    return _clone(proposal, changes=new_changes, evidence=new_evidence), warnings


def repair_proposal(proposal, paper_text, record=None):
    """Deterministic clean-up applied to a fresh proposal before it is validated:
      1. link_tool_evidence: a tool-call id put straight in evidence_ids becomes an Evidence.
      2. prune_unverifiable_evidence: drop evidence not backed by the paper or a real tool
         call, and any change left unsupported.
      3. normalize_categorical: fold a proposed categorical value onto the KB's existing
         vocabulary when the match is safe/unambiguous (e.g. "Homo sapiens" -> "Human");
         ambiguous/unknown values are left as-is with a warning.
      4. derive_from_data_source: for a recruit with a verified tabular source, fill MISSING
         per-study essentials (Biomarker from the KB's dominant value; AssayType/Units from the
         tiny documented Ct measurement map, KB-observed only), cited to the data-source
         tool_call_id, so a well-formed recruit is not lost to the model omitting them. Runs
         AFTER normalize_categorical so a derived value is already a canonical KB spelling.
    Returns (proposal, warnings). Never invents or accepts evidence, never changes a value to a
    wrong one, never fabricates a tool_call_id.
    """
    proposal = link_tool_evidence(proposal, record)
    proposal, warnings = prune_unverifiable_evidence(proposal, paper_text, record)
    try:
        columns = kb_columns()
    except (FileNotFoundError, ValueError):
        columns = []
    proposal, norm_warnings = normalize_categorical(proposal, columns)
    proposal, derive_warnings = derive_from_data_source(proposal, record)
    return proposal, warnings + norm_warnings + derive_warnings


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
        change_fields = {ch.field for ch in proposal.changes}
        # DOI/StudyID come deterministically from intake.proposal_links / recruit.build_plan
        # (the screened paper's DOI), not from the LLM: proposal_links stamps source_doi from
        # record['paper']['doi'] and study_id from kb_match, and build_plan defaults
        # plan.doi = ... or paper.get("doi") and plan.study_id = ... or paper.get("doi").
        # So a recruit must NOT be failed for the model omitting DOI/StudyID when the paper
        # supplies them. Drop DOI when record['paper']['doi'] exists, OR proposal.source_doi is
        # set, OR the proposal already carries a DOI change; drop StudyID when proposal.study_id
        # is set, or either source is available (build_plan falls back to the paper DOI as the
        # study id). Still warn when they are genuinely unknown (no record, no source_doi, no
        # study_id, no paper DOI).
        paper_doi = (record.get("paper") or {}).get("doi") if record else None
        doi_available = bool(paper_doi) or bool(proposal.source_doi) or "DOI" in change_fields
        study_available = bool(proposal.study_id) or bool(proposal.source_doi) or bool(paper_doi)
        if doi_available:
            missing = [c for c in missing if c != "DOI"]
        if study_available:
            missing = [c for c in missing if c != "StudyID"]
        # A verified tabular data source supplies the per-row essentials (recruit.PER_ROW)
        # via recruit.build_plan, so do not warn for those when such a source is present.
        # It also pins down the two per-study essentials in DATA_SOURCE_BACKED (AssayType,
        # Units): for this corpus the assay's measurement method and units come from the
        # verified measurement table's column mapping, not the paper prose, so the model has
        # no clean quotable value for them -- yet build_plan can still derive them. Drop those
        # too so the warning does not block a well-formed recruit on AssayType/Units alone.
        # Pathogen/Biomarker/IndivSpecies are NOT relaxed here: they must stay grounded in paper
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
