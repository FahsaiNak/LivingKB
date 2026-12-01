"""Canonical OPKC columns and legacy input names from the shared field contract."""
import difflib
import json
import math
import re
from types import SimpleNamespace

from agent import settings

# Canonical names are emitted; old human-readable proposal names remain accepted.
_SHARED_SCHEMA = json.loads(settings.DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
SCHEMA_TO_CSV = {
    **_SHARED_SCHEMA['legacy_field_names'],
    **{name: [name] for name in _SHARED_SCHEMA['fields']},
}
# LivingKB workflow columns (schema.json workflow_fields): provenance the application writes itself.
# Agents never propose values for them.
WORKFLOW_COLUMNS = [name for name in _SHARED_SCHEMA.get('workflow_fields', {}) if not name.startswith('_')]
CSV_ONLY = list(WORKFLOW_COLUMNS)
NUMERIC_COLUMNS = {name for name, spec in _SHARED_SCHEMA['fields'].items()
                   if spec['type'] == 'number'}


def _key(name):
    return re.sub(r"[\s_\-]+", "", str(name)).lower()


def load_schema():
    return json.loads(settings.schema_path().read_text(encoding="utf-8"))


def is_number(value):
    try:
        return math.isfinite(float(str(value)))
    except (TypeError, ValueError):
        return False


def values_equal(a, b, numeric=False):
    """Cell comparison. Strings are exact ("Human" != "human"); numeric columns
    compare as numbers, so "42" equals "42.0"."""
    sa = "" if a is None else str(a)
    sb = "" if b is None else str(b)
    if sa == sb:
        return True
    return numeric and is_number(sa) and is_number(sb) and float(sa) == float(sb)


def resolve_column(name, columns):
    """Return (csv_column, None) or (None, problem). Accepts CSV names, schema
    names, and spacing/case variants ("Time Days", "patient identifier")."""
    columns = list(columns)
    if name in columns:
        return name, None
    by_key = {_key(c): c for c in columns}
    if _key(name) in by_key:
        return by_key[_key(name)], None
    schema_by_key = {_key(s): s for s in SCHEMA_TO_CSV}
    if _key(name) in schema_by_key:
        schema_name = schema_by_key[_key(name)]
        present = [c for c in SCHEMA_TO_CSV[schema_name] if c in columns]
        if len(present) == 1:
            return present[0], None
        if len(present) > 1:
            return None, (f"Ambiguous KB column: '{name}' maps to several columns "
                          f"({', '.join(present)}). Name the exact one.")
    close = difflib.get_close_matches(str(name), columns + list(SCHEMA_TO_CSV), n=3, cutoff=0.5)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    return None, f"Unknown KB column: {name}.{hint} Valid columns: {', '.join(columns)}."


def essential_columns(schema, columns):
    """CSV columns behind the schema's 'essential' fields."""
    out = []
    for field, spec in schema.get("fields", {}).items():
        if spec.get("tier") == "essential":
            out += [c for c in SCHEMA_TO_CSV.get(field, [field]) if c in columns]
    return out


def column_types(schema=None) -> dict:
    """CSV column -> schema type ('number', 'string', 'boolean'). The declared type
    is the rule a proposed value must obey for that metric."""
    schema = schema or load_schema()
    out = {}
    for field, spec in schema.get("fields", {}).items():
        t = spec.get("type")
        for col in SCHEMA_TO_CSV.get(field, [field]):
            out[col] = t
    return out


# Values a boolean column may hold, beyond blank. Kept generous because the KB mixes styles.
BOOLEAN_VALUES = {"true", "false", "yes", "no", "0", "1", "t", "f", "y", "n",
                  "unspecified", "unknown", "na"}


def _clone(obj, **updates):
    if hasattr(obj, "model_copy"):
        return obj.model_copy(update=updates)
    return SimpleNamespace(**{**vars(obj), **updates})


def normalize_proposal(proposal, columns):
    """Rewrite change fields and target-match keys to CSV column names.
    Returns (proposal, problems); unresolvable names are left as they were."""
    problems, targets, changes = [], [], []
    for t in proposal.target_rows:
        match = {}
        for key, value in t.match.items():
            col, problem = resolve_column(key, columns)
            if problem:
                problems.append(f"Target match: {problem}")
            match[col or key] = value
        targets.append(_clone(t, match=match))
    for c in proposal.changes:
        col, problem = resolve_column(c.field, columns)
        if problem:
            problems.append(problem)
        changes.append(_clone(c, field=col or c.field))
    if proposal.action == "recruit" and "GlobalIndivID" in columns:
        changes, id_problems = _derive_individual_id(changes)
        problems += id_problems
    return _clone(proposal, target_rows=targets, changes=changes), list(dict.fromkeys(problems))


def _derive_individual_id(changes):
    """OPKC's study-scoped ID, derived from source-backed local identity changes."""
    ids = {c.field: c for c in changes if c.field in ("StudyID", "IndivID", "GlobalIndivID")}
    if len(ids) != sum(c.field in ids for c in changes):
        return changes, ["Recruit must supply only one change per identifier field."]
    parts = [ids.get(name) for name in ("StudyID", "IndivID")]
    if any(c is None or c.new_value is None or
           str(c.new_value).strip().lower() in ("", "<na>", "nan") for c in parts):
        return changes, (["GlobalIndivID requires both StudyID and IndivID."]
                         if "GlobalIndivID" in ids else [])
    expected = str(parts[0].new_value) + "_" + str(parts[1].new_value)
    if "GlobalIndivID" in ids:
        if ids["GlobalIndivID"].new_value != expected:
            return changes, [f"GlobalIndivID must equal {expected!r} from StudyID and IndivID."]
        # A derived ID always carries evidence for both input components.
        changes = [c for c in changes if c.field != "GlobalIndivID"]
    evidence_ids = list(dict.fromkeys(e for c in parts for e in c.evidence_ids))
    derived = _clone(parts[1], field="GlobalIndivID", old_value=None,
                     new_value=expected, evidence_ids=evidence_ids)
    return changes + [derived], []


def annotate_schema(schema, df, max_values=15):
    """The schema plus what the agent needs to use it: the CSV column behind each
    field and the values actually present (so it matches the KB's vocabulary)."""
    out = {"name": schema.get("name"), "row_granularity": schema.get("row_granularity"),
           "note": "Use canonical csv_columns. Call get_opkc_schema with fields for definitions, evidence requirements and derivation rules.",
           "version": schema.get("version"), "fields": {}, "csv_only_columns": [c for c in CSV_ONLY if c in df.columns]}
    for field, spec in schema.get("fields", {}).items():
        cols = [c for c in SCHEMA_TO_CSV.get(field, [field]) if c in df.columns]
        # Full vocabulary is available by field through get_opkc_schema. Keep
        # the default overview small enough for the existing model context budget.
        keys = ("tier", "type", "unit")
        entry = {k: spec[k] for k in keys if k in spec}
        entry["csv_columns"] = cols
        if len(cols) == 1:
            counts = df[cols[0]].value_counts()
            if len(counts) <= max_values:
                entry["observed_values"] = {(v or "(blank)"): int(n) for v, n in counts.items()}
            else:
                entry["distinct_values"] = int(len(counts))
        out["fields"][field] = entry
    return out
