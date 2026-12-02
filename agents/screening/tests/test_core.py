"""Unit tests for the deterministic parts: label rules, quote checks, tool refs, curator parsing."""
import pytest

from core.paper import load_paper, quote_in_paper
from core.rules import derive_label
from core.steps import evidence_ok, parse_curator_answer
from core.tools import ToolBox

from core.schema import NECESSARY_FIELDS

ALL = {k: 'present' for k in NECESSARY_FIELDS}

BASE = {"in_domain": "yes", "empirical": "new_data", "granularity": "individual_longitudinal",
        "data_exists": "yes", "access": "public", "kb_relation": "new"}


@pytest.mark.parametrize("change,necessary,label,deciding", [
    ({}, ALL, "DE", ["data_exists", "access"]),
    ({}, {**ALL, "Units": "missing"}, "DME", ["data_exists", "access"]),
    ({"access": "on_request"}, ALL, "DE-NEA", ["data_exists", "access"]),
    ({"data_exists": "maybe", "access": "unknown"}, ALL, "DME", ["data_exists", "access"]),
    ({"granularity": "aggregate"}, ALL, "NA", ["granularity"]),
    ({"empirical": "model_only"}, ALL, "MO", ["empirical"]),
    ({"kb_relation": "preprint_of"}, ALL, "DME", ["kb_relation"]),
    ({"in_domain": "no", "kb_relation": "same_doi"}, ALL, "NA", ["in_domain"]),  # rule order
])
def test_label_rules(change, necessary, label, deciding):
    got, _, dec = derive_label({**BASE, **change}, necessary)
    assert got == label and dec == deciding


def test_quote_check_accepts_real_and_rejects_fabricated():
    p = load_paper("p5")
    assert quote_in_paper("Mosquitoes were pooled by trap and species, with up to 50 mosquitoes per pool.", p)
    assert quote_in_paper("mosquitoes were  pooled by trap and species", p)  # case/space tolerant
    assert not quote_in_paper("Each mosquito was sampled daily over the season.", p)
    assert not quote_in_paper("pooled", p)  # too short to count as evidence


def test_tool_evidence_must_exist_and_succeed():
    p = load_paper("p1")
    box = ToolBox(p, "locator", 0)
    ok_call = box.call("list_repo_files", {"url": "https://github.com/example-lab/ferret-shedding"})
    bad_call = box.call("list_repo_files", {"url": "https://github.com/nope/nope"})
    assert evidence_ok([{"tool_call_id": ok_call["id"]}], p, box.calls)[0]
    assert not evidence_ok([{"tool_call_id": bad_call["id"]}], p, box.calls)[0]
    assert not evidence_ok([{"tool_call_id": "locator-9-9"}], p, box.calls)[0]
    assert not evidence_ok([], p, box.calls)[0]


def test_tools_respect_role_permissions():
    box = ToolBox(load_paper("p1"), "librarian", 0)
    assert "error" in box.call("read_section", {"name": "Methods"})["result"]


@pytest.mark.parametrize("answer,label,decision", [
    ("", "DAI", "accept"), ("accept", "DAI", "accept"), ("DE", "DE", "override"),
    ("de-nea because figure only", "DE-NEA", "override"), ({"label": "DAI"}, "DAI", "accept"),
])
def test_curator_answer_parsing(answer, label, decision):
    got = parse_curator_answer(answer, "DAI")
    assert got["label"] == label and got["decision"] == decision


def test_value_probs_from_token_logprobs():
    import json, math
    from core.llm import value_probs
    parsed = {"facts": {"access": {"value": "on_request", "evidence": []},
                        "data_exists": {"value": "yes", "evidence": []}}}
    text = json.dumps(parsed)
    # tokenise crudely: every character is a token; value characters get logprob -0.1 each
    spans = []
    for fact, d in parsed["facts"].items():
        i = text.find(f'"{fact}"'); k = text.find('"', text.find(":", text.find('"value"', i)) + 1)
        spans.append((k + 1, k + 1 + len(d["value"])))
    toks = [{"token": ch, "logprob": -0.1 if any(s <= n < e for s, e in spans) else 0.0}
            for n, ch in enumerate(text)]
    probs = value_probs(toks, parsed)
    assert math.isclose(probs["access"], math.exp(-0.1 * len("on_request")), rel_tol=1e-3)
    assert math.isclose(probs["data_exists"], math.exp(-0.3), rel_tol=1e-3)


def test_model_for_tiers():
    from config import Config
    c = Config()
    assert c.model_for("reader.step", "small") == c.models["small"]["reader"]
    assert c.model_for("critic.final", "large") == "gpt-oss:20b"
    for tier in c.models:  # the Critic must not share the Reader's model family
        assert c.models[tier]["critic"].split(":")[0][:4] != c.models[tier]["reader"].split(":")[0][:4]




