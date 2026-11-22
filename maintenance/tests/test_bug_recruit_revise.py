"""Bug-condition exploration tests for the `kb-agent-recruit-revise-failures` bugfix spec.

These tests surface the counterexamples that prove the two reproducible failures exist on
the CURRENT (unfixed) maintenance agent. They are intentionally assertions on the buggy
behaviour, so they PASS on unfixed code (each assertion documents a defect that is present);
after the fix they become the regression guard (task 6 re-runs them).

Everything is deterministic and in-memory. The real KB CSV
(`maintenance/data/kb/opkc.csv`) is NEVER touched: Case B uses a private temp-dir KB wired
through `OPKC_KB_PATH`/`OPKC_SCHEMA_PATH`, Case A exercises `checks.validate` /
`prune_unverifiable_evidence` directly against an in-memory `record` + paper text.

Counterexamples reproduced here (see .kiro/specs/kb-agent-recruit-revise-failures):
  - Case A   (root cause 1-3): per-row recruit changes carrying only unfindable paper
             quotes are pruned, then validate warns "RECRUIT does not set essential
             column(s): ... TimeDays, BiomarkerQuantity ...".
  - Case A.2 (expected 2.1/2.2): after the fix LIGHT_SCHEMA carries an optional
             `evidence_tool_call_id` string (not required) and light.to_proposal builds an
             Evidence with that tool_call_id, so a verified data-source value can be backed
             by a verifying tool id instead of an unfindable paper quote.
  - Case B.1 (root cause 5):   a REVISE whose stored value is '0.0' with new_value='0' is a
             no-op under columns.values_equal numeric comparison.
  - Case B.2 (root cause 6):   a REVISE whose single target matches rows holding different
             values is rejected ("targeted rows hold different values" / "old_value does not
             match").
"""
import os
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from agent import checks, columns, light
from agent.models import Evidence

# ----------------------------------------------------------------------------------------
# Shared builders (mirror the shapes used by tests/test_checks.py and agent/light.py)
# ----------------------------------------------------------------------------------------
SCHEMA_SRC = Path(__file__).resolve().parents[1] / "schemas" / "opkc_schema.json"

# The paper prose the screener stored. It contains the per-STUDY constants verbatim, but
# NOT the per-ROW numbers (TimeDays / BiomarkerQuantity / GlobalIndivID), exactly as in the
# real elife.81849 failure: the model quotes bare numbers the prose does not contain.
PAPER_A = (
    "## Methods\n"
    "We measured SARS-CoV-2 pathogen load in human participants by RT-qPCR, "
    "reported in log10(copies/mL).\n"
    "## Data availability\nThe per-participant time series are available in Supplementary Table S1.\n"
)

# A quote that is verbatim in PAPER_A (so it verifies) and names the per-study constants.
STUDY_QUOTE = "We measured SARS-CoV-2 pathogen load in human participants by RT-qPCR"


def ch(field, old, new, ids):
    return NS(field=field, old_value=old, new_value=new, evidence_ids=ids)


def ev(eid, quote=None, tool=None):
    return NS(evidence_id=eid, claim="c", quote=quote, tool_call_id=tool)


def prop(action, **kw):
    d = dict(action=action, changes=[], evidence=[], target_rows=[], source_doi=None, study_id=None)
    d.update(kw)
    return NS(**d)


def record_with_tool_log():
    """A screening record with an upstream tool_log, so prune/validate have a `record`.

    `locator-0-1` is a real (non-errored) upstream call; `locator-0-2` errored. This mirrors
    conftest.make_record so the evidence rules behave exactly as in production."""
    return {
        "record_id": "scr-A-1", "paper_id": "pA",
        "paper": {"doi": "10.7554/elife.TESTA"},
        "label": {"status": "DE", "rule": "R4"},
        "kb_match": None,
        "facts": {},
        "tool_log": [
            {"id": "locator-0-1", "agent": "locator", "tool": "find_data_links",
             "args": {}, "result": {"links": []}},
            {"id": "locator-0-2", "agent": "locator", "tool": "list_repo_files",
             "args": {}, "result": {"error": "not found"}},
        ],
    }


# ----------------------------------------------------------------------------------------
# A private, writable KB for the REVISE cases. The real CSV is never used.
# ----------------------------------------------------------------------------------------
# Columns match the real OPKC CSV header (see tests/fixtures/opkc_sample.csv). Only the few
# columns the REVISE cases read carry values.
KB_HEADER = (
    "StudyID,IndivID,GlobalIndivID,Pathogen,IndivSpecies,InfectionID,GlobalInfectionID,"
    "SampleID,GlobalSampleID,TimeDays,Symptoms1,Symptoms2,Symptoms3,Symptoms4,Comorbidity1,"
    "Comorbidity2,Comorbidity3,Comorbidity4,Treatment1,Treatment2,Treatment3,Treatment4,"
    "Hospitalized,SampleSource,SampleMethod,AgeRng1,AgeRng2,PathogenSubtype,AssayType,DOI,"
    "Biomarker,BiomarkerQuantity,BelowLOD,Units,GEml_conversion_intercept,"
    "GEml_conversion_slope,LOD_min,LOD_max,AssayTargets,ReagentSystem,ReadoutPlatform"
)


def _row(study, indiv, time, bq):
    """Build one CSV data row with only the columns the REVISE tests inspect set."""
    cells = {name: "" for name in KB_HEADER.split(",")}
    cells.update(StudyID=study, IndivID=indiv, GlobalIndivID=f"{study}_{indiv}",
                 Pathogen="SARS-CoV-2", IndivSpecies="Human", TimeDays=time, AssayType="RT-qPCR",
                 DOI=f"10.0000/{study.lower()}", Biomarker="pathogen load",
                 BiomarkerQuantity=bq, Units="log10(copies/mL)")
    return ",".join(cells[name] for name in KB_HEADER.split(","))


@pytest.fixture
def recruit_kb(tmp_path, monkeypatch):
    """A temp-dir KB (no rows for the Case-A paper) plus the real schema, so
    `kb_columns()` and `essential_columns(load_schema(), ...)` both resolve inside
    `checks.validate`. The real KB CSV is never used."""
    work = tmp_path / "recruit_work"
    (work / "data" / "kb").mkdir(parents=True)
    (work / "data" / "kb" / "opkc.csv").write_text(KB_HEADER + "\n")   # header only: no rows
    monkeypatch.delenv("OPKC_KB_PATH", raising=False)
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(SCHEMA_SRC))
    monkeypatch.chdir(work)
    return work


@pytest.fixture
def revise_kb(tmp_path, monkeypatch):
    """A temp-dir KB holding rows the two REVISE counterexamples need.

      B1_ONE: a single, uniquely identifiable row whose BiomarkerQuantity is stored '0.0'.
      B2_MANY: two rows sharing one GlobalIndivID+TimeDays key but holding DIFFERENT
               BiomarkerQuantity values, so one old->new edit cannot apply.
    """
    work = tmp_path / "revise_work"
    (work / "data" / "kb").mkdir(parents=True)
    rows = [
        # single row, stored BiomarkerQuantity exactly '0.0' (float/int no-op case)
        _row("B1ONE", "P1", "0", "0.0"),
        # two rows that the SAME (StudyID,GlobalIndivID,TimeDays) target would match, holding
        # different BiomarkerQuantity values -> differing-rows rejection
        _row("B2MANY", "P9", "3", "6.4"),
        _row("B2MANY", "P9", "3", "7.0"),
    ]
    (work / "data" / "kb" / "opkc.csv").write_text(KB_HEADER + "\n" + "\n".join(rows) + "\n")
    monkeypatch.delenv("OPKC_KB_PATH", raising=False)
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(SCHEMA_SRC))
    monkeypatch.chdir(work)
    return work


# ========================================================================================
# Case A — RECRUIT per-row essentials dropped, then the essentials warning (root causes 1-3)
# ========================================================================================
def test_case_a_recruit_per_row_dropped_then_essentials_warning(recruit_kb):
    """Per-row fields carry ONLY unfindable paper quotes, so they are pruned; validate then
    warns that TimeDays and BiomarkerQuantity (essential columns) are not set.

    This is the first failure's root cause: the model quotes the paper for bare per-row
    numbers, `quote_in_paper` cannot find them, `prune_unverifiable_evidence` drops those
    changes, and `validate` warns "RECRUIT does not set essential column(s): ...".
    """
    record = record_with_tool_log()

    # Per-study constants: evidenced by a quote that IS in the paper -> they survive pruning.
    study_ev = ev("ec", quote=STUDY_QUOTE)
    # Per-row fields: evidenced only by quotes of bare numbers that are NOT in the paper.
    row_ev = [
        ev("et", quote="The time point was 3 days after enrollment exactly."),
        ev("eb", quote="The biomarker quantity recorded was 6.4 log10 copies per mL."),
        ev("eg", quote="The global individual identifier assigned was STUDYX_P1 here."),
    ]
    proposal = prop(
        "recruit",
        evidence=[study_ev, *row_ev],
        changes=[
            ch("Pathogen", None, "SARS-CoV-2", ["ec"]),
            ch("Biomarker", None, "pathogen load", ["ec"]),
            ch("AssayType", None, "RT-qPCR", ["ec"]),
            ch("Units", None, "log10(copies/mL)", ["ec"]),
            ch("IndivSpecies", None, "Human", ["ec"]),
            ch("DOI", None, "10.7554/elife.TESTA", ["ec"]),
            # the per-row essentials, each backed only by an unfindable quote
            ch("TimeDays", None, "3", ["et"]),
            ch("BiomarkerQuantity", None, "6.4", ["eb"]),
            ch("GlobalIndivID", None, "STUDYX_P1", ["eg"]),
        ],
    )

    # 1) Confirm the paper-quote evidence for the per-row fields is NOT findable.
    assert not checks.quote_in_paper(row_ev[0].quote, PAPER_A)
    assert not checks.quote_in_paper(row_ev[1].quote, PAPER_A)
    assert not checks.quote_in_paper(row_ev[2].quote, PAPER_A)
    assert checks.quote_in_paper(STUDY_QUOTE, PAPER_A)

    # 2) Prune: the three per-row changes are dropped as unverifiable.
    pruned, warnings = checks.prune_unverifiable_evidence(proposal, PAPER_A, record)
    dropped_fields = {f for f in ("TimeDays", "BiomarkerQuantity", "GlobalIndivID")
                      if any(f in w and "could not be verified" in w for w in warnings)}
    assert dropped_fields == {"TimeDays", "BiomarkerQuantity", "GlobalIndivID"}
    surviving = {c.field for c in pruned.changes}
    assert "TimeDays" not in surviving and "BiomarkerQuantity" not in surviving
    assert {"Pathogen", "Biomarker", "AssayType", "Units", "IndivSpecies", "DOI"} <= surviving

    # 3) Validate the pruned proposal: the essentials warning names the dropped per-row cols.
    errors, warns = checks.validate(pruned, PAPER_A, record)
    essentials_warn = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials_warn, f"expected the essentials warning; got warnings={warns}"
    w = essentials_warn[0]
    # COUNTEREXAMPLE: TimeDays and BiomarkerQuantity are named as not set.
    assert "TimeDays" in w and "BiomarkerQuantity" in w, w
    assert "GlobalIndivID" in w, w


