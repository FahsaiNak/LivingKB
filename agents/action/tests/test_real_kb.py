"""The agent's data layer and validation against the REAL OPKC KB and schema.

No model and no langgraph needed. Read-only tests use the real files in place;
tests that edit use a private copy (kb_copy). Expectations are derived from the
data itself (real_df), never hard-coded, so they survive the KB growing.
Skipped when data/kb/opkc.csv or ../KB/opkc/schema.json are not there.
"""
import json
import time
from types import SimpleNamespace as NS

import pandas as pd
import pytest

from agent import checks, columns, database as db, settings

PAPER = "Participants provided a nasal swab on each study day and viral load was measured."
QUOTE = "viral load was measured"


# ------------------------------------------------------------ helpers
def _prop(action="revise", **kw):
    ev = NS(evidence_id="e1", claim="c", quote=QUOTE, tool_call_id=None)
    return NS(**{"action": action, "evidence": [ev], "changes": [], "target_rows": [],
                 "source_doi": None, "study_id": None, **kw})


def _change(field, old, new):
    return NS(field=field, old_value=old, new_value=new, evidence_ids=["e1"])


def _row(real_df):
    row = db.find_unique_row(real_df)
    return row, NS(match=db.identity_match(row))


# ------------------------------------------------------------ the data and schema themselves
def test_the_kb_has_the_columns_the_code_depends_on(real_df):
    need = {"StudyID", "DOI", "Pathogen", "GlobalIndivID", "IndivID", "TimeDays", "BiomarkerQuantity"}
    assert need <= set(real_df.columns) and len(real_df) > 0


def test_every_schema_field_and_csv_column_is_in_the_mapping(real_df, real_env):
    """Drift guard: fails (with the fix) when the schema or the CSV gains a column."""
    schema_fields = set(columns.load_schema()["fields"])
    assert not schema_fields - set(columns.SCHEMA_TO_CSV), \
        f"add to agent/columns.py SCHEMA_TO_CSV: {sorted(schema_fields - set(columns.SCHEMA_TO_CSV))}"
    mapped = {c for cols in columns.SCHEMA_TO_CSV.values() for c in cols}
    assert not mapped - set(real_df.columns), f"mapped but not in the CSV: {sorted(mapped - set(real_df.columns))}"
    unknown = set(real_df.columns) - mapped - set(columns.CSV_ONLY)
    assert not unknown, f"CSV columns the agent does not know (add to SCHEMA_TO_CSV or CSV_ONLY): {sorted(unknown)}"


def test_numeric_columns_follow_the_schema_types(real_df, real_env):
    for field, spec in columns.load_schema()["fields"].items():
        if spec["type"] == "number":
            assert set(columns.SCHEMA_TO_CSV[field]) <= columns.NUMERIC_COLUMNS, field
    assert columns.NUMERIC_COLUMNS <= set(real_df.columns)


def test_annotated_schema_tells_the_agent_the_csv_names_and_values(real_df, real_env):
    annotated = columns.annotate_schema(columns.load_schema(), db.load_kb())
    assert annotated["fields"]["TimeDays"]["csv_columns"] == ["TimeDays"]
    assert annotated["fields"]["Symptoms1"]["csv_columns"][0] == "Symptoms1"
    assert set(annotated["fields"]["Units"]["observed_values"]) >= set(real_df["Units"].replace("", "(blank)").unique())
    assert len(json.dumps(annotated)) < 12000          # must fit a small model's context window


# ------------------------------------------------------------ tools: fast, compact, correct
def test_search_is_fast_and_returns_a_compact_summary(real_df, real_env):
    study = real_df["StudyID"].value_counts().idxmax()
    expected = int((real_df["StudyID"] == study).sum())
    start = time.time()
    out = db.search_kb(study)
    assert time.time() - start < 20                    # the old row-by-row search took ~22 s here
    assert out["total_matches"] >= expected
    assert any(g["StudyID"] == study and g["rows"] == expected for g in out["by_study"])
    assert len(out["sample_rows"]) <= 5 and len(json.dumps(out)) < 8000