def test_example_paper_meta_matches_schema():
    import json
    from pathlib import Path
    import jsonschema
    root = Path(__file__).resolve().parents[1]
    jsonschema.validate(json.loads((root / "tests" / "fixtures" / "example_paper.meta.json").read_text()),
                        json.loads((root.parent / "schemas" / "paper_meta.schema.json").read_text()))


def test_quotes_accept_typographic_hyphens_but_reject_broken_words():
    from core.paper import quote_in_paper
    paper = {'text': 'Individual non\u2010household contacts were sampled daily.'}
    assert quote_in_paper('Individual non-household contacts were sampled daily.', paper)
    assert not quote_in_paper('Individual non-household con- tacts were sampled daily.', paper)


def test_pooled_vector_surveillance_is_eligible_but_pooled_host_data_is_not():
    from core.rules import assess_eligibility, derive_label
    base = {'in_domain': 'yes', 'empirical': 'new_data'}
    pooled = assess_eligibility({**base, 'granularity': 'pooled_vector'})
    assert pooled['status'] == 'eligible' and 'pooled vector' in pooled['rule']
    assert assess_eligibility({**base, 'granularity': 'aggregate'})['label'] == 'NA'
    fields = {k: 'present' for k in ('Pathogen', 'TimeDays', 'Biomarker', 'BiomarkerQuantity', 'AssayType',
                                     'Units', 'DOI', 'IndivSpecies')} | {'IndivID': 'assignable'}
    label = derive_label({**base, 'granularity': 'pooled_vector', 'data_exists': 'yes', 'access': 'public'}, fields)
    assert label[0] == 'DE'


def test_granularity_schema_offers_pooled_vector():
    from core.schema import FACT_VALUES
    assert 'pooled_vector' in FACT_VALUES['granularity']


# Bug condition exploration test for the screener missing-argument nudge bugfix.
# Spec: .kiro/specs/screener-tool-arg-error-nudge
# Property 1 (Bug Condition): when a required-argument tool is dispatched through
# ToolBox.call with the required argument missing, the returned error should be
# actionable -- it must name the model-facing tool, name each missing required
# argument, and instruct the model to retry supplying it.
#
# This encodes the EXPECTED (post-fix) behavior. On the UNFIXED code it FAILS
# because the except-TypeError branch returns the bare
#   "bad arguments: ToolBox._t_<name>() missing 1 required positional argument: '<arg>'"
# which names neither the model-facing tool nor a retry instruction.
@pytest.mark.parametrize("role,tool,arg", [
    ("reader", "read_section", "name"),
    ("locator", "list_repo_files", "url"),
])
def test_missing_required_arg_error_is_actionable(role, tool, arg):
    box = ToolBox(load_paper("p1"), role, 0)
    result = box.call(tool, {})["result"]
    assert "error" in result, f"expected an error result for {tool} with empty args, got {result!r}"
    error = result["error"]
    # names the model-facing tool
    assert tool in error, f"error should name the tool '{tool}', got: {error!r}"
    # names the missing required argument
    assert arg in error, f"error should name the missing argument '{arg}', got: {error!r}"
    # instructs the model to retry supplying the argument
    assert "retry" in error.lower(), f"error should instruct a retry, got: {error!r}"


# Preservation tests for the screener missing-argument nudge bugfix.
# Spec: .kiro/specs/screener-tool-arg-error-nudge
# Property 2 (Preservation): for every dispatch where isBugCondition is FALSE,
# ToolBox.call must behave exactly as it does today -- valid calls dispatch and
# return their normal result, the unavailable-tool error is unchanged, other
# TypeErrors still surface as a bare "bad arguments: ..." error, and self.calls
# logging is unchanged.
#
# Observation-first: these assertions capture the CURRENT (unfixed) behavior, so
# they PASS on unfixed code and will continue to pass after the fix (Task 3).
REPO_URL = "https://github.com/example-lab/ferret-shedding"


def test_preservation_valid_dispatch_returns_normal_result():
    # Requirement 3.1: a call with every required argument present dispatches to
    # _t_<name> and returns its normal (non-error) result.
    box = ToolBox(load_paper("p1"), "locator", 0)
    result = box.call("list_repo_files", {"url": REPO_URL})["result"]
    assert "error" not in result, f"valid list_repo_files should not error, got {result!r}"
    assert "files" in result and isinstance(result["files"], list)

    lib = ToolBox(load_paper("p1"), "librarian", 0)
    kb = lib.call("kb_lookup", {"query": "10.1038/s41467-023-41941-z"})["result"]
    assert "error" not in kb, f"valid kb_lookup should not error, got {kb!r}"
    assert "record_count" in kb