# ========================================================================================
# Case A.2 — the light single-call path can now cite a verifying tool id (expected 2.1/2.2)
#
# These two tests originally encoded the BUG (no tool-id field; to_proposal always set
# tool_call_id=None). After the Area A fix (tasks 3.2/3.3) they encode the EXPECTED, fixed
# contract: the light schema offers an optional `evidence_tool_call_id` and to_proposal
# carries it onto an Evidence, so a verified data-source value can be backed by a verifying
# tool id instead of an unfindable paper quote. They PASS on the fixed code.
# ========================================================================================
def test_case_a2_light_schema_has_tool_id_field():
    """LIGHT_SCHEMA now offers an OPTIONAL `evidence_tool_call_id` string alongside
    `evidence_quote`, so the model can cite a verified data-source tool_call_id in the light
    path. The field is optional: it must NOT appear in the schema's `required` list."""
    props = light.LIGHT_SCHEMA["properties"]
    assert "evidence_quote" in props
    # FIXED CONTRACT: a tool-id evidence field now exists in the flat schema...
    assert "evidence_tool_call_id" in props
    assert light.LIGHT_SCHEMA["properties"]["evidence_tool_call_id"]["type"] == "string"
    # ...and it is optional (only action/reasoning/confidence/evidence_quote are required).
    assert "evidence_tool_call_id" not in light.LIGHT_SCHEMA.get("required", [])


def test_case_a2_to_proposal_carries_tool_call_id():
    """light.to_proposal now builds an Evidence with the supplied `evidence_tool_call_id`, so
    a verified data-source value is backed by a verifying tool id. A quote-only decision still
    yields a quote-based Evidence (tool_call_id=None) exactly as before."""
    rec = {"paper_id": "pX", "record_id": "rX", "paper": {"doi": "10.1/x"}}

    # A decision supplying a real upstream tool id -> an Evidence carrying that tool_call_id.
    decision = {
        "action": "recruit", "reasoning": "new per-row data",
        "confidence": 0.8,
        "evidence_quote": "A sentence copied from the paper.",
        "evidence_tool_call_id": "locator-0-1",
        "changes": [{"field": "TimeDays", "new_value": "3"}],
    }
    p = light.to_proposal(decision, rec)
    assert p.evidence, "expected evidence to be built"
    # FIXED CONTRACT: some Evidence now carries the supplied tool_call_id.
    assert any(e.tool_call_id == "locator-0-1" for e in p.evidence)

    # A quote-only decision still yields a quote Evidence with tool_call_id=None (unchanged).
    quote_only = {
        "action": "recruit", "reasoning": "per-study constant",
        "confidence": 0.8,
        "evidence_quote": "A sentence copied from the paper.",
        "changes": [{"field": "Pathogen", "new_value": "SARS-CoV-2"}],
    }
    pq = light.to_proposal(quote_only, rec)
    assert pq.evidence, "expected quote-based evidence to be built"
    assert all(e.tool_call_id is None for e in pq.evidence)
    assert any(e.quote for e in pq.evidence)


# ========================================================================================
# Case B.1 — a '0.0' -> '0' REVISE is a no-op under columns.values_equal (root cause 5)
# ========================================================================================
def test_case_b1_values_equal_treats_zero_and_zero_point_zero_as_equal():
    """Direct check of the numeric-equality rule behind the no-op: '0' == '0.0'."""
    assert columns.values_equal("0", "0.0", numeric=True)
    assert columns.values_equal("0.0", "0", numeric=True)
    # strings-not-numeric: still unequal (the rule only applies to numeric columns)
    assert not columns.values_equal("0", "0.0", numeric=False)


