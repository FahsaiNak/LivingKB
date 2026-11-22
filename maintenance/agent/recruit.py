"""Turn an APPROVED recruit proposal into KB rows, from the screener's verified data source.

database.apply_proposal refuses recruits on purpose: a proposal holds one value per column, not rows.
This module supplies the missing step for the demo, without changing that rule:

  per-row columns   IndivID, GlobalIndivID, TimeDays, BiomarkerQuantity
                    read from the data table the screener verified, through the screener's own
                    column mapping (columns.individual_id / time / measurement)
  per-study columns Pathogen, IndivSpecies, AssayType, Units, Biomarker, ...
                    taken from the approved proposal's changes (the model's evidence-backed values)
  DOI, StudyID      from the proposal; else the screened paper's DOI (the screener assigns the DOI as
                    the study identifier when the paper gives none)

build_plan() decides nothing and writes nothing: it returns the rows it WOULD add plus every problem
it found, so a person can look at them. A plan with any `issue` cannot be applied. apply_plan()
re-checks, backs up the KB, appends atomically and reads the file back.

Where the rows come from is always stated (`rows_source`):
  full_file         the downloaded table, checked against the screener's recorded sha256
  screener_preview  only the handful of rows the screener stored (the data file is missing or is a
                    Git-LFS pointer that was never pulled). Partial: allow_preview=False refuses it.
"""
import hashlib
import json
import math
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from agent import database, settings
from agent.columns import essential_columns, is_number, load_schema, normalize_proposal

PER_ROW = {"IndivID", "GlobalIndivID", "TimeDays", "BiomarkerQuantity"}
VOCAB_COLUMNS = ("Pathogen", "IndivSpecies", "AssayType", "Units", "Biomarker")
# An individual-id column named like this identifies a pathogen attribute, not a participant.
NOT_AN_INDIVIDUAL = re.compile(r"lineage|variant|strain|clade|genotype|serotype|subtype|species|pathogen|virus", re.I)
LFS_MAGIC = b"version https://git-lfs.github.com/spec/v1"
MIN_IDS_WARN = 4          # fewer distinct individuals than this, over many rows, looks like a wrong id column
MANY_ROWS = 10


@dataclass
class RowPlan:
    paper: str
    doi: str | None = None
    study_id: str | None = None
    rows: list = field(default_factory=list)
    series: dict | None = None
    constants: dict = field(default_factory=dict)
    issues: list = field(default_factory=list)      # block applying
    warnings: list = field(default_factory=list)    # a person should read these
    notes: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.rows) and not self.issues

    def review_warnings(self) -> list:
        """Warnings a person must weigh. The expected PARTIAL DATA notice is not one of them:
        a policy that approves without a person may only skip that one."""
        return [w for w in self.warnings if not w.startswith("PARTIAL DATA")]

    def summary(self, sample=3) -> dict:
        s = self.series or {}
        return {"paper": self.paper, "ok": self.ok, "rows": len(self.rows), "doi": self.doi,
                "study_id": self.study_id, "rows_source": s.get("rows_source"),
                "file": s.get("file"), "sheet": s.get("sheet"),
                "columns": {k: s.get(k) for k in ("id_col", "time_col", "value_col")},
                "constants": self.constants, "issues": self.issues, "warnings": self.warnings,
                "notes": self.notes,
                "sample_rows": [{k: v for k, v in r.items() if v != ""} for r in self.rows[:sample]]}


# ------------------------------------------------------------ locating the verified series
def tabular_series(record) -> tuple:
    """(distinct verified tabular sources, skipped descriptions). A source is tabular when the screener
    mapped an individual-id, time and measurement column for it."""
    series, skipped, seen = [], [], set()
    for s in (record.get("data_access") or {}).get("sources", []):
        if s.get("status") != "verified":
            continue
        cols = s.get("columns") or {}
        loc = s.get("location") or {}
        if not all(cols.get(k) for k in ("individual_id", "time", "measurement")):
            skipped.append(s.get("extraction_method") or "unmapped source")
            continue
        key = (loc.get("file") or loc.get("url"), loc.get("sheet"),
               cols["individual_id"], cols["time"], cols["measurement"])
        if key not in seen:
            seen.add(key)
            series.append(s)
    return series, skipped


