"""Required inspection uses actual sources, not model-invented paths."""
from types import SimpleNamespace

from config import Config
from core.paper import load_paper


def test_harness_verifies_real_source_when_locator_does_nothing():
    from core.inspection import inspect_data
    from core.steps import init_state
    class LLM:
        def complete(self, role, pid, system, user, schema, **kwargs):
            assert role == 'locator.map_sources'
            assert 'shedding_per_animal.csv' in user
            assert 'animal_id' in user
            return {'mappings': [{'source_id': 'file-0', 'relevance': 'individual_kinetics',
                'id_column': 'animal_id', 'time_column': 'day', 'value_column': 'log10_copies_per_mL',
                'reason': 'Repeated viral loads for each ferret.'}]}
    state = init_state('p1')
    result = inspect_data(state, SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['inspection']['status'] == 'complete'
    assert not result.get('facts')  # Structure alone cannot establish relevant public data.
    assert any(c['tool'] == 'verify_data_access' and c['result']['status'] == 'verified'
               for c in result['tool_log'])


def test_mapping_cannot_introduce_an_unknown_file():
    from core.inspection import inspect_data
    from core.steps import init_state
    class LLM:
        def complete(self, *args, **kwargs):
            return {'mappings': [{'source_id': 'invented.csv', 'relevance': 'individual_kinetics',
                'id_column': 'animal_id', 'time_column': 'day', 'value_column': 'load', 'reason': ''}]}
    result = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(), llm=LLM()))
    assert not result.get('facts')
    assert result['inspection']['mapping_errors']
    assert not any(c['tool'] == 'verify_data_access' for c in result['tool_log'])


def test_missing_fields_trigger_reader_retry_without_unsupported_facts():
    from core.steps import init_state, after_verifier, planner
    state = init_state('p1')
    state.update(owners_ran=1, missing_fields=['Units'], unsupported=[], inspection={'status': 'complete'})
    assert after_verifier(state, Config()) == 'planner'
    class LLM:
        def complete(self, role, pid, system, user, schema, **kwargs):
            assert 'Units' in user
            return {'study_type': 'animal', 'focus': 'Review the units header.', 'reflection': 'Check source preview.'}
    result = planner(state, SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['owners_to_run'] == ['reader']


def test_reader_reconciles_units_from_real_header_with_field_evidence():
    from core.inspection import reconcile_fields
    from core.steps import init_state
    from core.tools import ToolBox
    from core.schema import NECESSARY_FIELDS
    box = ToolBox(load_paper('p1'), 'locator', 'inspect')
    call = box.call('verify_data_access', dict(url='https://github.com/example-lab/ferret-shedding',
        file='shedding_per_animal.csv', id_column='animal_id', time_column='day', value_column='log10_copies_per_mL'))
    class LLM:
        def complete(self, role, pid, system, user, schema, **kwargs):
            assert role == 'reader.reconcile'
            assert 'log10_copies_per_mL' in user
            return {'facts': {}, 'necessary': {k: 'present' if k == 'Units' else 'missing' for k in NECESSARY_FIELDS},
                'necessary_evidence': {'Units': [{'quote': 'log10_copies_per_mL', 'tool_call_id': call['id']}]}}
    state = init_state('p1');state.update(tool_log=box.calls, necessary={'Units': 'missing'}, inspection={'status': 'complete'})
    result = reconcile_fields(state, SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['necessary']['Units'] == 'present'
    assert result['necessary_evidence']['Units'][0]['tool_call_id'] == call['id']


def test_reader_cannot_reconcile_units_with_invented_header():
    from core.inspection import reconcile_fields
    from core.steps import init_state
    from core.schema import NECESSARY_FIELDS
    class LLM:
        def complete(self, *args, **kwargs):
            return {'facts': {}, 'necessary': {k: 'present' for k in NECESSARY_FIELDS},
                'necessary_evidence': {k: [{'quote': 'Imaginary units header never supplied',
                                          'tool_call_id': 'missing-tool'}] for k in NECESSARY_FIELDS}}
    state = init_state('p1');state.update(necessary={'Units': 'missing'}, inspection={'status': 'complete'})
    result = reconcile_fields(state, SimpleNamespace(cfg=Config(), llm=LLM()))
    assert result['necessary']['Units'] == 'missing'
    assert 'Units' in result['reconciliation']['rejected_fields']
    assert 'failed' in result['reconciliation']['missing_reasons']['Units']


def test_missing_field_retry_is_bounded():
    from core.steps import init_state, after_verifier
    state = init_state('p1')
    state.update(inspection={'status': 'budget_limited'}, missing_fields=['Units'], replans=Config().max_replans)
    assert after_verifier(state, Config()) == 'gate'


def test_verifier_cannot_skip_required_inspection():
    from core.steps import init_state, after_verifier
    assert after_verifier(init_state('p1'), Config()) == 'inspect_data'


def test_required_retries_name_missing_fields_in_curator_question():
    from core.steps import init_state, gate
    state = init_state('p1')
    state.update(label='DME', rule='R6b', missing_fields=['Units'], critic_agreed=True,
                 inspection={'status': 'complete'})
    update = gate(state, SimpleNamespace(cfg=Config()))
    assert 'Units' in update['question']
    assert 'No supported label yet' in update['question']
    assert 'leave review pending' in update['question']


def test_inspection_uses_actual_named_worksheet_after_notes_sheet():
    from core.inspection import inspect_data
    from core.steps import init_state
    class Backend:
        def data_sources(self):
            return {'status': 'complete', 'sources': [{'url': 'https://example.org/data', 'file': 'raw.xlsx', 'format': '.xlsx'}]}
        def peek_table(self, url, file, sheet=None):
            assert file == 'raw.xlsx'
            return {'sheet': sheet or 'Notes', 'sheets': ['Notes', 'Kinetics'],
                    'head': [['id', 'day', 'load'], ['A', 0, 100], ['A', 1, 10]]
                            if sheet == 'Kinetics' else [['Documentation only']]}
    class LLM:
        def complete(self, *args, **kwargs):
            return {'mappings': [{'source_id': 'file-0-sheet-1', 'relevance': 'individual_kinetics',
                                 'id_column': 'id', 'time_column': 'day', 'value_column': 'load',
                                 'reason': 'Individual time series.'}]}
    result = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(), llm=LLM(), tool_backend=Backend()))
    verified = [c for c in result['tool_log'] if c['tool'] == 'verify_data_access']
    assert verified[0]['args']['sheet'] == 'Kinetics'
    assert verified[0]['result']['status'] == 'verified'


def test_preview_budget_bounds_calls_and_reports_uninspected_sources():
    from core.inspection import inspect_data
    from core.steps import init_state
    class Backend:
        def data_sources(self):
            return {'status': 'complete', 'sources': [
                {'url': 'https://example.org/data', 'file': f'{i}.csv', 'format': '.csv'} for i in range(10)]}
        def peek_table(self, url, file, sheet=None):
            return {'head': [['id', 'day', 'load'], ['A', 0, 1], ['A', 1, 2]]}
    class LLM:
        def complete(self, *args, **kwargs):
            return {'mappings': []}
    result = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(max_inspection_previews=2), llm=LLM(), tool_backend=Backend()))
    assert result['inspection']['status'] == 'budget_limited'
    assert len(result['inspection']['previews']) == 2
    assert sum(c['tool'] == 'peek_table' for c in result['tool_log']) == 2
    assert sum(s['status'] == 'budget_limited' and bool(s.get('file'))
               for s in result['inspection']['inventory']) == 8