def test_get_record_accepts_either_id_form_and_an_integer_time(real_df, real_env):
    row, _ = _row(real_df)
    time_arg = db.identity_match(row)["TimeDays"]          # "42" where the KB holds "42.0"
    for pid in (row["GlobalIndivID"], row["IndivID"]):
        out = db.get_record(patient_id=pid, study_id=row["StudyID"], time=time_arg)
        assert out["total_matches"] == 1
        assert out["rows"][0]["GlobalIndivID"] == row["GlobalIndivID"]


def test_get_record_without_arguments_does_not_dump_the_kb(real_env):
    assert "error" in db.get_record()


def test_duplicate_counts_match_an_independent_count(real_df, real_env):
    study = real_df["StudyID"].value_counts().index[1]
    doi = real_df.loc[real_df["StudyID"] == study, "DOI"].iloc[0]
    assert db.count_duplicates(doi=doi) == int((real_df["DOI"] == doi).sum())
    assert db.count_duplicates(study_id=study) == int((real_df["StudyID"] == study).sum())
    assert len(json.dumps(db.duplicate_summary(doi=doi))) < 8000


# ------------------------------------------------------------ saving never damages the file
def test_a_save_round_trip_is_byte_identical(tmp_path, monkeypatch, real_kb_path):
    copy = tmp_path / "opkc.csv"
    copy.write_bytes(real_kb_path.read_bytes())
    monkeypatch.setenv("OPKC_KB_PATH", str(copy))
    db.save_kb(db.load_kb())
    assert copy.read_bytes() == real_kb_path.read_bytes()


def test_save_keeps_the_files_own_line_endings(tmp_path, monkeypatch):
    """pandas writes CRLF on Windows; the KB is LF. A save must not rewrite every line."""
    for terminator in (b"\n", b"\r\n"):
        path = tmp_path / f"kb{len(terminator)}.csv"
        path.write_bytes(b"StudyID,DOI" + terminator + b"A,10.1/x" + terminator)
        monkeypatch.setenv("OPKC_KB_PATH", str(path))
        db.save_kb(db.load_kb())
        data = path.read_bytes()
        assert data == b"StudyID,DOI" + terminator + b"A,10.1/x" + terminator


# ------------------------------------------------------------ validation on real rows
def test_a_revise_written_with_schema_names_validates(real_df, real_env):
    row, target = _row(real_df)
    p = _prop(target_rows=[target], changes=[_change("Biomarker Quantity", row["BiomarkerQuantity"], "99.5")])
    assert checks.validate(p, PAPER) == ([], [])


def test_old_values_compare_as_numbers_in_numeric_columns(real_df, real_env):
    row, target = _row(real_df)
    value = row["BiomarkerQuantity"]
    same_number = value + ("0" if "." in value else ".0")          # '1.5' -> '1.50', '1' -> '1.0'
    p = _prop(target_rows=[target], changes=[_change("Biomarker Quantity", same_number, "99.5")])
    assert checks.validate(p, PAPER)[0] == []


def test_a_no_op_revise_is_rejected_with_guidance(real_df, real_env):
    """new_value equal to the current KB value is not a revision."""
    row, target = _row(real_df)
    same = row["BiomarkerQuantity"]
    p = _prop(target_rows=[target], changes=[_change("Biomarker Quantity", same, same)])
    errors, _ = checks.validate(p, PAPER)
    assert any("no-op" in e and "no_action" in e for e in errors)