def test_preservation_unavailable_tool_error_unchanged():
    # Requirement 3.2: a tool not permitted for the role still returns the exact
    # "not available" error (mirrors test_tools_respect_role_permissions).
    box = ToolBox(load_paper("p1"), "librarian", 0)
    result = box.call("read_section", {"name": "Methods"})["result"]
    assert result == {"error": "tool 'read_section' not available to librarian"}


def test_preservation_other_typeerror_still_surfaces_as_bare_error():
    # Requirement 3.3: a TypeError that is NOT a missing required argument
    # (here, an unexpected keyword argument) still surfaces as a bare
    # "bad arguments: ..." error and is not reframed or masked as success.
    box = ToolBox(load_paper("p1"), "locator", 0)
    # list_repo_files(url) -- supply the required url AND an unexpected kwarg.
    result = box.call("list_repo_files", {"url": REPO_URL, "bogus": 1})["result"]
    assert "error" in result, f"unexpected-kwarg call should error, got {result!r}"
    assert result["error"].startswith("bad arguments:"), result["error"]
    assert "files" not in result  # not masked as a successful dispatch


def test_preservation_calls_logging_unchanged():
    # Requirement 3.4: every call appends exactly one well-formed entry to
    # self.calls with id "{agent}-{attempt}-{n}" and keys agent/tool/args/result,
    # for both the valid path and the (currently bare) error path.
    box = ToolBox(load_paper("p1"), "locator", 2)
    assert box.calls == []

    first = box.call("list_repo_files", {"url": REPO_URL})
    assert len(box.calls) == 1 and box.calls[-1] is first
    assert first["id"] == "locator-2-1"
    assert set(first) == {"id", "agent", "tool", "args", "result"}
    assert first["agent"] == "locator" and first["tool"] == "list_repo_files"
    assert first["args"] == {"url": REPO_URL}

    # A dispatch that currently errors (missing required arg) still logs identically.
    second = box.call("list_repo_files", {})
    assert len(box.calls) == 2 and box.calls[-1] is second
    assert second["id"] == "locator-2-2"
    assert set(second) == {"id", "agent", "tool", "args", "result"}
    assert second["args"] == {}


# Bug condition exploration test for the librarian kb_lookup default-DOI bugfix.
# Spec: .kiro/specs/librarian-kb-lookup-default-doi
# Property 1 (Bug Condition): when the librarian dispatches kb_lookup through
# ToolBox.call with a missing or blank `query`, the fix defaults `query` to the
# paper DOI (paper['meta']['doi']) and executes the lookup, returning the same
# successful result the provenance path obtains for that DOI.
#
# This encodes the EXPECTED (post-fix) behavior. On the UNFIXED code it FAILS
# because the empty/blank-query librarian kb_lookup returns the argument-nudge
# error {"error": "kb_lookup requires `query`: ..."} instead of running the
# lookup. Paper p1 has a known DOI (10.0000/synthetic.p1).
@pytest.mark.parametrize("empty_args", [
    {},
    {"query": "  "},
])
def test_librarian_kb_lookup_defaults_empty_query_to_doi(empty_args):
    doi = "10.0000/synthetic.p1"
    box = ToolBox(load_paper("p1"), "librarian", 0)
    entry = box.call("kb_lookup", empty_args)
    result = entry["result"]
    # The defaulted lookup executes successfully -- no argument-nudge error.
    assert "error" not in result, (
        f"expected a successful lookup for empty args {empty_args!r}, got {result!r}"
    )
    assert "record_count" in result, f"expected record_count in result, got {result!r}"
    # The query is defaulted to the paper DOI.
    assert entry["args"]["query"] == doi, (
        f"expected query defaulted to {doi!r}, got {entry['args']!r}"
    )
    # The result matches the explicit-DOI provenance-style call.
    explicit = ToolBox(load_paper("p1"), "librarian", 0).call(
        "kb_lookup", {"query": doi}
    )["result"]
    assert result.get("record_count") == explicit.get("record_count")
    assert result.get("status") == explicit.get("status")


