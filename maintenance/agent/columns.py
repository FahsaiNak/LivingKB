"""One vocabulary for the agent: the schema's field names vs the CSV's column names.

The published schema names fields for people ("Time", "Patient Identifier");
the KB CSV uses its own column names (TimeDays, GlobalIndivID). The agent reads
the schema but must edit the CSV, so everything it proposes is translated here,
deterministically, before it is validated or applied.

ASSUMPTION to confirm with the KB owners: "Patient Identifier" -> GlobalIndivID
(unique across the KB, "<StudyID>_<IndivID>"). IndivID is only unique per study.
"""
import difflib
import json
import math
import re
from types import SimpleNamespace

from agent import settings

# schema field -> CSV column(s). More than one column = the agent must pick one.
SCHEMA_TO_CSV = {
    "Pathogen": ["Pathogen"],
    "Time": ["TimeDays"],
    "Biomarker Quantity": ["BiomarkerQuantity"],
    "Biomarker": ["Biomarker"],
    "Assay Type": ["AssayType"],
    "Units": ["Units"],
    "DOI": ["DOI"],
    "Patient Identifier": ["GlobalIndivID"],
    "Patient Species": ["IndivSpecies"],
    "StudyID": ["StudyID"],
    "InfectionID": ["InfectionID"],
    "Sample Source": ["SampleSource"],
    "Sample Method": ["SampleMethod"],
    "Assay Targets": ["AssayTargets"],
    "Reagent System": ["ReagentSystem"],
    "Readout Platform": ["ReadoutPlatform"],
    "LOD min": ["LOD_min"],
    "LOD max": ["LOD_max"],
    "BelowLOD": ["BelowLOD"],
    "Age": ["AgeRng1", "AgeRng2"],
    "Symptoms": [f"Symptoms{i}" for i in range(1, 5)],
    "Treatments": [f"Treatment{i}" for i in range(1, 5)],
    "Comorbidities": [f"Comorbidity{i}" for i in range(1, 5)],
    "Hospitalization": ["Hospitalized"],
    "Pathogen Subtype": ["PathogenSubtype"],
}

# CSV columns the schema does not describe (identifiers and unit conversion helpers).
CSV_ONLY = ["IndivID", "GlobalInfectionID", "SampleID", "GlobalSampleID",
            "GEml_conversion_intercept", "GEml_conversion_slope"]

# Columns the schema declares as numbers (plus the conversion factors).
NUMERIC_COLUMNS = {"TimeDays", "BiomarkerQuantity", "LOD_min", "LOD_max", "AgeRng1", "AgeRng2",
                   "GEml_conversion_intercept", "GEml_conversion_slope"}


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
    return _clone(proposal, target_rows=targets, changes=changes), list(dict.fromkeys(problems))


def annotate_schema(schema, df, max_values=30):
    """The schema plus what the agent needs to use it: the CSV column behind each
    field and the values actually present (so it matches the KB's vocabulary)."""
    out = {"name": schema.get("name"), "row_granularity": schema.get("row_granularity"),
           "note": "Propose changes using the csv_columns names. Match existing values exactly.",
           "fields": {}, "csv_only_columns": [c for c in CSV_ONLY if c in df.columns]}
    for field, spec in schema.get("fields", {}).items():
        cols = [c for c in SCHEMA_TO_CSV.get(field, [field]) if c in df.columns]
        entry = {**spec, "csv_columns": cols}
        if len(cols) == 1:
            counts = df[cols[0]].value_counts()
            if len(counts) <= max_values:
                entry["observed_values"] = {(v or "(blank)"): int(n) for v, n in counts.items()}
            else:
                entry["distinct_values"] = int(len(counts))
        out["fields"][field] = entry
    return out
