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


def test_mcnemar_exact():
    from evaluate import mcnemar_exact
    assert mcnemar_exact([True] * 5, [True] * 5) == 1.0
    assert mcnemar_exact([True] * 8, [False] * 8) < 0.01


def test_example_paper_meta_matches_schema():
    import json
    from pathlib import Path
    import jsonschema
    root = Path(__file__).resolve().parents[1]
    jsonschema.validate(json.loads((root / "fixtures" / "example_paper.meta.json").read_text()),
                        json.loads((root / "schemas" / "paper_meta.schema.json").read_text()))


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
