import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'eval' / 'scripts'))
from attribute_failures import attribute_label, wrong_facts  # noqa: E402


def facts(**values):
    base = {'in_domain': 'yes', 'empirical': 'new_data', 'granularity': 'individual_longitudinal',
            'data_exists': 'yes', 'access': 'public', 'kb_relation': 'unknown'}
    return {k: {'value': v} for k, v in {**base, **values}.items()}


def test_curator_label_implies_fact_values():
    assert wrong_facts('DE', facts()) == []
    assert wrong_facts('DE-NEA', facts()) == ['access']
    assert wrong_facts('DE', facts(granularity='aggregate')) == ['granularity']
    # A data-may-exist paper is wrongly excluded, not a rule decision.
    assert wrong_facts('DME', facts(granularity='aggregate', data_exists='maybe')) == ['granularity']
    assert wrong_facts('DME', facts(empirical='model_only')) == ['empirical']
    # Any one exclusion fits NA; none found blames the measurement design first.
    assert wrong_facts('NA', facts(data_exists='no')) == []
    assert wrong_facts('NA', facts()) == ['granularity']


def test_label_causes_when_facts_fit():
    rec = {'label': {'rule': 'R0: evidence or access verification unresolved'},
           'trace': ['verifier: label DME (R0); UNSUPPORTED empirical: no quote']}
    assert attribute_label(rec, 'MO', 'MO', 'DME')['cause'] == 'grounding'
    assert attribute_label({'label': {'rule': 'R4'}}, 'DME', 'DME', 'DE')['cause'] == 'curator_check'
    assert attribute_label({'label': {'rule': 'R1b'}}, 'MO', 'MO', 'NA')['cause'] == 'decision'
