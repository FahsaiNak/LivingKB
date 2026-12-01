"""OPKC CSV access, built for a ~90,000-row KB.

 - searches are vectorised and return SUMMARIES (counts + a few rows): a raw
   dump of a large study would overflow a small model's context window
 - columns are resolved through agent.columns, so schema names work
 - saves are atomic and keep the file's own line endings, so a one-cell edit
   is a one-line diff even on Windows (pandas would otherwise write CRLF)
"""
import os

import numpy as np
import pandas as pd

from agent import settings
from KB.opkc import store
from agent.columns import NUMERIC_COLUMNS, is_number, resolve_column, values_equal

SUMMARY_KEYS = ["StudyID", "DOI", "Pathogen"]
ID_COLUMNS = ("GlobalIndivID", "IndivID")


# ------------------------------------------------------------ load / save
def load_kb() -> pd.DataFrame:
    path = settings.kb_path()
    if not path.exists():
        raise FileNotFoundError(f"KB not found: {path}")
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def kb_columns() -> list:
    path = settings.kb_path()
    if not path.exists():
        raise FileNotFoundError(f"KB not found: {path}")
    return pd.read_csv(path, dtype=str, nrows=0).columns.tolist()


def _line_terminator(path) -> str:
    with open(path, "rb") as f:
        return "\r\n" if b"\r\n" in f.read(65536) else "\n"


def save_kb(df: pd.DataFrame):
    path = settings.kb_path()
    terminator = _line_terminator(path) if path.exists() else "\n"
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False, lineterminator=terminator)
    os.replace(tmp, path)          # a crash mid-write never leaves a half-written KB
    if path.resolve() == store.KB_PATH:
        store.refresh()


def compact(row: dict) -> dict:
    """Drop blank cells; most of the 41 columns are empty in any given row."""
    return {k: v for k, v in row.items() if v != ""}


# ------------------------------------------------------------ matching
def _equals(series: pd.Series, column: str, value) -> pd.Series:
    text = "" if value is None else str(value)
    hit = series == text
    if column in NUMERIC_COLUMNS and is_number(text):
        hit = hit | (pd.to_numeric(series, errors="coerce") == float(text))
    return hit


def _mask(df: pd.DataFrame, match: dict) -> pd.Series:
    if not match:
        raise ValueError("Empty row match would select every row.")
    mask = pd.Series(True, index=df.index)
    for key, value in match.items():
        column, problem = resolve_column(key, df.columns)
        if problem:
            raise ValueError(problem)
        mask &= _equals(df[column], column, value)
    return mask


def select(match: dict, limit=None):
    """(total matching rows, up to `limit` of them as dicts; all if limit is None)."""
    df = load_kb()
    hits = df[_mask(df, match)]
    shown = hits if limit is None else hits.head(limit)
    return len(hits), shown.to_dict(orient="records")


def rows_matching(match: dict) -> list:
    return select(match)[1]


# ------------------------------------------------------------ summaries for the agent's tools
def _summary(hits: pd.DataFrame, max_rows=5, max_groups=20) -> dict:
    keys = [k for k in SUMMARY_KEYS if k in hits.columns]
    groups = []
    if keys and len(hits):
        counts = hits.groupby(keys).size().sort_values(ascending=False).head(max_groups)
        groups = [{**dict(zip(keys, k if isinstance(k, tuple) else (k,))), "rows": int(n)}
                  for k, n in counts.items()]
    return {"total_matches": int(len(hits)), "by_study": groups,
            "sample_rows": [compact(r) for r in hits.head(max_rows).to_dict(orient="records")]}


def search_kb(query: str) -> dict:
    """Case-insensitive text search over every column. Returns a summary."""
    df = load_kb()
    q = (query or "").strip().lower()
    if not q:
        return {"query": query, "total_matches": 0, "by_study": [], "sample_rows": []}
    mask = df.apply(lambda col: col.str.lower().str.contains(q, regex=False)).any(axis=1)
    return {"query": query, **_summary(df[mask])}


def _record_mask(df, patient_id=None, doi=None, study_id=None, time=None):
    mask = pd.Series(True, index=df.index)
    if study_id is not None:
        if "StudyID" not in df.columns:
            return pd.Series(False, index=df.index)
        mask &= df["StudyID"] == str(study_id)
    if doi is not None:
        if "DOI" not in df.columns:
            return pd.Series(False, index=df.index)
        mask &= df["DOI"] == str(doi)
    if patient_id is not None:
        ids = pd.Series(False, index=df.index)
        for col in ID_COLUMNS:
            if col in df.columns:
                ids |= df[col] == str(patient_id)
        mask &= ids
    if time is not None:
        mask &= _equals(df["TimeDays"], "TimeDays", time)
    return mask