def test_case_b1_revise_zero_point_zero_to_zero_is_rejected_as_no_op(revise_kb):
    """A REVISE targeting the single row whose BiomarkerQuantity is stored '0.0', proposing
    new_value='0', is rejected as a no-op because values_equal('0.0','0',numeric) is True."""
    proposal = prop(
        "revise",
        evidence=[ev("e1", quote=STUDY_QUOTE)],
        target_rows=[NS(match={"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"})],
        changes=[ch("BiomarkerQuantity", "0.0", "0", ["e1"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, None)
    # COUNTEREXAMPLE: the float/int reformat is reported as a no-op.
    assert any("no-op" in e and "BiomarkerQuantity" in e for e in errors), errors


# ========================================================================================
# Case B.2 — a single target matching rows with different values is rejected (root cause 6)
# ========================================================================================
def test_case_b2_revise_target_matching_differing_rows_is_rejected(revise_kb):
    """A REVISE whose single target (StudyID+GlobalIndivID+TimeDays) matches TWO rows holding
    different BiomarkerQuantity values ('6.4' and '7.0') is rejected: one old->new edit
    cannot apply to rows that hold different values."""
    proposal = prop(
        "revise",
        evidence=[ev("e1", quote=STUDY_QUOTE)],
        target_rows=[NS(match={"StudyID": "B2MANY", "GlobalIndivID": "B2MANY_P9", "TimeDays": "3"})],
        changes=[ch("BiomarkerQuantity", "6.4", "9.9", ["e1"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, None)
    # COUNTEREXAMPLE: either the differing-rows message or the old_value-mismatch message fires.
    assert any("hold different values" in e for e in errors) or \
        any("does not match the KB value" in e for e in errors), errors


# ========================================================================================
# TASK 2 — Preservation tests (behaviour OUTSIDE the bug condition must stay unchanged).
#
# Observation-first: every assertion below was written after running the UNFIXED code and
# recording what it actually does, so these tests PASS on the current code and become the
# regression guard after the fix. Each assertion is also scoped so it stays true after the
# planned fix: the fix (task 3.4) only NARROWS the RECRUIT-essentials warning, and only when
# BOTH a verified tabular source is present (`recruit.tabular_series(record)` non-empty) AND
# the per-study constants survive. Where an assertion about that warning would otherwise flip
# after the fix, it is scoped to the no-verified-source case (Preservation 1), which the fix
# leaves byte-for-byte identical.
#
# The real KB CSV (maintenance/data/kb/opkc.csv) is NEVER touched: every case runs against a
# temp-dir KB wired through OPKC_KB_PATH/OPKC_SCHEMA_PATH, or against checks.validate with an
# in-memory record. Guards bugfix.md requirements 3.1-3.6.
# ========================================================================================
import copy
import json

import pandas as pd

from agent import corpus, recruit
from agent.database import kb_columns
from agent.models import Evidence, FieldChange, KBChangeProposal

FIXTURES_SCREENING = Path(__file__).parent / "fixtures" / "screening_outputs"

# The nine CSV columns behind the schema's "essential" fields (see schemas/opkc_schema.json
# resolved through columns.SCHEMA_TO_CSV): the per-STUDY constants plus the per-ROW fields.
ESSENTIAL_CONSTANTS = ["Pathogen", "Biomarker", "AssayType", "Units", "DOI", "IndivSpecies"]
ESSENTIAL_PER_ROW = ["TimeDays", "BiomarkerQuantity", "GlobalIndivID"]


def recruit_changes(fields):
    """RECRUIT changes for the named essential columns, all backed by the findable study quote."""
    return [ch(f, None, f"v_{f}", ["ec"]) for f in fields]


def _essentials_listed(warning):
    """The exact column names the RECRUIT-essentials warning enumerates, parsed from the
    'column(s): A, B, C. Rows cannot ...' body so no name is matched as a substring."""
    body = warning.split("column(s):", 1)[1].split(".", 1)[0]
    return [c.strip() for c in body.split(",") if c.strip()]


# ----------------------------------------------------------------------------------------
# Preservation 1 — a recruit with the per-study constants but NO verified tabular source
# STILL warns "RECRUIT does not set essential column(s)". Guards requirement 3.3: the Area A
# relaxation (task 3.4) must NOT apply when there is no verified source, so the warning here
# is identical before and after the fix.
# ----------------------------------------------------------------------------------------
def _no_source_record():
    """A DE recruit record with NO verified tabular source: tabular_series(record) is empty."""
    rec = record_with_tool_log()
    rec["data_access"] = {"sources": []}
    return rec


def test_preservation_1_no_verified_source_still_warns_essentials(recruit_kb):
    """Observed on unfixed code: with per-study constants present but the per-row essentials
    absent AND no verified tabular source, validate warns the per-row columns are not set."""
    record = _no_source_record()
    # Sanity: there is genuinely no verified tabular source for this record.
    series, _ = recruit.tabular_series(record)
    assert series == []

    proposal = prop(
        "recruit",
        evidence=[ev("ec", quote=STUDY_QUOTE)],
        changes=recruit_changes(ESSENTIAL_CONSTANTS),   # constants only; per-row omitted
    )
    errors, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials, f"expected the essentials warning with no verified source; warns={warns}"
    w = essentials[0]
    # The per-row essentials are named; this is exactly today's behaviour and the fix keeps it
    # because there is no verified source to source them from.
    for col in ESSENTIAL_PER_ROW:
        assert col in w, w


def test_preservation_1_warning_names_only_the_missing_columns(recruit_kb):
    """Observed baseline: the warning lists precisely the essential columns absent from the
    proposal's changes (here the three per-row columns), and none of the ones supplied."""
    record = _no_source_record()
    proposal = prop(
        "recruit",
        evidence=[ev("ec", quote=STUDY_QUOTE)],
        changes=recruit_changes(ESSENTIAL_CONSTANTS),
    )
    _, warns = checks.validate(proposal, PAPER_A, record)
    w = next(w for w in warns if "RECRUIT does not set essential column(s)" in w)
    # Parse the exact column list out of the warning so "Biomarker" is not matched as a
    # substring of "BiomarkerQuantity".
    listed = _essentials_listed(w)
    assert set(listed) == set(ESSENTIAL_PER_ROW), listed
    for supplied in ESSENTIAL_CONSTANTS:
        assert supplied not in listed, f"{supplied} was supplied but appears in the warning: {w}"


# ----------------------------------------------------------------------------------------
# Preservation 2 — the deterministic REVISE rejections in checks.validate still fire.
# Guards requirements 3.1 (evidence) and 3.2 (no-op / differing-rows / no-evidence).
# These checks are untouched by the fix.
# ----------------------------------------------------------------------------------------
def test_preservation_2_no_op_reformat_still_rejected(revise_kb):
    """A REVISE whose new_value equals the stored value after numeric comparison ('0' vs
    '0.0') is reported as a no-op (via columns.values_equal numeric). Observed baseline."""
    proposal = prop(
        "revise",
        evidence=[ev("e1", quote=STUDY_QUOTE)],
        target_rows=[NS(match={"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"})],
        changes=[ch("BiomarkerQuantity", "0.0", "0", ["e1"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, None)
    assert any("no-op" in e and "BiomarkerQuantity" in e for e in errors), errors


def test_preservation_2_differing_rows_target_still_rejected(revise_kb):
    """A single target matching rows that hold DIFFERENT values is rejected with the
    differing-rows / old_value-mismatch error. Observed baseline."""
    proposal = prop(
        "revise",
        evidence=[ev("e1", quote=STUDY_QUOTE)],
        target_rows=[NS(match={"StudyID": "B2MANY", "GlobalIndivID": "B2MANY_P9", "TimeDays": "3"})],
        changes=[ch("BiomarkerQuantity", "6.4", "9.9", ["e1"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, None)
    assert any("hold different values" in e for e in errors) or \
        any("does not match the KB value" in e for e in errors), errors


def test_preservation_2_change_without_evidence_ids_still_rejected(revise_kb):
    """A change carrying no evidence_ids is rejected with the 'has no evidence_ids' error.
    Observed baseline (checks.validate, editing action)."""
    proposal = prop(
        "revise",
        evidence=[ev("e1", quote=STUDY_QUOTE)],
        target_rows=[NS(match={"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"})],
        changes=[ch("BiomarkerQuantity", "0.0", "1.0", [])],   # <- no evidence ids
    )
    errors, _ = checks.validate(proposal, PAPER_A, None)
    assert any("has no evidence_ids" in e and "BiomarkerQuantity" in e for e in errors), errors


def test_preservation_2_unverifiable_evidence_still_rejected(revise_kb):
    """Evidence that is neither a findable paper quote nor a real upstream tool id is reported
    as not verifiable. Observed baseline (guards requirement 3.1)."""
    record = record_with_tool_log()
    proposal = prop(
        "revise",
        evidence=[ev("ebad", quote="A fabricated sentence that is absent from the paper here.")],
        target_rows=[NS(match={"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"})],
        changes=[ch("BiomarkerQuantity", "0.0", "1.0", ["ebad"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, record)
    assert any("not verifiable" in e for e in errors), errors


# ----------------------------------------------------------------------------------------
# Preservation 3 — a recruit for a DOI/StudyID already in the KB is still warned by
# checks.validate AND blocked by recruit.build_plan/apply_plan. Guards requirement 3.4.
# ----------------------------------------------------------------------------------------
def test_preservation_3_duplicate_recruit_still_warned(revise_kb):
    """checks.validate warns when a RECRUIT's DOI/StudyID already has rows in the KB
    (via count_duplicates). The revise_kb fixture holds rows for StudyID 'B1ONE'
    (DOI '10.0000/b1one'). Observed baseline."""
    proposal = prop(
        "recruit",
        evidence=[ev("e2", tool="locator-0-1")],
        changes=[ch("Pathogen", None, "SARS-CoV-2", ["e2"])],
        source_doi="10.0000/b1one",
        study_id="B1ONE",
    )
    _, warns = checks.validate(proposal, PAPER_A, record_with_tool_log())
    assert any("already has" in w and "row" in w for w in warns), warns


# ---- build_plan / apply_plan duplicate blocking (uses fixture 001's verified data source) --
MAINT_ROOT = Path(__file__).resolve().parents[1]
KB_HEADER_COLUMNS = KB_HEADER.split(",")


def _recruit_proposal_for_build_plan(**overrides):
    """A recruit proposal carrying the per-study constants (the per-row fields come from the
    verified data table, never from the proposal), mirroring tests/test_demo_empty.py."""
    fields = {"Pathogen": "SARS-CoV-2", "IndivSpecies": "Human", "Biomarker": "pathogen load",
              "AssayType": "RT-qPCR", "Units": "Ct", **overrides}
    evid = [Evidence(evidence_id="e1", quote="x" * 20)]
    return KBChangeProposal(
        action="recruit", reasoning_summary="r", confidence=0.5, evidence=evid,
        changes=[FieldChange(field=f, new_value=v, evidence_ids=["e1"])
                 for f, v in fields.items() if v is not None])


def _verified_source_record(tmp_path, csv_text):
    """Fixture 001 as a record whose verified data file exists on disk (sha256 matched)."""
    rec = json.loads((FIXTURES_SCREENING / "001.json").read_text())["record"]
    src = rec["data_access"]["sources"][0]
    f = tmp_path / "data" / rec["paper_id"] / src["location"]["file"]
    f.parent.mkdir(parents=True)
    f.write_text(csv_text)
    import hashlib as _h
    src["location"]["sha256"] = _h.sha256(f.read_bytes()).hexdigest()
    return rec, tmp_path / "data"


CSV_BUILD = ("PersonID,InfectionEvent,TestDateIndex,CtT1,AgeGrp,VaccinationStatus\n"
             "p1,1,0,40,a,u\np1,1,2,31.5,a,u\np2,1,0,38,b,v\n")


def test_preservation_3_build_plan_blocks_a_duplicate_doi_studyid(tmp_path):
    """recruit.build_plan still raises a duplicate issue (and the plan is not ok) when a KB
    frame already holds rows for the proposal's DOI/StudyID. Observed baseline (3.4)."""
    rec, root = _verified_source_record(tmp_path, CSV_BUILD)
    columns = KB_HEADER_COLUMNS

    # First build a clean plan (no existing rows) to learn the DOI/StudyID it would add.
    clean = recruit.build_plan(_recruit_proposal_for_build_plan(), rec, root, columns)
    assert clean.ok, clean.issues

    # Now present a KB frame that already contains rows for that DOI/StudyID.
    existing = pd.DataFrame(
        [{c: "" for c in columns} | {"DOI": clean.doi, "StudyID": clean.study_id}],
        columns=columns)
    dup = recruit.build_plan(_recruit_proposal_for_build_plan(), rec, root, columns, kb_df=existing)
    assert not dup.ok
    assert any("already has" in i and "row" in i for i in dup.issues), dup.issues


def test_preservation_3_apply_plan_refuses_to_add_duplicates(tmp_path, monkeypatch):
    """recruit.apply_plan still refuses to append rows for a DOI/StudyID that the live KB
    already holds, leaving the KB unchanged. Observed baseline (3.4, 3.5). Runs against a
    temp-dir KB; the real CSV is never used."""
    rec, root = _verified_source_record(tmp_path, CSV_BUILD)
    columns = KB_HEADER_COLUMNS

    # Build the plan so we know the DOI/StudyID, then seed a temp KB that already has them.
    plan = recruit.build_plan(_recruit_proposal_for_build_plan(), rec, root, columns)
    assert plan.ok

    work = tmp_path / "apply_work"
    (work / "data" / "kb").mkdir(parents=True)
    seeded = _row("SEED", "P0", "0", "1.0")
    # overwrite the seed row's DOI/StudyID to collide with the plan
    cells = dict(zip(columns, seeded.split(",")))
    cells["DOI"], cells["StudyID"] = plan.doi, plan.study_id
    seeded_row = ",".join(cells[c] for c in columns)
    kb_file = work / "data" / "kb" / "opkc.csv"
    kb_file.write_text(KB_HEADER + "\n" + seeded_row + "\n")
    before = kb_file.read_text()

    monkeypatch.delenv("OPKC_KB_PATH", raising=False)
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(SCHEMA_SRC))
    monkeypatch.chdir(work)

    with pytest.raises(ValueError, match="not adding duplicates"):
        recruit.apply_plan(plan)
    # The KB on disk is untouched by the refused apply.
    assert kb_file.read_text() == before


# ----------------------------------------------------------------------------------------
# Preservation 4 — a legitimate single-row REVISE (one targeted row, a genuinely differing
# stored value, verifiable evidence) still validates with NO errors. Guards requirement 3.6.
# ----------------------------------------------------------------------------------------
def test_preservation_4_legit_single_row_revise_with_tool_evidence_accepted(revise_kb):
    """A REVISE targeting exactly the single B1ONE row, changing BiomarkerQuantity from the
    stored '0.0' to a genuinely different '5.5', evidenced by a real upstream tool id
    (locator-0-1 is in valid_tool_ids), validates with no errors. Observed baseline (3.6)."""
    record = record_with_tool_log()
    assert "locator-0-1" in checks.valid_tool_ids(record)   # the tool id really verifies

    proposal = prop(
        "revise",
        evidence=[ev("e1", tool="locator-0-1")],
        target_rows=[NS(match={"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"})],
        changes=[ch("BiomarkerQuantity", "0.0", "5.5", ["e1"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, record)
    assert errors == [], errors


def test_preservation_4_legit_single_row_revise_with_paper_quote_accepted(revise_kb):
    """The same legitimate single-row REVISE validates when the differing value is backed by
    a paper quote that quote_in_paper can find. Observed baseline (3.6)."""
    assert checks.quote_in_paper(STUDY_QUOTE, PAPER_A)      # the quote really verifies

    proposal = prop(
        "revise",
        evidence=[ev("e1", quote=STUDY_QUOTE)],
        target_rows=[NS(match={"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"})],
        changes=[ch("BiomarkerQuantity", "0.0", "5.5", ["e1"])],
    )
    errors, _ = checks.validate(proposal, PAPER_A, record_with_tool_log())
    assert errors == [], errors


# ========================================================================================
# Property component (parametrized — the repo does not depend on hypothesis, so these use
# the task-sanctioned parametrized fallback with concrete anchors).
# ========================================================================================
# -- Property A: the RECRUIT-essentials warning, scoped to the NO-verified-source case so the
#    assertion is true now AND after the fix (the fix only narrows the warning when a verified
#    source IS present). For every subset of per-study constants, with no verified source, the
#    warning fires IFF at least one essential column is still missing from the proposal.
import itertools

# A representative sample of per-study-constant subsets (full power set is 2**6 = 64; sampling
# keeps the parametrization readable while still covering empty / partial / full).
_CONST_SUBSETS = (
    [],
    ESSENTIAL_CONSTANTS[:1],
    ESSENTIAL_CONSTANTS[:3],
    ESSENTIAL_CONSTANTS[:-1],
    list(ESSENTIAL_CONSTANTS),
)
# Whether the per-row essentials are also supplied as changes (when True AND all constants are
# supplied, nothing essential is missing, so the warning must NOT fire).
_PER_ROW_SUPPLIED = (False, True)


@pytest.mark.parametrize("constants", _CONST_SUBSETS)
@pytest.mark.parametrize("per_row_supplied", _PER_ROW_SUPPLIED)
def test_property_a_essentials_warning_iff_missing_no_source(recruit_kb, constants, per_row_supplied):
    """No verified source present: the essentials warning fires exactly when some essential
    column is absent from the proposal's changes. Encodes the CURRENT baseline, and because
    there is no verified source the fix leaves this path identical (requirement 3.3)."""
    record = _no_source_record()
    supplied = list(constants) + (ESSENTIAL_PER_ROW if per_row_supplied else [])
    changes = [ch(f, None, f"v_{f}", ["ec"]) for f in supplied] or \
        [ch("StudyID", None, "S1", ["ec"])]   # a recruit needs at least one change to be validated
    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)], changes=changes)

    errors, warns = checks.validate(proposal, PAPER_A, record)
    needed = ESSENTIAL_CONSTANTS + ESSENTIAL_PER_ROW
    any_missing = any(col not in supplied for col in needed)
    fired = any("RECRUIT does not set essential column(s)" in w for w in warns)
    assert fired == any_missing, (
        f"constants={constants} per_row_supplied={per_row_supplied}: "
        f"warning fired={fired} but any_missing={any_missing}; warns={warns}")


# -- Property B: columns.values_equal(a, b, numeric=True) is True exactly when float(a)==float(b).
_NUMERIC_PAIRS = [
    ("0", "0.0"), ("0.0", "0"), ("42", "42.0"), ("3.50", "3.5"), ("1e3", "1000"),
    ("-0.0", "0"), ("6.4", "6.4"),
    ("0", "1"), ("6.4", "7.0"), ("3.5", "3.50001"), ("100", "10"),
]


@pytest.mark.parametrize("a,b", _NUMERIC_PAIRS)
def test_property_b_values_equal_numeric_matches_float_equality(a, b):
    """For numeric columns, values_equal is True iff the two strings parse to equal floats.
    Observed baseline; untouched by the fix (guards the no-op rule behind 3.2/2.6)."""
    assert columns.values_equal(a, b, numeric=True) == (float(a) == float(b))


# ========================================================================================
# TASK 5 — Deterministic unit tests from the design testing strategy (assert the FIXED
# behaviour). These PASS on the fixed code. They are the complement of the Task-1 Case A.2
# exploration assertions (which still encode the pre-fix behaviour and are Task 6's job).
#
# The real KB CSV (maintenance/data/kb/opkc.csv) is NEVER touched: every case runs against a
# temp-dir KB wired through OPKC_KB_PATH/OPKC_SCHEMA_PATH, or against checks.validate /
# light.to_proposal / recruit.build_plan with in-memory records. Guards requirements
# 2.1, 2.2, 2.3, 2.6 (design "Unit Tests").
# ========================================================================================
import hashlib as _hashlib


def _verified_source_record_task5():
    """A DE recruit record carrying a verified tabular source AND an upstream tool_log, so
    recruit.tabular_series(record) is non-empty and the per-study constants survive.

    The source maps individual_id/time/measurement (so it is a *verified tabular* source),
    which is exactly the Area-A relaxation precondition. No data file is needed: validate()
    only asks tabular_series() whether such a source exists."""
    rec = record_with_tool_log()
    rec["data_access"] = {
        "status": "verified",
        "sources": [{
            "status": "verified",
            "location": {"file": "data/t.csv", "sheet": None, "sha256": "deadbeef"},
            "columns": {"individual_id": "PersonID", "time": "Day", "measurement": "Ct"},
            "extraction_method": "read_csv",
        }],
    }
    return rec


# ----------------------------------------------------------------------------------------
# 5.1 — checks.validate RECRUIT-essentials relaxation (covers task 3.4).
# With a verified tabular source present AND the per-study constants supplied, the per-row
# essentials (recruit.PER_ROW: TimeDays, BiomarkerQuantity, GlobalIndivID) are NOT warned.
# With NO verified source, they ARE still warned (the pure-narrowing complement).
# ----------------------------------------------------------------------------------------
def test_task5_recruit_essentials_not_warned_when_verified_source_present(recruit_kb):
    """FIXED behaviour: a recruit carrying the per-study constants, with a verified tabular
    source on the record, is NOT warned for the per-row essentials TimeDays /
    BiomarkerQuantity / GlobalIndivID (recruit.build_plan sources them from the table)."""
    record = _verified_source_record_task5()
    # Precondition for the relaxation: a verified tabular source genuinely exists.
    series, _ = recruit.tabular_series(record)
    assert series, "fixture must carry a verified tabular source"

    proposal = prop(
        "recruit",
        evidence=[ev("ec", quote=STUDY_QUOTE)],
        changes=recruit_changes(ESSENTIAL_CONSTANTS),   # per-study constants only
    )
    _, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    # The warning must not name any per-row essential (it may be absent entirely, since the
    # per-study constants are all supplied and the per-row ones are dropped from `missing`).
    for w in essentials:
        listed = _essentials_listed(w)
        for col in ESSENTIAL_PER_ROW:
            assert col not in listed, f"per-row essential {col} should be relaxed away: {w}"
    # Concretely, with every per-study constant supplied, the warning should not fire at all.
    assert essentials == [], f"no essentials warning expected with a verified source; got {essentials}"


def test_task5_recruit_essentials_still_warned_without_verified_source(recruit_kb):
    """FIXED behaviour complement (pure narrowing): with NO verified tabular source, the
    per-row essentials are STILL warned exactly as before the fix."""
    record = _no_source_record()
    series, _ = recruit.tabular_series(record)
    assert series == [], "this case must have no verified tabular source"

    proposal = prop(
        "recruit",
        evidence=[ev("ec", quote=STUDY_QUOTE)],
        changes=recruit_changes(ESSENTIAL_CONSTANTS),   # per-study constants only
    )
    _, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials, f"expected the essentials warning with no verified source; warns={warns}"
    listed = _essentials_listed(essentials[0])
    for col in ESSENTIAL_PER_ROW:
        assert col in listed, f"per-row essential {col} must still be warned without a source: {listed}"


# ----------------------------------------------------------------------------------------
# 5.2 — light.to_proposal tool-id evidence (covers task 3.2).
# A decision carrying a non-empty evidence_tool_call_id produces an Evidence whose
# tool_call_id is that id; when that id is a real upstream tool id (valid per
# checks.valid_tool_ids), a per-row change referencing it SURVIVES checks.validate evidence
# verification, while an UNKNOWN id still FAILS verification.
# ----------------------------------------------------------------------------------------
def test_task5_to_proposal_builds_evidence_with_tool_call_id():
    """FIXED behaviour: evidence_tool_call_id yields an Evidence carrying that tool_call_id."""
    rec = {"paper_id": "pX", "record_id": "rX", "paper": {"doi": "10.1/x"}}
    decision = {
        "action": "recruit", "reasoning": "per-row data from the verified source",
        "confidence": 0.8,
        "evidence_quote": "A sentence copied from the paper.",
        "evidence_tool_call_id": "locator-0-1",
        "changes": [{"field": "TimeDays", "new_value": "3"}],
    }
    p = light.to_proposal(decision, rec)
    tool_ids = [e.tool_call_id for e in p.evidence if e.tool_call_id]
    assert "locator-0-1" in tool_ids, f"expected a tool-id Evidence; evidence={p.evidence}"


def test_task5_known_tool_id_evidence_survives_validate_unknown_fails(revise_kb):
    """FIXED behaviour: a per-row change evidenced by a REAL upstream tool id
    (locator-0-1, present in the record's tool_log and valid per valid_tool_ids) passes
    checks.validate evidence verification; an UNKNOWN id still fails it (requirement 3.1)."""
    record = record_with_tool_log()
    assert "locator-0-1" in checks.valid_tool_ids(record)          # real upstream id
    assert "locator-9-9" not in checks.valid_tool_ids(record)      # fabricated id

    # A legitimate single-row REVISE whose only evidence is a valid tool id -> no errors.
    good = light.to_proposal({
        "action": "revise", "reasoning": "corrected measurement from the verified table",
        "confidence": 0.9, "evidence_quote": "",
        "evidence_tool_call_id": "locator-0-1",
        "target": {"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"},
        "changes": [{"field": "BiomarkerQuantity", "old_value": "0.0", "new_value": "5.5"}],
    }, {**record, "paper": {"doi": "10.1/x"}})
    errors, _ = checks.validate(good, PAPER_A, record)
    assert errors == [], f"a change backed by a valid tool id should verify; errors={errors}"

    # The same shape with an UNKNOWN tool id -> the evidence is reported not verifiable.
    bad = light.to_proposal({
        "action": "revise", "reasoning": "corrected measurement",
        "confidence": 0.9, "evidence_quote": "",
        "evidence_tool_call_id": "locator-9-9",
        "target": {"StudyID": "B1ONE", "GlobalIndivID": "B1ONE_P1", "TimeDays": "0"},
        "changes": [{"field": "BiomarkerQuantity", "old_value": "0.0", "new_value": "5.5"}],
    }, {**record, "paper": {"doi": "10.1/x"}})
    errors, _ = checks.validate(bad, PAPER_A, record)
    assert any("not verifiable" in e for e in errors), f"unknown tool id must fail; errors={errors}"


# ----------------------------------------------------------------------------------------
# 5.3 — columns.values_equal numeric equality (guards the no-op rule used by 4.2/4.3).
# Property B already asserts values_equal == float-equality across a sample; here are the
# focused explicit-pair assertions the task calls for.
# ----------------------------------------------------------------------------------------
def test_task5_values_equal_zero_and_zero_point_zero_numeric():
    """'0' == '0.0' and '7' == '7.0' under numeric comparison; unequal as plain strings."""
    assert columns.values_equal("0", "0.0", numeric=True) is True
    assert columns.values_equal("7", "7.0", numeric=True) is True
    # the rule is numeric-only: as strings these differ
    assert columns.values_equal("0", "0.0", numeric=False) is False
    assert columns.values_equal("7", "7.0", numeric=False) is False


# ----------------------------------------------------------------------------------------
# 5.4 — recruit.build_plan supplies per-row values from the verified table (covers task 3.5
# authority). On a record with a verified data source (the same fixture Preservation 3's
# build_plan test uses) and per-study constants in the proposal, plan.ok is true and the
# produced rows carry non-empty GlobalIndivID / TimeDays / BiomarkerQuantity / IndivID.
# ----------------------------------------------------------------------------------------
def test_task5_build_plan_fills_per_row_values_from_verified_table(tmp_path):
    """FIXED-behaviour authority check: build_plan reads IndivID / GlobalIndivID / TimeDays /
    BiomarkerQuantity from the verified data table (never from the proposal), so with only
    the per-study constants in the proposal the plan is applicable and every per-row cell is
    filled. No kb_df is passed, so the duplicate block cannot apply."""
    rec, root = _verified_source_record(tmp_path, CSV_BUILD)   # fixture 001 + on-disk CSV
    kb_cols = KB_HEADER_COLUMNS

    plan = recruit.build_plan(_recruit_proposal_for_build_plan(), rec, root, kb_cols)
    assert plan.ok, f"expected an applicable plan; issues={plan.issues}"
    assert plan.rows, "expected rows built from the verified table"
    for r in plan.rows:
        assert r["GlobalIndivID"], f"GlobalIndivID should be filled from the table: {r}"
        assert r["TimeDays"] != "", f"TimeDays should be filled from the table: {r}"
        assert r["BiomarkerQuantity"] != "", f"BiomarkerQuantity should be filled: {r}"
        assert r["IndivID"], f"IndivID should be filled from the table: {r}"
    # The per-row values come from CSV_BUILD (PersonID p1/p2, TestDateIndex, CtT1), not the
    # proposal, which carried no per-row fields at all.
    assert {r["IndivID"] for r in plan.rows} == {"p1", "p2"}, plan.rows


# ========================================================================================
# TASK 11 — Re-verify the Task 9 / Task 10 behaviour with deterministic unit tests (assert
# the FIXED behaviour; these PASS now).
#
# Task 10 relaxed the RECRUIT-essentials warning so AssayType/Units (DATA_SOURCE_BACKED) are
# not warned-as-missing WHEN a verified tabular source is present AND the other per-study
# constants are supplied -- while Pathogen/Biomarker/DOI/IndivSpecies stay grounded in paper
# evidence. Task 9 is prompt-only (the model must emit a short canonical cell value, not a
# sentence); the only deterministic surface worth asserting is that build_plan's authoritative
# apply gate still requires the AssayType/Units cell VALUES (checks.validate relaxation does
# not fabricate them) and that _value_rule_errors does not reject a short Biomarker value.
#
# The real KB CSV (maintenance/data/kb/opkc.csv) is NEVER touched: every case runs against a
# temp-dir KB wired through OPKC_SCHEMA_PATH, or against checks.validate / recruit.build_plan
# with in-memory records and tmp_path files. Guards requirements 2.1, 2.2, 2.3, 3.1, 3.3.
# ========================================================================================

# The per-study constants that must STILL be warned when omitted, even with a verified source.
# AssayType/Units are relaxed by Task 10 (data-source-derivable). DOI is relaxed by Task 14.1:
# it comes deterministically from intake.proposal_links / recruit.build_plan (the screened
# paper's DOI, which this fixture carries), so omitting it no longer warns. Pathogen/Biomarker/
# IndivSpecies remain grounded in paper evidence and are still warned.
PER_STUDY_NON_DATASOURCE = ["Pathogen", "Biomarker", "IndivSpecies"]


def _recruit_omitting(*omit):
    """A recruit proposal supplying the per-study constants EXCEPT the named ones, each backed
    by the findable study quote. Per-row fields are never carried (build_plan sources them)."""
    supplied = [c for c in ESSENTIAL_CONSTANTS if c not in omit]
    return prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                changes=[ch(f, None, f"v_{f}", ["ec"]) for f in supplied])


# ----------------------------------------------------------------------------------------
# 11.1 — Task 10: AssayType/Units are NOT warned-as-missing when a verified tabular source is
# present and the OTHER per-study constants are supplied (the Task-10 relaxation). The
# proposal omits AssayType and Units; validate must not name either (ideally the warning is
# absent entirely, since every non-relaxed essential is supplied).
# ----------------------------------------------------------------------------------------
def test_task11_assaytype_units_relaxed_with_verified_source(recruit_kb):
    """FIXED (Task 10): with a verified tabular source and the other per-study constants
    present, omitting AssayType/Units does NOT raise the essentials warning for them."""
    record = _verified_source_record_task5()
    series, _ = recruit.tabular_series(record)
    assert series, "fixture must carry a verified tabular source"

    # Supply Pathogen/Biomarker/DOI/IndivSpecies; OMIT AssayType and Units.
    proposal = _recruit_omitting("AssayType", "Units")
    _, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]

    # AssayType/Units must not be named by any essentials warning...
    for w in essentials:
        listed = _essentials_listed(w)
        assert "AssayType" not in listed, f"AssayType should be relaxed away: {w}"
        assert "Units" not in listed, f"Units should be relaxed away: {w}"
    # ...and because the other per-study constants and the per-row fields are all covered
    # (constants supplied, per-row + AssayType/Units relaxed), no essentials warning fires.
    assert essentials == [], f"no essentials warning expected; got {essentials}"


# ----------------------------------------------------------------------------------------
# 11.2 — Task 10 narrowness: the OTHER per-study essentials are STILL warned when omitted,
# even with a verified source present. The AssayType/Units relaxation is not a blanket pass:
# Pathogen/Biomarker/DOI/IndivSpecies must stay grounded in paper evidence.
# ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("omitted", PER_STUDY_NON_DATASOURCE)
def test_task11_other_per_study_essentials_still_warned_with_verified_source(recruit_kb, omitted):
    """FIXED (Task 10, narrow): with a verified tabular source present, omitting a per-study
    constant that is NOT AssayType/Units still raises the essentials warning naming it."""
    record = _verified_source_record_task5()
    assert recruit.tabular_series(record)[0], "fixture must carry a verified tabular source"

    proposal = _recruit_omitting(omitted)   # AssayType/Units present; one other omitted
    _, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials, f"omitting {omitted} must still warn even with a verified source; warns={warns}"
    listed = _essentials_listed(essentials[0])
    assert omitted in listed, f"{omitted} must be named in the warning: {listed}"
    # The relaxation never fabricates a blanket pass: the data-source-backed pair stays out.
    assert "AssayType" not in listed and "Units" not in listed, listed


# ----------------------------------------------------------------------------------------
# 11.3 — Task 10 preservation: with NO verified source, a recruit missing AssayType/Units IS
# still warned for them (behaviour unchanged from before Task 10 -- the relaxation is a pure
# narrowing that only applies when a verified tabular source is present).
# ----------------------------------------------------------------------------------------
def test_task11_assaytype_units_still_warned_without_verified_source(recruit_kb):
    """FIXED (Task 10 preservation): no verified source => AssayType/Units are still warned
    when omitted, exactly as before the relaxation (guards requirement 3.3)."""
    record = _no_source_record()
    assert recruit.tabular_series(record)[0] == [], "this case must have no verified source"

    proposal = _recruit_omitting("AssayType", "Units")
    _, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials, f"expected the essentials warning with no verified source; warns={warns}"
    listed = _essentials_listed(essentials[0])
    assert "AssayType" in listed, f"AssayType must still be warned without a source: {listed}"
    assert "Units" in listed, f"Units must still be warned without a source: {listed}"


# ----------------------------------------------------------------------------------------
# 11.4 — Task 9 / data-source authority: the checks.validate relaxation does NOT fabricate
# AssayType/Units cell values. recruit.build_plan (the authoritative apply gate) still BLOCKS
# a recruit whose proposal omits the AssayType/Units VALUES, and SUCCEEDS -- with those cells
# populated -- when the proposal supplies the short canonical values. Reuses the Task-5
# verified-source record (fixture 001 + an on-disk CSV). tmp_path only; real KB never used.
# ----------------------------------------------------------------------------------------
def test_task11_build_plan_blocks_when_assaytype_units_have_no_value(tmp_path):
    """FIXED (Task 9 / authority, requirement 3.3): a recruit whose proposal omits the
    AssayType/Units VALUES is blocked by build_plan's essential-column gate -- the Task-10
    checks.validate relaxation only drops the WARNING, it never invents the cell values."""
    rec, root = _verified_source_record(tmp_path, CSV_BUILD)
    kb_cols = KB_HEADER_COLUMNS

    # Per-study constants WITHOUT AssayType/Units (pass None so the helper drops them).
    proposal = _recruit_proposal_for_build_plan(AssayType=None, Units=None)
    plan = recruit.build_plan(proposal, rec, root, kb_cols)

    assert not plan.ok, "build_plan must block a recruit lacking AssayType/Units values"
    blocking = [i for i in plan.issues if "Essential column(s) with no value" in i]
    assert blocking, f"expected the essential-column block; issues={plan.issues}"
    assert "AssayType" in blocking[0] and "Units" in blocking[0], blocking[0]


def test_task11_build_plan_succeeds_with_short_assaytype_units_values(tmp_path):
    """FIXED (Task 9, requirements 2.1-2.3): supplying SHORT canonical values
    AssayType='RT-qPCR' and Units='Ct' (plus the other per-study constants) makes build_plan
    applicable, and every produced row carries those exact AssayType/Units values."""
    rec, root = _verified_source_record(tmp_path, CSV_BUILD)
    kb_cols = KB_HEADER_COLUMNS

    proposal = _recruit_proposal_for_build_plan(AssayType="RT-qPCR", Units="Ct")
    plan = recruit.build_plan(proposal, rec, root, kb_cols)

    assert plan.ok, f"expected an applicable plan; issues={plan.issues}"
    assert plan.rows, "expected rows built from the verified table"
    for r in plan.rows:
        assert r["AssayType"] == "RT-qPCR", f"AssayType should be the supplied value: {r}"
        assert r["Units"] == "Ct", f"Units should be the supplied value: {r}"


# ----------------------------------------------------------------------------------------
# 11.5 — Task 9 (light touch, optional per the task): validate / _value_rule_errors does NOT
# itself reject a SHORT per-study-constant cell value such as Biomarker='CtT1'. Task 9 is a
# prompt-only guard against sentences-as-values (model behaviour, not tested here); this only
# confirms the deterministic layer does not get in the way of a short canonical value.
# ----------------------------------------------------------------------------------------
def test_task11_validate_accepts_short_biomarker_cell_value(recruit_kb):
    """A short canonical Biomarker value ('CtT1') is NOT rejected by validate's value rules;
    with a verified source and all per-study constants present, no errors and no essentials
    warning. (Biomarker is a text column, so _value_rule_errors imposes no numeric/boolean
    constraint on it.)"""
    record = _verified_source_record_task5()
    proposal = prop(
        "recruit",
        evidence=[ev("ec", quote=STUDY_QUOTE)],
        changes=[ch("Pathogen", None, "SARS-CoV-2", ["ec"]),
                 ch("Biomarker", None, "CtT1", ["ec"]),      # short canonical cell value
                 ch("AssayType", None, "RT-qPCR", ["ec"]),
                 ch("Units", None, "Ct", ["ec"]),
                 ch("DOI", None, "10.1/x", ["ec"]),
                 ch("IndivSpecies", None, "Human", ["ec"])],
    )
    errors, warns = checks.validate(proposal, PAPER_A, record)
    assert errors == [], f"a short Biomarker value must not be rejected; errors={errors}"
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials == [], f"no essentials warning expected; got {essentials}"


# ----------------------------------------------------------------------------------------
# 12 — Task 12 (prompt-only): the verifier is taught the RECRUIT contract. The LLM verifier
# is non-deterministic and not offline-testable, so these assert on VERIFIER_PROMPT string
# CONTENT only (NOT on any model output). They guard that the prompt tells the verifier a
# recruit has no target rows / no old values and lists the per-study-constant + verified-
# source approval contract, and that the Task 4.5 no_action / REVISE items survive.
# ----------------------------------------------------------------------------------------
def test_task12_verifier_prompt_teaches_recruit_contract():
    from agent.verifier import VERIFIER_PROMPT

    text = VERIFIER_PROMPT.lower()
    # A recruit has no target rows and no old values; don't reject it for lacking them.
    assert "recruit" in text
    assert "no target" in text and "old value" in text
    # The per-study-constant + verified-source approval contract is spelled out.
    for const in ("pathogen", "biomarker", "assaytype", "units", "doi", "indivspecies"):
        assert const in text, f"per-study constant {const!r} missing from verifier prompt"
    assert "verified" in text and "data source" in text
    assert "tool_call_id" in text
    # Per-row values are build_plan's job, not row-level evidence the verifier demands.
    assert "build_plan" in text
    for per_row in ("timedays", "biomarkerquantity", "globalindivid"):
        assert per_row in text, f"per-row field {per_row!r} missing from verifier prompt"
    # Task 4.5 additions (no_action + single-differing-row REVISE) remain intact.
    assert "no_action" in text
    assert "revise" in text and "single" in text


# ========================================================================================
# TASK 14.6 — Deterministic unit tests for task group 14 (covers 14.1, 14.2, 14.3, 14.4,
# 14.7, 14.8). Assert the FIXED behaviour; all PASS on the current code. No real model is
# used and the real KB CSV (maintenance/data/kb/opkc.csv) is NEVER touched:
#
#   - 14.1 uses checks.validate directly against an in-memory record (no KB writes).
#   - 14.2 / 14.7 / 14.8 build a small fixture KB in tmp_path wired through OPKC_KB_PATH so the
#     deterministic normalization / data-source derivation reads a realistic KB vocabulary
#     ('pathogen load', 'RT-qPCR', 'Ct', both 'Human' and 'human' with Human more frequent).
#   - the build_plan end-to-end case reuses _verified_source_record (fixture 001 + an on-disk
#     CSV in tmp_path).
#   - 14.4 imports the LIVE top-level maintain_graph with KB_CHECKPOINT_DB / KB_PROPOSALS_DIR
#     redirected to tmp, and exercises retry_verification_node / _derived_values_note with a
#     fake VerificationResult (no model call).
#
# Guards requirements 2.1, 2.2, 2.3, 3.1, 3.3.
# ========================================================================================


# ----------------------------------------------------------------------------------------
# A small fixture KB with realistic OPKC vocabulary, wired through OPKC_KB_PATH (NOT the real
# CSV). Its IndivSpecies column deliberately stores BOTH 'Human' and 'human' (a case-variant
# duplicate, Human more frequent) so the 14.7 case-fold path is exercised; Biomarker is the
# single dominant 'pathogen load'; AssayType includes 'RT-qPCR' and Units includes 'Ct' so the
# 14.3/14.8 Ct derivation lands on real KB-observed values.
# ----------------------------------------------------------------------------------------
VOCAB_KB_HEADER = ("StudyID,Pathogen,IndivSpecies,AssayType,Units,Biomarker,TimeDays,"
                   "BiomarkerQuantity,GlobalIndivID,IndivID,DOI,InfectionID")


def _vocab_row(species):
    cells = {name: "" for name in VOCAB_KB_HEADER.split(",")}
    cells.update(StudyID="S1", Pathogen="SARS-CoV-2", IndivSpecies=species, AssayType="RT-qPCR",
                 Units="Ct", Biomarker="pathogen load", TimeDays="0", BiomarkerQuantity="30",
                 GlobalIndivID="S1_P1", IndivID="P1", DOI="10.0000/s1")
    return ",".join(cells[name] for name in VOCAB_KB_HEADER.split(","))


@pytest.fixture
def vocab_kb(tmp_path, monkeypatch):
    """A temp-dir KB whose categorical columns carry realistic OPKC vocabulary, pointed at via
    OPKC_KB_PATH. 'Human' appears more often than the case-duplicate 'human' (so the canonical
    spelling is unambiguously 'Human'); Biomarker is the single dominant 'pathogen load';
    AssayType/Units include 'RT-qPCR'/'Ct'. The real KB CSV is never used."""
    kb = tmp_path / "vocab_kb" / "opkc.csv"
    kb.parent.mkdir(parents=True)
    rows = [_vocab_row("Human")] * 12 + [_vocab_row("human")] * 3   # Human is more frequent
    kb.write_text(VOCAB_KB_HEADER + "\n" + "\n".join(rows) + "\n")
    monkeypatch.setenv("OPKC_KB_PATH", str(kb))
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(SCHEMA_SRC))
    # cwd stays wherever the test runs; the code reads OPKC_KB_PATH, not a relative path.
    return kb


# ----------------------------------------------------------------------------------------
# 14.1 — DOI/StudyID deterministic satisfaction. checks.validate must NOT warn that DOI is a
# missing essential column when the record/paper deterministically supplies it (the paper's
# DOI, proposal.source_doi, proposal.study_id, or an explicit DOI change) -- proposal_links /
# build_plan fill it. It MUST still warn when DOI is genuinely unknown.
# ----------------------------------------------------------------------------------------
def _recruit_omit_doi(**extra):
    """A recruit supplying every per-study constant EXCEPT DOI (no DOI change at all), each
    backed by the findable study quote. extra lets a test set source_doi / study_id."""
    fields = [c for c in ESSENTIAL_CONSTANTS if c != "DOI"]
    return prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                changes=[ch(f, None, f"v_{f}", ["ec"]) for f in fields], **extra)


def test_task14_1_doi_not_warned_when_paper_doi_present(recruit_kb):
    """FIXED (14.1): a recruit that OMITS DOI but whose record carries record['paper']['doi']
    is NOT warned for a missing DOI -- proposal_links / build_plan supply it deterministically."""
    record = record_with_tool_log()                 # record['paper']['doi'] is set
    assert (record.get("paper") or {}).get("doi"), "fixture must carry a paper DOI"

    proposal = _recruit_omit_doi()
    _, warns = checks.validate(proposal, PAPER_A, record)
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    for w in essentials:
        assert "DOI" not in _essentials_listed(w), f"DOI should be deterministically satisfied: {w}"


def test_task14_1_doi_not_warned_when_source_doi_set(recruit_kb):
    """FIXED (14.1): proposal.source_doi present (and NO record) still satisfies DOI."""
    proposal = _recruit_omit_doi(source_doi="10.7554/elife.81849")
    _, warns = checks.validate(proposal, PAPER_A, None)   # no record at all
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    for w in essentials:
        assert "DOI" not in _essentials_listed(w), f"source_doi should satisfy DOI: {w}"


def test_task14_1_doi_still_warned_when_truly_absent(recruit_kb):
    """FIXED (14.1) preservation: with NO record, NO source_doi, NO study_id and NO DOI change,
    DOI IS still warned as a missing essential -- it is genuinely unknown."""
    proposal = _recruit_omit_doi()                   # no source_doi / study_id
    _, warns = checks.validate(proposal, PAPER_A, None)   # no record -> no paper DOI
    essentials = [w for w in warns if "RECRUIT does not set essential column(s)" in w]
    assert essentials, f"expected an essentials warning when DOI is unknown; warns={warns}"
    assert "DOI" in _essentials_listed(essentials[0]), (
        f"DOI must be warned when truly absent: {essentials[0]}")


# ----------------------------------------------------------------------------------------
# 14.2 + 14.7 — categorical normalization against the fixture KB vocabulary. repair_proposal
# (which reads kb_columns() + the KB vocabulary) rewrites an unambiguous IndivSpecies value to
# the canonical KB spelling: 'Homo sapiens' (synonym) -> 'Human', and 'human' (case-variant
# duplicate) -> 'Human' (14.7 case-dup folding, canonical = most frequent). An exact 'Human'
# passes through. An unknown value ('Mouse') is LEFT unchanged with a vocabulary warning.
# ----------------------------------------------------------------------------------------
def _recruit_species(value):
    return prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                changes=[ch("IndivSpecies", None, value, ["ec"])])


def _species_after_repair(value, record=None):
    repaired, warns = checks.repair_proposal(_recruit_species(value), PAPER_A, record)
    got = [c.new_value for c in repaired.changes if c.field == "IndivSpecies"]
    return (got[0] if got else None), warns


def test_task14_2_homo_sapiens_normalized_to_human(vocab_kb):
    """FIXED (14.2): the synonym 'Homo sapiens' is rewritten to the canonical KB value 'Human'."""
    value, warns = _species_after_repair("Homo sapiens")
    assert value == "Human", f"'Homo sapiens' should normalize to 'Human'; got {value!r}"
    assert not any("IndivSpecies" in w and "not a KB value" in w for w in warns), warns


def test_task14_7_case_variant_human_folded_to_canonical_human(vocab_kb):
    """FIXED (14.7): although the KB stores both 'Human' and 'human' (case-variant duplicates),
    the lower-case 'human' is folded to the canonical, most-frequent spelling 'Human' instead of
    being rejected as ambiguous or kept as the non-canonical exact match."""
    value, warns = _species_after_repair("human")
    assert value == "Human", f"case-variant 'human' should fold to canonical 'Human'; got {value!r}"
    assert not any("IndivSpecies" in w and "not a KB value" in w for w in warns), warns


def test_task14_2_exact_human_passes_through(vocab_kb):
    """FIXED (14.2) preservation: the exact canonical value 'Human' is unchanged, no warning."""
    value, warns = _species_after_repair("Human")
    assert value == "Human"
    assert not any("IndivSpecies" in w and "not a KB value" in w for w in warns), warns


def test_task14_2_unknown_value_left_unchanged_and_warned(vocab_kb):
    """FIXED (14.2) preservation: a genuinely unknown/ambiguous value ('Mouse') is LEFT exactly
    as-is and a warning names the expected KB vocabulary -- never corrupted to a wrong value."""
    value, warns = _species_after_repair("Mouse")
    assert value == "Mouse", f"an unknown value must be left unchanged; got {value!r}"
    vocab_warn = [w for w in warns if "IndivSpecies" in w and "not a KB value" in w]
    assert vocab_warn, f"expected a vocabulary warning for the unknown value; warns={warns}"
    assert "Human" in vocab_warn[0], f"the warning should name the expected vocabulary: {vocab_warn[0]}"


# ----------------------------------------------------------------------------------------
# 14.3 + 14.8 — data-source derivation of Biomarker / AssayType / Units. With a verified Ct
# source (measurement column 'CtT1') + a valid upstream tool id, repair_proposal fills the
# MISSING per-study essentials from the KB vocabulary + the documented Ct map:
#   Biomarker = 'pathogen load'  (the KB's dominant value, NOT the column name 'CtT1' -- 14.8)
#   AssayType = 'RT-qPCR', Units = 'Ct'  (the documented Ct measurement map, KB-observed)
# each cited by a data-source tool_call_id Evidence. A model-supplied valid Biomarker is KEPT;
# with no verified source or no valid tool id it no-ops; an unknown (non-Ct) measurement type
# leaves AssayType/Units unset and warns (no fabrication).
# ----------------------------------------------------------------------------------------
def _ct_source_record():
    """Fixture 001's record: a verified Ct tabular source (measurement 'CtT1') whose
    source_review_id / evidence_tool_call_id 'locator-inspect-4' is a valid upstream tool id."""
    rec = json.loads((FIXTURES_SCREENING / "001.json").read_text())["record"]
    series, _ = recruit.tabular_series(rec)
    assert series and (series[0].get("columns") or {}).get("measurement") == "CtT1", \
        "fixture 001 must expose a verified Ct source mapped to the CtT1 column"
    assert "locator-inspect-4" in checks.valid_tool_ids(rec), "the data-source tool id must verify"
    return rec


def _derived(proposal, record):
    """repair_proposal(record) and return {field: new_value} plus the Evidence-by-id tool map."""
    repaired, warns = checks.repair_proposal(proposal, PAPER_A, record)
    values = {c.field: c.new_value for c in repaired.changes}
    tool_ids = {e.evidence_id: e.tool_call_id for e in repaired.evidence}
    change_evid = {c.field: c.evidence_ids for c in repaired.changes}
    return repaired, values, warns, tool_ids, change_evid


def test_task14_3_8_biomarker_assaytype_units_derived_from_ct_source(vocab_kb):
    """FIXED (14.3/14.8): a recruit that OMITS Biomarker/AssayType/Units, on a verified Ct
    source, has them filled deterministically -- Biomarker='pathogen load' (the KB's dominant
    value, NOT 'CtT1'), AssayType='RT-qPCR', Units='Ct' -- each with a data-source tool_call_id
    Evidence item."""
    record = _ct_source_record()
    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                    changes=[ch("Pathogen", None, "SARS-CoV-2", ["ec"])])   # omits the three

    repaired, values, warns, tool_ids, change_evid = _derived(proposal, record)

    assert values.get("Biomarker") == "pathogen load", \
        f"Biomarker must be the KB's dominant value, not the column name; got {values.get('Biomarker')!r}"
    assert values.get("Biomarker") != "CtT1", "the measurement column name must NOT become the Biomarker value"
    assert values.get("AssayType") == "RT-qPCR", f"AssayType must derive to 'RT-qPCR'; got {values.get('AssayType')!r}"
    assert values.get("Units") == "Ct", f"Units must derive to 'Ct'; got {values.get('Units')!r}"
    # each derived field cites a data-source tool_call_id Evidence that verifies.
    for field in ("Biomarker", "AssayType", "Units"):
        eids = change_evid[field]
        assert eids, f"{field} must carry evidence_ids"
        assert any(tool_ids.get(eid) == "locator-inspect-4" for eid in eids), \
            f"{field} must cite the data-source tool_call_id; evidence={tool_ids}"


def test_task14_3_model_supplied_biomarker_not_overwritten(vocab_kb):
    """FIXED (14.3) preservation: a model-supplied valid Biomarker is KEPT, never overwritten
    by the data-source derivation."""
    record = _ct_source_record()
    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                    changes=[ch("Biomarker", None, "pathogen load", ["ec"])])
    _, values, _, _, _ = _derived(proposal, record)
    assert values.get("Biomarker") == "pathogen load"
    # exactly one Biomarker change survives (the model's), not a duplicate derived one.
    repaired, _ = checks.repair_proposal(proposal, PAPER_A, record)
    assert sum(1 for c in repaired.changes if c.field == "Biomarker") == 1


def test_task14_3_no_op_without_verified_source(recruit_kb):
    """FIXED (14.3) preservation: with NO verified tabular source, nothing is derived."""
    record = _no_source_record()
    assert recruit.tabular_series(record)[0] == [], "this case must have no verified source"
    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                    changes=[ch("Pathogen", None, "SARS-CoV-2", ["ec"])])
    repaired, _ = checks.repair_proposal(proposal, PAPER_A, record)
    derived = {c.field for c in repaired.changes}
    assert "Biomarker" not in derived and "AssayType" not in derived and "Units" not in derived


def test_task14_3_no_op_without_valid_tool_id(vocab_kb):
    """FIXED (14.3) preservation: a verified source whose only upstream tool calls ERRORED (no
    valid data-source tool_call_id) does NOT fabricate an id -- Biomarker/AssayType/Units are
    not filled with cited evidence; a warning notes the missing citable id."""
    record = _ct_source_record()
    # Strip every valid tool id: mark all tool_log entries as errored so valid_tool_ids is empty.
    record = json.loads(json.dumps(record))   # deep copy so the fixture file is untouched
    for e in record.get("tool_log", []):
        e["result"] = {"error": "unavailable"}
    assert checks.valid_tool_ids(record) == set(), "no valid upstream tool id should remain"

    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                    changes=[ch("Pathogen", None, "SARS-CoV-2", ["ec"])])
    repaired, warns = checks.repair_proposal(proposal, PAPER_A, record)
    # No derived change may cite a (fabricated) tool id; AssayType/Units must not be filled.
    assert not any(c.field in ("AssayType", "Units") for c in repaired.changes), \
        "AssayType/Units must not be filled without a valid data-source tool id"


def test_task14_8_unknown_measurement_type_leaves_assay_units_unset_and_warns(vocab_kb):
    """FIXED (14.8) preservation: a verified source whose measurement is NOT Ct-type (e.g. an
    antibody titer column with no 'Ct' name and non-Ct-scale values) does NOT get AssayType/Units
    fabricated -- they are left unset and a warning names them (no guessing for unknown types)."""
    record = _ct_source_record()
    record = json.loads(json.dumps(record))
    src = record["data_access"]["sources"][0]
    # Re-map to a non-Ct measurement column whose preview values are far outside the Ct scale.
    src["columns"]["measurement"] = "Titer"
    src["preview"] = [["PersonID", "TestDateIndex", "Titer"],
                      ["1", "0", "1280"], ["1", "1", "2560"], ["2", "0", "640"]]

    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                    changes=[ch("Pathogen", None, "SARS-CoV-2", ["ec"])])
    repaired, warns = checks.repair_proposal(proposal, PAPER_A, record)
    derived = {c.field for c in repaired.changes}
    assert "AssayType" not in derived, "AssayType must not be fabricated for an unknown measurement type"
    assert "Units" not in derived, "Units must not be fabricated for an unknown measurement type"
    assert any("AssayType" in w for w in warns) and any("Units" in w for w in warns), \
        f"expected warnings naming the unfilled AssayType/Units; warns={warns}"


# ----------------------------------------------------------------------------------------
# build_plan end-to-end — a recruit supplying only the fields the model must ground (Pathogen
# + IndivSpecies), after repair_proposal, yields an applicable plan with every per-study +
# per-row cell filled. Biomarker/AssayType/Units are data-source-derived; DOI defaults from the
# paper; the per-row values come from the verified table. Uses fixture 001 + an on-disk CSV in
# tmp_path; the real KB CSV is never touched (OPKC_KB_PATH -> the vocab fixture).
# ----------------------------------------------------------------------------------------
def test_task14_build_plan_end_to_end_after_repair_is_applicable(tmp_path, monkeypatch):
    """FIXED (14.1-14.3/14.7/14.8 together): a recruit carrying only Pathogen + IndivSpecies,
    repaired then built, is applicable (plan.ok) with rows whose DOI/Pathogen/Biomarker/
    AssayType/Units are all non-empty (Biomarker='pathogen load', AssayType='RT-qPCR',
    Units='Ct'). kb_df=None, so the duplicate block cannot apply."""
    # Point the KB vocabulary at the realistic fixture so the data-source derivation lands on
    # real KB-observed values. (Mirrors the vocab_kb fixture, inline so build_plan's on-disk
    # CSV can live under the same tmp_path.)
    vk = tmp_path / "vocab_kb" / "opkc.csv"
    vk.parent.mkdir(parents=True)
    vk.write_text(VOCAB_KB_HEADER + "\n"
                  + "\n".join([_vocab_row("Human")] * 12 + [_vocab_row("human")] * 3) + "\n")
    monkeypatch.setenv("OPKC_KB_PATH", str(vk))
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(SCHEMA_SRC))

    rec, root = _verified_source_record(tmp_path, CSV_BUILD)   # fixture 001 + on-disk Ct CSV
    kb_cols = kb_columns()

    # The model grounds only Pathogen + IndivSpecies (a synonym, to exercise normalization).
    proposal = prop("recruit", evidence=[ev("ec", quote=STUDY_QUOTE)],
                    changes=[ch("Pathogen", None, "SARS-CoV-2", ["ec"]),
                             ch("IndivSpecies", None, "Homo sapiens", ["ec"])])

    repaired, _ = checks.repair_proposal(proposal, PAPER_A, rec)
    plan = recruit.build_plan(repaired, rec, root, kb_cols, kb_df=None)

    assert plan.ok, f"expected an applicable plan after repair; issues={plan.issues}"
    assert plan.rows, "expected rows built from the verified table"
    for r in plan.rows:
        assert r["DOI"], f"DOI should default from the paper: {r}"
        assert r["Pathogen"] == "SARS-CoV-2", r
        assert r["Biomarker"] == "pathogen load", f"Biomarker should be the derived KB value: {r}"
        assert r["AssayType"] == "RT-qPCR", r
        assert r["Units"] == "Ct", r
        assert r["IndivSpecies"] == "Human", f"IndivSpecies should be normalized: {r}"


# ----------------------------------------------------------------------------------------
# 14.4 — post-verification converging feedback (unit-level, no real model). The LIVE top-level
# maintain_graph.retry_verification_node leads its feedback with a deterministic note restating
# the values the repaired proposal already carries (DOI, Biomarker='pathogen load',
# AssayType='RT-qPCR', Units='Ct', IndivSpecies='Human'), then the verifier's errors, deduped
# and capped. A None / non-recruit proposal produces no derived-values note and does not crash.
# ----------------------------------------------------------------------------------------
@pytest.fixture
def live_mg(monkeypatch, tmp_path):
    """The LIVE top-level maintain_graph module with its checkpointer / proposals dir redirected
    to tmp (paths are read at import time, so set them before importing and reload). The real KB
    CSV and the repo data/ dir are never written."""
    import importlib
    monkeypatch.setenv("KB_CHECKPOINT_DB", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("KB_PROPOSALS_DIR", str(tmp_path / "proposals"))
    import maintain_graph
    importlib.reload(maintain_graph)
    return maintain_graph


def _recruit_with_derived_values():
    """A recruit proposal carrying the deterministic values the repair pass settles: DOI/StudyID
    plus Biomarker='pathogen load', AssayType='RT-qPCR', Units='Ct', IndivSpecies='Human'."""
    from agent.models import KBChangeProposal, FieldChange, Evidence as Ev
    return KBChangeProposal(
        action="recruit", reasoning_summary="r", confidence=0.5,
        source_doi="10.7554/elife.81849", study_id="81849",
        evidence=[Ev(evidence_id="e1", quote="x" * 20)],
        changes=[FieldChange(field="Biomarker", new_value="pathogen load", evidence_ids=["e1"]),
                 FieldChange(field="AssayType", new_value="RT-qPCR", evidence_ids=["e1"]),
                 FieldChange(field="Units", new_value="Ct", evidence_ids=["e1"]),
                 FieldChange(field="IndivSpecies", new_value="Human", evidence_ids=["e1"])])


def test_task14_4_retry_verification_restates_derived_values_and_errors(live_mg):
    """FIXED (14.4): on a failed verification, retry_verification_node's feedback restates the
    deterministic values the repaired recruit carries (DOI, 'pathogen load', 'RT-qPCR', 'Ct',
    'Human') AND surfaces the verifier's concrete errors, deduped and capped."""
    from agent.models import VerificationResult

    proposal = _recruit_with_derived_values()
    verification = VerificationResult(
        approved=False,
        # a deliberate duplicate error, to prove the feedback is de-duplicated.
        errors=["no target rows specified for the recruit",
                "no target rows specified for the recruit",
                "evidence does not sufficiently support Biomarker"],
        warnings=["screening label is DE but action is recruit"])
    state = {"verification": verification, "proposal": proposal,
             "messages": [], "attempt": 1, "max_attempts": 3}

    update = live_mg.retry_verification_node(state)

    feedback = update["agent_feedback"]
    note = feedback[0]
    # The derived values are restated, leading the feedback.
    for token in ("DOI", "pathogen load", "RT-qPCR", "Ct", "Human"):
        assert token in note, f"derived value {token!r} missing from the converging note: {note}"
    assert "81849" in note, "StudyID should be restated too"
    # The verifier's errors + warnings follow.
    joined = "\n".join(feedback)
    assert "no target rows specified for the recruit" in joined
    assert "evidence does not sufficiently support Biomarker" in joined
    assert "screening label is DE but action is recruit" in joined
    # De-duplicated: the repeated verifier error appears exactly once.
    assert feedback.count("no target rows specified for the recruit") == 1
    # Capped at MAX_FEEDBACK_ITEMS in the rendered message.
    rendered = update["messages"][-1].content
    assert rendered.count("\n- ") <= live_mg.MAX_FEEDBACK_ITEMS + 1   # +1 tolerance for the lead-in


def test_task14_4_no_derived_note_for_none_proposal(live_mg):
    """FIXED (14.4) preservation: a None proposal yields NO derived-values note and does not
    crash; the feedback is just the verifier's errors/warnings."""
    from agent.models import VerificationResult

    verification = VerificationResult(approved=False, errors=["some verifier error"], warnings=[])
    state = {"verification": verification, "proposal": None,
             "messages": [], "attempt": 1, "max_attempts": 3}

    update = live_mg.retry_verification_node(state)   # must not raise

    assert live_mg._derived_values_note(None) is None
    assert update["agent_feedback"] == ["some verifier error"], update["agent_feedback"]


def test_task14_4_no_derived_note_for_non_recruit_proposal(live_mg):
    """FIXED (14.4) preservation: a non-recruit proposal (e.g. revise) produces no derived-values
    note -- the restatement is specific to the recruit per-study constants."""
    proposal = _recruit_with_derived_values().model_copy(update={"action": "revise"})
    assert live_mg._derived_values_note(proposal) is None