def test_get_record_hands_the_agent_a_revise_target_and_current_values(real_df, real_env):
    """get_opkc_record returns a ready-to-use target and the real current values,
    so a revise can be built without guessing identifiers or old values."""
    row = db.find_unique_row(real_df)
    out = db.get_record(study_id=row["StudyID"], patient_id=row["GlobalIndivID"],
                        time=db.identity_match(row)["TimeDays"])
    assert out["total_matches"] >= 1
    r0 = out["rows"][0]
    target = r0["revise_target"]
    assert target["StudyID"] == row["StudyID"] and target["GlobalIndivID"] == row["GlobalIndivID"]
    # The target actually addresses the row, and old_value taken from it validates.
    p = _prop(target_rows=[NS(match=target)],
              changes=[_change("Biomarker Quantity", r0["BiomarkerQuantity"], db.bump(r0["BiomarkerQuantity"]))])
    assert checks.validate(p, PAPER)[0] == []


def test_a_stale_old_value_is_rejected_with_what_the_kb_holds(real_df, real_env):
    row, target = _row(real_df)
    p = _prop(target_rows=[target], changes=[_change("Biomarker Quantity", "0.001", "99.5")])
    errors, _ = checks.validate(p, PAPER)
    assert len(errors) == 1
    assert errors[0].startswith(
        f"Change to BiomarkerQuantity: old_value '0.001' does not match the KB value "
        f"'{row['BiomarkerQuantity']}'.")
    assert f"Set old_value to '{row['BiomarkerQuantity']}'" in errors[0]   # tells the agent the fix


def test_unknown_and_ambiguous_columns_are_rejected_with_help(real_df, real_env):
    _, target = _row(real_df)
    unknown = checks.validate(_prop(target_rows=[target], changes=[_change("Biomarker Qty", "1", "2")]), PAPER)[0]
    assert unknown[0].startswith("Unknown KB column: Biomarker Qty") and "BiomarkerQuantity" in unknown[0]
    ambiguous = checks.validate(_prop(target_rows=[target], changes=[_change("Symptoms", "", "cough")]), PAPER)[0]
    assert "Symptoms1" in ambiguous[0] and "Name the exact one" in ambiguous[0]


def test_a_target_spanning_different_values_gives_one_clear_error(real_df, real_env):
    """A revise whose target holds different values for the field should produce ONE
    actionable error, not one mismatch per row (the cartesian flood)."""
    study = real_df["StudyID"].value_counts().idxmax()
    col = "BiomarkerQuantity"
    sub = real_df[real_df["StudyID"] == study]
    # find an individual with several distinct numeric values but a small row count
    gid = None
    for cand, g in sub.groupby("GlobalIndivID"):
        nums = {v for v in g[col] if v not in ("", "Neg", "Pos")}
        if len(g) <= settings.max_rows_per_target() and len(nums) > 1:
            gid = cand
            break
    if gid is None:
        import pytest
        pytest.skip("no suitable multi-value individual in the real KB")
    target = NS(match={"StudyID": study, "Patient Identifier": gid})
    p = _prop(target_rows=[target], changes=[_change("Biomarker Quantity", "40.0", "35")])
    errors, _ = checks.validate(p, PAPER)
    assert len(errors) == 1
    assert "different values" in errors[0] and "single row" in errors[0].lower()


def test_an_over_broad_target_is_rejected(real_df, real_env):
    broad = NS(match={"Pathogen": real_df["Pathogen"].value_counts().idxmax()})
    errors, _ = checks.validate(_prop(target_rows=[broad], changes=[_change("Units", "x", "y")]), PAPER)
    assert any("selects" in e and f"limit {settings.max_rows_per_target()}" in e for e in errors)


def test_non_numeric_biomarker_quantity_is_a_warning_not_an_error(real_df, real_env):
    """BiomarkerQuantity legitimately holds 'Neg'/'Pos', so a qualitative value only warns."""
    row, target = _row(real_df)
    p = _prop(target_rows=[target], changes=[_change("Biomarker Quantity", row["BiomarkerQuantity"], "Neg")])
    errors, warnings = checks.validate(p, PAPER)
    assert errors == [] and any("BiomarkerQuantity is usually a number" in w for w in warnings)