def _is_stub(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(len(LFS_MAGIC)) == LFS_MAGIC
    except OSError:
        return False


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_table(path: Path, sheet) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls", ".xlsm"):
        return pd.read_excel(path, sheet_name=sheet or 0, dtype=str, keep_default_na=False)
    if suffix in (".csv", ".tsv", ".txt"):
        return pd.read_csv(path, sep=None, engine="python", dtype=str, keep_default_na=False)
    raise ValueError(f"unsupported data file type {suffix!r}")


def _load_series(source, paper_id, data_root, allow_preview, plan) -> tuple:
    """(DataFrame of the mapped table, series description) or (None, description) with a plan issue."""
    loc, cols = source.get("location") or {}, source.get("columns") or {}
    info = {"file": loc.get("file") or loc.get("url"), "sheet": loc.get("sheet"),
            "id_col": cols["individual_id"], "time_col": cols["time"], "value_col": cols["measurement"],
            "screener_sha256": loc.get("sha256"), "extraction_method": source.get("extraction_method")}
    path = Path(data_root) / paper_id / loc["file"] if data_root and loc.get("file") else None
    if path is not None and path.is_file() and not _is_stub(path):
        actual = _sha256_file(path)
        info.update(file_state="present", file_sha256=actual)
        if info["screener_sha256"] and actual != info["screener_sha256"]:
            plan.issues.append(f"The data file changed since screening (sha256 {actual[:12]}... != "
                               f"{info['screener_sha256'][:12]}...). Re-screen the paper.")
            return None, info
        try:
            df = _read_table(path, loc.get("sheet"))
        except Exception as e:
            plan.issues.append(f"Cannot read {path.name}: {type(e).__name__}: {e}")
            return None, info
        info["rows_source"] = "full_file"
        return df, info
    info["file_state"] = ("lfs_pointer" if path is not None and path.is_file()
                          else "missing" if path is not None else "not_locatable")
    preview = source.get("preview") or []
    if not (isinstance(preview, list) and len(preview) > 1 and isinstance(preview[0], list)):
        plan.issues.append(f"The data file is not available ({info['file_state']}) and the screening "
                           f"record has no table preview to fall back on.")
        return None, info
    if not allow_preview:
        plan.issues.append(f"The data file is not available ({info['file_state']}) and previews are not "
                           f"allowed: pull the file first (git lfs pull) or allow previews.")
        return None, info
    header, body = preview[0], preview[1:]
    df = pd.DataFrame([r + [""] * (len(header) - len(r)) for r in body], columns=header, dtype=str)
    info["rows_source"] = "screener_preview"
    plan.warnings.append(
        f"PARTIAL DATA: the data file is {info['file_state'].replace('_', ' ')}, so only the "
        f"{len(df)} row(s) the screener stored as a preview are used. Pull the file (git lfs pull) for all rows.")
    return df, info


# ------------------------------------------------------------ the plan
def _number(value):
    text = "" if value is None else str(value).strip()
    if text == "" or text.upper() in ("NA", "N/A", "NAN", "NULL", "NONE"):
        return None
    return text if is_number(text) and math.isfinite(float(text)) else None


def _constants(proposal, columns, plan) -> dict:
    proposal, problems = normalize_proposal(proposal, columns)
    plan.issues += problems
    out = {}
    for change in proposal.changes:
        if change.field in PER_ROW:
            continue                                   # these come from the data table
        value = "" if change.new_value is None else str(change.new_value).strip()
        if not value:
            continue
        if change.field in out and out[change.field] != value:
            plan.warnings.append(f"The proposal gives {change.field} two values ({out[change.field]!r}, "
                                 f"{value!r}); using the first.")
            continue
        out.setdefault(change.field, value)
    return out


def vocabulary(kb_path) -> dict:
    """Values the (real) OPKC KB uses for its categorical columns, to spot a drifting spelling. {} if unreadable."""
    try:
        df = pd.read_csv(kb_path, dtype=str, keep_default_na=False, usecols=lambda c: c in VOCAB_COLUMNS)
    except (OSError, ValueError):
        return {}
    return {c: set(df[c].unique()) - {""} for c in df.columns}


def build_plan(proposal, record, data_root, columns, kb_df=None, allow_preview=True, vocab=None) -> RowPlan:
    """The rows an approved recruit would add. Pure: reads files, writes nothing.
    vocab = vocabulary(real KB): a value outside it is a warning, not an error (a curator may extend it)."""
    paper = record.get("paper") or {}
    plan = RowPlan(paper=paper.get("doi") or record.get("paper_id") or "?", doi=paper.get("doi"))
    if proposal.action != "recruit":
        plan.issues.append(f"Only a recruit adds rows (action is {proposal.action}).")
        return plan
    consts = _constants(proposal, columns, plan)
    ignored = sorted({c.field for c in normalize_proposal(proposal, columns)[0].changes} & PER_ROW)
    if ignored:
        plan.notes.append(f"{', '.join(ignored)} come from the data table, not from the proposal's example values.")
    # identity of the study
    plan.study_id = consts.pop("StudyID", None) or proposal.study_id or paper.get("doi")
    if "StudyID" not in {c.field for c in normalize_proposal(proposal, columns)[0].changes}:
        plan.notes.append(f"StudyID not given by the proposal: using {plan.study_id!r} "
                          f"(the screener's own study identifier).")
    plan.doi = consts.pop("DOI", None) or paper.get("doi")
    consts.update(StudyID=plan.study_id, DOI=plan.doi)
    plan.constants = {k: v for k, v in consts.items() if v}
    # the data
    series, skipped = tabular_series(record)
    if not series:
        plan.issues.append("No verified tabular data source with a mapped individual-id, time and measurement"
                           + (f" (found only: {', '.join(sorted(set(skipped)))})." if skipped else "."))
        return plan
    if len(series) > 1:
        names = [f"{(s.get('location') or {}).get('file', '?').rsplit('/', 1)[-1]}:{(s['columns'] or {}).get('measurement')}"
                 for s in series]
        plan.issues.append(f"{len(series)} distinct data series ({'; '.join(names[:6])}). The proposal does not say "
                           f"how each maps to OPKC rows (biomarker, sample source, infection): a curator must decide.")
        return plan
    df, info = _load_series(series[0], record.get("paper_id", ""), data_root, allow_preview, plan)
    plan.series = info
    if df is None:
        return plan
    missing = [c for c in (info["id_col"], info["time_col"], info["value_col"]) if c not in df.columns]
    if missing:
        plan.issues.append(f"The table has no column {missing} (it has {list(df.columns)[:12]}).")
        return plan
    # rows
    rows, dropped = [], {"no_id": 0, "bad_time": 0, "bad_value": 0}
    blank = {c: "" for c in columns}
    for _, r in df.iterrows():
        ident, t, v = str(r[info["id_col"]]).strip(), _number(r[info["time_col"]]), _number(r[info["value_col"]])
        if not ident or ident.upper() in ("NA", "NAN"):
            dropped["no_id"] += 1
        elif t is None:
            dropped["bad_time"] += 1
        elif v is None:
            dropped["bad_value"] += 1
        else:
            row = dict(blank)
            row.update({k: val for k, val in plan.constants.items() if k in row})
            row.update(IndivID=ident, GlobalIndivID=f"{plan.study_id}_{ident}", TimeDays=t, BiomarkerQuantity=v)
            rows.append(row)
    plan.rows = rows
    if any(dropped.values()):
        plan.notes.append("Rows skipped: " + ", ".join(f"{n} with {k.replace('_', ' ')}" for k, n in dropped.items() if n))
    plan.notes.append(f"{info['time_col']!r} is taken as days: the screener's mapping gives no unit.")
    if not rows:
        plan.issues.append("No usable rows: every row lacked an id, a numeric time or a numeric measurement.")
        return plan
    ids = {r["IndivID"] for r in rows}
    if NOT_AN_INDIVIDUAL.search(info["id_col"]):
        plan.warnings.append(f"The individual-id column {info['id_col']!r} is named like a pathogen attribute, "
                             f"not a participant (values like {sorted(ids)[:3]}): the screener's column mapping "
                             f"looks wrong.")
    elif info["rows_source"] == "full_file" and len(ids) < MIN_IDS_WARN and len(rows) > MANY_ROWS:
        plan.warnings.append(f"Only {len(ids)} distinct individual id(s) over {len(rows)} rows "
                             f"({sorted(ids)[:3]}): check that {info['id_col']!r} really identifies individuals.")
    for col, allowed in (vocab or {}).items():
        value = plan.constants.get(col)
        if value and allowed and value not in allowed:
            plan.warnings.append(f"{col} {value!r} is not a value the OPKC KB uses (e.g. "
                                 f"{', '.join(repr(v) for v in sorted(allowed, key=len)[:4])}): check the spelling, "
                                 f"or add it deliberately.")
    # essential columns must all be filled (what the schema says a row needs)
    try:
        needed = essential_columns(load_schema(), list(columns))
    except (FileNotFoundError, ValueError, json.JSONDecodeError):
        needed = []
    empty = [c for c in needed if not rows[0].get(c)]
    if empty:
        plan.issues.append(f"Essential column(s) with no value: {', '.join(empty)}. The proposal must give them "
                           f"(with evidence) before rows can be added.")
    # already in the KB?
    if kb_df is not None and len(kb_df):
        same = (kb_df["DOI"] == plan.doi) | (kb_df["StudyID"] == plan.study_id)
        if same.any():
            plan.issues.append(f"The KB already has {int(same.sum())} row(s) for this DOI/StudyID. "
                               f"Adding more would duplicate them.")
    return plan


# ------------------------------------------------------------ applying
def apply_plan(plan: RowPlan, backup_dir=None) -> dict:
    """Append the planned rows to the KB. Raises ValueError (KB untouched) when the plan is not applicable.
    Returns what changed: counts, file hashes, the backup taken first."""
    if not plan.ok:
        raise ValueError("Plan is not applicable: " + "; ".join(plan.issues or ["no rows"]))
    path = settings.kb_path()
    df = database.load_kb()
    same = (df["DOI"] == plan.doi) | (df["StudyID"] == plan.study_id)
    if same.any():                                    # the KB may have changed since the plan was built
        raise ValueError(f"The KB now has {int(same.sum())} row(s) for this DOI/StudyID; not adding duplicates.")
    new = pd.DataFrame(plan.rows, columns=list(df.columns), dtype=str).fillna("")
    before_sha = _sha256_file(path)
    backup = None
    if backup_dir:
        Path(backup_dir).mkdir(parents=True, exist_ok=True)
        stamp = re.sub(r"[^A-Za-z0-9]+", "_", plan.paper)[:60]
        backup = Path(backup_dir) / f"opkc_before_{stamp}_{before_sha[:10]}.csv"
        shutil.copy2(path, backup)
    database.save_kb(pd.concat([df, new], ignore_index=True))
    after = database.load_kb()
    ok = (len(after) == len(df) + len(new)
          and after.iloc[: len(df)].equals(df) and after.iloc[len(df):].reset_index(drop=True).equals(new))
    if not ok:
        if backup:
            shutil.copy2(backup, path)
        raise RuntimeError("Read-back check failed after writing the KB" + ("; restored from backup." if backup else "."))
    return {"rows_added": len(new), "rows_before": len(df), "rows_after": len(after),
            "kb_sha256_before": before_sha, "kb_sha256_after": _sha256_file(path),
            "backup": str(backup) if backup else None}