# Preservation tests for the librarian kb_lookup default-DOI bugfix.
# Spec: .kiro/specs/librarian-kb-lookup-default-doi
# Property 2 (Preservation): for every dispatch where isBugCondition is FALSE
# -- i.e. anything that is NOT (librarian, kb_lookup, empty/blank query) --
# ToolBox.call must behave exactly as it does today. In particular:
#   - the missing-argument nudge still fires for the reader (read_section) and
#     locator (list_repo_files) empty-args cases,
#   - an explicit-query librarian kb_lookup (the provenance-style call) returns
#     its normal successful result unchanged,
#   - a librarian kb_lookup whose paper DOI is itself missing/blank STILL falls
#     through to the nudge (the default does not apply), and
#   - self.calls logging is unchanged (one entry per call, id/agent/tool/args/result).
#
# Observation-first: these assertions capture the CURRENT (unfixed) behavior, so
# they PASS on unfixed code and must continue to pass after the fix (Task 3).


@pytest.mark.parametrize("role,tool,arg", [
    ("reader", "read_section", "name"),
    ("locator", "list_repo_files", "url"),
])
def test_preservation_other_tool_nudge_unchanged(role, tool, arg):
    # Requirement 3.1: the reader/locator missing-argument nudge (the prior
    # screener-tool-arg-error-nudge behavior) is NOT a bug condition and must
    # keep returning the actionable nudge error naming the tool, the missing
    # argument, and a retry instruction.
    box = ToolBox(load_paper("p1"), role, 0)
    result = box.call(tool, {})["result"]
    assert "error" in result, f"expected an error result for {tool} with empty args, got {result!r}"
    error = result["error"]
    assert tool in error, f"error should name the tool '{tool}', got: {error!r}"
    assert arg in error, f"error should name the missing argument '{arg}', got: {error!r}"
    assert "retry" in error.lower(), f"error should instruct a retry, got: {error!r}"


def test_preservation_explicit_query_librarian_lookup_unchanged():
    # Requirement 3.2: a librarian kb_lookup with an explicit non-empty `query`
    # (exactly what the provenance path sends) is NOT a bug condition and returns
    # its normal successful result unchanged -- no error, carries record_count,
    # and the supplied query is used verbatim.
    box = ToolBox(load_paper("p1"), "librarian", 0)
    entry = box.call("kb_lookup", {"query": "10.0000/synthetic.p1"})
    result = entry["result"]
    assert "error" not in result, f"explicit-query kb_lookup should not error, got {result!r}"
    assert "record_count" in result, f"expected record_count in result, got {result!r}"
    assert result["status"] == "available"
    # The supplied query is used verbatim (not rewritten) and echoed in the result.
    assert entry["args"]["query"] == "10.0000/synthetic.p1"
    assert result["query"] == "10.0000/synthetic.p1"


@pytest.mark.parametrize("doi", ["", "   ", None])
def test_preservation_missing_or_blank_doi_falls_through_to_nudge(doi):
    # Requirement 3.3 (edge case guarding Requirement 2.2): when the paper DOI is
    # itself missing/blank, the default does NOT apply, so an empty-args librarian
    # kb_lookup STILL returns the missing-`query` nudge and never runs the lookup
    # with an empty query. On unfixed code any empty-args librarian call already
    # yields the nudge, so this passes now and must keep passing after the fix.
    paper = load_paper("p1")
    paper["meta"] = {**paper["meta"], "doi": doi}
    box = ToolBox(paper, "librarian", 0)
    entry = box.call("kb_lookup", {})
    result = entry["result"]
    assert "error" in result, f"blank/missing-DOI empty kb_lookup should nudge, got {result!r}"
    error = result["error"]
    assert "kb_lookup" in error and "query" in error and "retry" in error.lower(), error
    # The lookup is never invoked with an empty query: args stay empty, not a blank DOI.
    assert entry["args"] == {}


def test_preservation_librarian_calls_logging_unchanged():
    # Requirement 3.4: every librarian call appends exactly one well-formed entry
    # to self.calls with id "{agent}-{attempt}-{n}" and keys agent/tool/args/result,
    # for both the valid explicit-query path and the (currently nudged) empty path.
    box = ToolBox(load_paper("p1"), "librarian", 3)
    assert box.calls == []

    first = box.call("kb_lookup", {"query": "10.0000/synthetic.p1"})
    assert len(box.calls) == 1 and box.calls[-1] is first
    assert first["id"] == "librarian-3-1"
    assert set(first) == {"id", "agent", "tool", "args", "result"}
    assert first["agent"] == "librarian" and first["tool"] == "kb_lookup"
    assert first["args"] == {"query": "10.0000/synthetic.p1"}

    # The empty-args dispatch (nudge on unfixed code) still logs identically.
    second = box.call("kb_lookup", {})
    assert len(box.calls) == 2 and box.calls[-1] is second
    assert second["id"] == "librarian-3-2"
    assert set(second) == {"id", "agent", "tool", "args", "result"}
    assert second["agent"] == "librarian" and second["tool"] == "kb_lookup"