def test_non_numeric_value_for_a_strictly_numeric_column_is_blocked(real_df, real_env):
    """TimeDays is strictly numeric in the KB, so a non-number must be rejected."""
    row, target = _row(real_df)
    p = _prop(target_rows=[target], changes=[_change("Time", row["TimeDays"], "soon")])
    errors, _ = checks.validate(p, PAPER)
    assert any("TimeDays" in e and "NUMBER field" in e for e in errors)


def test_recruit_of_a_paper_in_the_kb_is_rejected_and_missing_essentials_warn(real_df, real_env):
    known_doi = real_df["DOI"].iloc[0]
    n = int((real_df["DOI"] == known_doi).sum())
    p = _prop("recruit", changes=[_change("Pathogen", None, "Influenza")], source_doi=known_doi)
    errors, warnings = checks.validate(p, PAPER)
    assert any(f"RECRUIT rejected: the KB already holds {n} row" in e for e in errors)
    assert any("essential" in w and "TimeDays" in w and "IndivID" in w for w in warnings)
    fresh = _prop("recruit", changes=[_change("Pathogen", None, "Influenza")], source_doi="10.0000/not-in-the-kb")
    assert not any("already holds" in e for e in checks.validate(fresh, PAPER)[0])


# ------------------------------------------------------------ applying edits (on a copy)
def test_a_revise_changes_exactly_one_cell_and_the_rest_is_byte_identical(real_df, kb_copy):
    row, target = _row(real_df)
    new = db.bump(row["BiomarkerQuantity"])
    db.apply_proposal(_prop(target_rows=[target], changes=[_change("Biomarker Quantity", row["BiomarkerQuantity"], new)]))

    before, after = kb_copy.original.read_bytes().split(b"\n"), kb_copy.path.read_bytes().split(b"\n")
    assert len(before) == len(after) and sum(a != b for a, b in zip(before, after)) == 1
    assert (b"\r\n" in kb_copy.path.read_bytes()) == (b"\r\n" in kb_copy.original.read_bytes())  # line endings preserved
    diff = db.diff_kb(kb_copy.original, kb_copy.path)
    assert diff["changed_cells"] == 1 and diff["rows_before"] == diff["rows_after"] == len(real_df)
    assert diff["examples"][0] | {"row": None} == {"row": None, "StudyID": row["StudyID"],
                                                  "column": "BiomarkerQuantity", "old": row["BiomarkerQuantity"], "new": new}


def test_a_stale_old_value_is_refused_at_apply_and_the_file_is_untouched(real_df, kb_copy):
    row, target = _row(real_df)
    before = kb_copy.sha()
    with pytest.raises(ValueError, match="Concurrent change detected"):
        db.apply_proposal(_prop(target_rows=[target], changes=[_change("Biomarker Quantity", "0.001", "99.5")]))
    assert kb_copy.sha() == before


def test_an_over_broad_target_is_refused_at_apply(real_df, kb_copy):
    pathogen = real_df["Pathogen"].value_counts().idxmax()
    before = kb_copy.sha()
    with pytest.raises(ValueError, match="selects"):
        db.apply_proposal(_prop(target_rows=[NS(match={"Pathogen": pathogen})],
                                changes=[_change("Units", real_df["Units"].iloc[0], "x")]))
    assert kb_copy.sha() == before


def test_clearing_a_value_writes_a_blank_not_the_word_none(real_df, kb_copy):
    candidates = real_df[real_df["SampleMethod"] != ""]
    try:
        row = db.find_unique_row(candidates)
    except LookupError:
        pytest.skip("no uniquely identifiable row with a SampleMethod to clear in the real KB")
    target = NS(match=db.identity_match(row))
    db.apply_proposal(_prop(target_rows=[target], changes=[_change("Sample Method", row["SampleMethod"], None)]))
    after = pd.read_csv(kb_copy.path, dtype=str, keep_default_na=False)
    mask = (after["GlobalIndivID"] == row["GlobalIndivID"]) & (after["TimeDays"] == row["TimeDays"])
    assert after.loc[mask, "SampleMethod"].tolist() == [""]