def get_record(patient_id=None, doi=None, study_id=None, time=None, max_rows=20) -> dict:
    """Exact lookup. patient_id may be a GlobalIndivID or a study-local IndivID.

    Each returned row carries a 'revise_target' (the match dict that addresses exactly
    that row) so a REVISE can be built without guessing identifiers."""
    if all(v is None for v in (patient_id, doi, study_id, time)):
        return {"error": "Give at least one of patient_id, doi, study_id, time."}
    df = load_kb()
    hits = df[_record_mask(df, patient_id, doi, study_id, time)]
    rows = []
    for r in hits.head(max_rows).to_dict(orient="records"):
        rows.append({**compact(r), "revise_target": _row_identity(r)})
    return {"total_matches": int(len(hits)), "returned": int(min(len(hits), max_rows)),
            "note": ("To REVISE a row, copy its 'revise_target' into target_rows[].match, set the "
                     "change's old_value to the row's CURRENT value for that field, and new_value to "
                     "the corrected value. Only include fields whose value actually changes."),
            "rows": rows}


def _row_identity(row: dict) -> dict:
    """The narrowest stable match for one row, in schema field names the agent proposes with."""
    ident = {}
    if row.get("StudyID"):
        ident["StudyID"] = row["StudyID"]
    for name in ID_COLUMNS:
        if row.get(name):
            ident[name] = row[name]
            break
    t = row.get("TimeDays")
    if t not in (None, ""):
        try:
            ident["TimeDays"] = str(int(float(t))) if float(t).is_integer() else str(t)
        except (TypeError, ValueError):
            ident["TimeDays"] = str(t)
    for extra in ("InfectionID", "SampleID", "SampleSource", "Biomarker", "AssayType", "Units",
                  "AssayTargets", "ReagentSystem", "ReadoutPlatform"):
        if row.get(extra):
            ident[extra] = row[extra]
    return ident


def _duplicate_mask(df, doi=None, study_id=None, patient_id=None):
    mask = pd.Series(False, index=df.index)
    if doi is not None and "DOI" in df.columns:
        mask |= df["DOI"] == str(doi)
    if study_id is not None and "StudyID" in df.columns:
        mask |= df["StudyID"] == str(study_id)
    if patient_id is not None:
        for col in ID_COLUMNS:
            if col in df.columns:
                mask |= df[col] == str(patient_id)
    return mask


def count_duplicates(doi=None, study_id=None, patient_id=None) -> int:
    df = load_kb()
    return int(_duplicate_mask(df, doi, study_id, patient_id).sum())


def find_duplicates(doi=None, study_id=None, patient_id=None) -> list:
    df = load_kb()
    return df[_duplicate_mask(df, doi, study_id, patient_id)].to_dict(orient="records")


def duplicate_summary(doi=None, study_id=None, patient_id=None) -> dict:
    df = load_kb()
    return _summary(df[_duplicate_mask(df, doi, study_id, patient_id)])


# ------------------------------------------------------------ applying a proposal
def apply_proposal(proposal, *, approved_plan=None, approval_hash=None, application_id=None):
    """Programmatic approved-write boundary; graph callers supply the reviewed diff.

    Legacy recruitment without complete extraction remains a manual recommendation.
    Direct revision callers are responsible for obtaining approval before this call.
    """
    import uuid
    from agent import application
    if proposal.action == 'no_action':
        return None
    plan = approved_plan or application.prepare(proposal)
    return application.apply(plan, approval_hash or application.digest(plan),
                             application_id or uuid.uuid4().hex)


# ------------------------------------------------------------ picking a real row (tests and demo)
def find_unique_row(df: pd.DataFrame, study_id=None) -> dict:
    """The first row that (StudyID, GlobalIndivID, TimeDays) identifies on its own
    and that has a numeric BiomarkerQuantity: safe to target in a revise."""
    key = ["StudyID", "GlobalIndivID", "TimeDays"]
    ok = ~df.duplicated(key, keep=False) & pd.to_numeric(df["BiomarkerQuantity"], errors="coerce").notna()
    if study_id is not None:
        ok &= df["StudyID"] == study_id
    if not ok.any():
        raise LookupError("no uniquely identifiable row with a numeric BiomarkerQuantity")
    return df[ok].iloc[0].to_dict()


def identity_match(row: dict) -> dict:
    """How the agent should address `row`, written with the schema's field names."""
    t = row["TimeDays"]
    return {"StudyID": row["StudyID"], "GlobalIndivID": row["GlobalIndivID"],
            "TimeDays": str(int(float(t))) if float(t).is_integer() else t}


def bump(value) -> str:
    """A different number than `value` (for scripted edits)."""
    return str(round(float(value) + 1, 6))


# ------------------------------------------------------------ comparing two KB files
def diff_kb(before_path, after_path, limit=10) -> dict:
    """Cell-level difference between two KB files (same shape expected)."""
    a = pd.read_csv(before_path, dtype=str, keep_default_na=False)
    b = pd.read_csv(after_path, dtype=str, keep_default_na=False)
    if a.shape != b.shape or list(a.columns) != list(b.columns):
        return {"rows_before": len(a), "rows_after": len(b), "changed_cells": None}
    rows, cols = np.nonzero(a.ne(b).to_numpy())
    examples = [{"row": int(r), "StudyID": a.at[r, "StudyID"] if "StudyID" in a else None,
                 "column": a.columns[c], "old": a.iat[r, c], "new": b.iat[r, c]}
                for r, c in list(zip(rows, cols))[:limit]]
    return {"rows_before": len(a), "rows_after": len(b), "changed_cells": int(len(rows)), "examples": examples}
