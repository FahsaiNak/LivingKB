from types import SimpleNamespace as NS

from conftest import PAPER, make_record
from agent import checks

REC = make_record("p1", "DE")
QUOTE = "Viral load was measured daily by RT-PCR in 40 participants."


def prop(action, **kw):
    d = dict(action=action, changes=[], evidence=[], target_rows=[], source_doi=None, study_id=None)
    d.update(kw)
    return NS(**d)


def ev(i, quote=None, tool=None):
    return NS(evidence_id=i, claim="c", quote=quote, tool_call_id=tool)


def ch(field, old, new, ids):
    return NS(field=field, old_value=old, new_value=new, evidence_ids=ids)


def run(p, record=REC):
    return checks.validate(p, PAPER, record)


def test_quote_normalisation():
    assert checks.quote_in_paper("viral  load was measured DAILY by rt-pcr", PAPER)
    assert not checks.quote_in_paper("short", PAPER)
    assert not checks.quote_in_paper("Viral load measured every day with PCR in forty people", PAPER)


def test_valid_revise(kb):
    p = prop("revise", evidence=[ev("e1", QUOTE)], target_rows=[NS(match={"Patient Identifier": "P1"})],
             changes=[ch("Load", "3.2", "3.5", ["e1"])])
    errors, warnings = run(p)
    assert errors == []
    assert any("DE (new data) but action is revise" in w for w in warnings)


def test_old_value_mismatch(kb):
    p = prop("revise", evidence=[ev("e1", QUOTE)], target_rows=[NS(match={"Patient Identifier": "P1"})],
             changes=[ch("Load", "9.9", "3.5", ["e1"])])
    assert any("does not match the KB value '3.2'" in e for e in run(p)[0])


def test_empty_match_missing_row_unknown_column(kb):
    base = dict(evidence=[ev("e1", QUOTE)], changes=[ch("Load", "1", "2", ["e1"])])
    assert any("Empty row match" in e for e in run(prop("revise", target_rows=[NS(match={})], **base))[0])
    assert any("does not exist" in e for e in run(prop("revise", target_rows=[NS(match={"StudyID": "ZZ"})], **base))[0])
    bad_col = prop("revise", evidence=[ev("e1", QUOTE)], target_rows=[NS(match={"StudyID": "A1"})],
                   changes=[ch("Nope", "", "2", ["e1"])])
    assert any("Unknown KB column" in e for e in run(bad_col)[0])


def test_unverifiable_evidence_and_missing_ids(kb):
    p = prop("recruit",
             evidence=[ev("e3", tool="locator-0-2"),            # call errored upstream
                       ev("e4", "Viral load measured every day with PCR in forty people")],
             changes=[ch("Load", None, "1", []), ch("Time", None, "0", ["e9"])])
    errors, _ = run(p)
    assert sum("not verifiable" in e for e in errors) == 2
    assert any("has no evidence_ids" in e for e in errors)
    assert any("missing evidence e9" in e for e in errors)


def test_tool_call_id_evidence_ok(kb):
    p = prop("recruit", evidence=[ev("e2", tool="locator-0-1")], changes=[ch("Load", None, "1", ["e2"])])
    assert run(p)[0] == []


def test_recruit_duplicate_warning(kb):
    p = prop("recruit", evidence=[ev("e2", tool="locator-0-1")],
             changes=[ch("Load", None, "1", ["e2"])], source_doi="10.0000/p1")
    assert any("already has 2 row" in w for w in run(p)[1])


def test_dai_recruit_and_standalone(kb):
    dai = make_record("p2", "DAI")
    p = prop("recruit", evidence=[ev("e2", tool="locator-0-1")], changes=[ch("Load", None, "1", ["e2"])])
    assert any("DAI" in w for w in run(p, dai)[1])
    assert checks.validate(prop("no_action"), PAPER, None) == ([], [])
