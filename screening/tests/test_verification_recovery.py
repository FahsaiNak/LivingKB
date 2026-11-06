"""Evidence selection must attach source text; technical gaps must not create curator work."""
import json
from types import SimpleNamespace
from config import Config
from core.schema import NECESSARY_FIELDS
from core.steps import init_state, gate, finalize
from core.inspection import reconcile_fields


def test_field_selection_attaches_original_context_without_model_quotes():
    class LLM:
        def complete(self, role, pid, system, user, schema, **kw):
            choices = json.loads(user.split('FIELD_EVIDENCE_CHOICES:\n')[1].split('\nVerified source previews:')[0])
            doi = choices['DOI'][0]
            assert 'quote' not in schema['properties']['necessary_evidence']['properties']['DOI']['items']['properties']
            return {'facts': {}, 'necessary': {k: 'present' if k == 'DOI' else 'missing' for k in NECESSARY_FIELDS},
                    'necessary_evidence': {'DOI': [{'evidence_id': doi['evidence_id']}]}}
    state = init_state('p1')
    result = reconcile_fields(state, SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['necessary']['DOI'] == 'present'
    evidence = result['necessary_evidence']['DOI'][0]
    assert evidence['quote'].startswith('10.')
    assert evidence['tool_call_id'] == result['reconciliation']['context_tool_call_id']


def test_unknown_or_wrong_field_selection_cannot_support_a_field():
    class LLM:
        def complete(self, role, pid, system, user, schema, **kw):
            choices = json.loads(user.split('FIELD_EVIDENCE_CHOICES:\n')[1].split('\nVerified source previews:')[0])
            return {'facts': {}, 'necessary': {'Units': 'present', 'DOI': 'present'},
                    'necessary_evidence': {'Units': [{'evidence_id': choices['DOI'][0]['evidence_id']}],
                                           'DOI': [{'evidence_id': 'invented'}]}}
    result = reconcile_fields(init_state('p1'), SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['necessary']['Units'] == result['necessary']['DOI'] == 'missing'
    assert set(result['reconciliation']['rejected_fields']) == {'Units', 'DOI'}


def record_for(**changes):
    state = init_state('p1')
    state.update(label='DME', rule='Unresolved', route='full', critic_agreed=True, **changes)
    ctx = SimpleNamespace(cfg=Config(), llm=SimpleNamespace(usage={}))
    state.update(gate(state, ctx))
    return finalize(state, ctx)['record']


def test_missing_field_creates_recovery_task_without_curator_task():
    record = record_for(missing_fields=['Units'])
    assert record['verification_resolution']['route'] == 'recovery_needed'
    assert record['verification_resolution']['tasks'][0]['fields'] == ['Units']
    assert record['final_label'] is None
    assert not any(t['type'] == 'curator_review' for t in record['human_tasks'])


def test_critic_disagreement_remains_human_review_even_with_technical_gap():
    record = record_for(missing_fields=['Units'], unresolved=['granularity'])
    assert record['verification_resolution']['route'] == 'human_review'
    assert record['verification_resolution']['tasks']
    assert any(t['type'] == 'curator_review' for t in record['human_tasks'])


def test_figure_only_location_routes_to_visual_recovery_without_claiming_de():
    record = record_for(data_access={'status':'source_verified'})
    assert record['verification_resolution']['route'] == 'recovery_needed'
    assert any(t['type'] == 'inspect_figure' for t in record['verification_resolution']['tasks'])
    assert record['final_label'] is None


def test_technical_recovery_does_not_interrupt_for_a_curator():
    from core.steps import after_gate
    state = init_state('p1')
    state.update(label='DME', rule='Unresolved', route='full', critic_agreed=True, missing_fields=['Units'])
    state.update(gate(state, SimpleNamespace()))
    assert after_gate(state) == 'finalize'
