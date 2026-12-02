"""Structural previews need scientific review; retries must recover new evidence."""
from types import SimpleNamespace

from config import Config
from core.data_access import assess_access, verify_table
from core.steps import init_state, after_verifier


def test_milk_scores_cannot_establish_relevant_public_pathogen_data():
    result = verify_table([['Animal ID', 'Day post inoculation', 'FR color'], ['A', 1, 2], ['A', 2, 3]],
        {'file': 'clinical.xlsx', 'sheet': 'Milk Scoring'},
        {'individual_id': 'Animal ID', 'time': 'Day post inoculation', 'measurement': 'FR color'}, 'read_spreadsheet')
    assert result['verification_scope'] == 'structure_only'
    call = {'id': 'locator-0-1', 'tool': 'verify_data_access', 'result': result}
    facts = {'data_exists': {'value': 'yes'}, 'access': {'value': 'public', 'evidence': [{'tool_call_id': call['id']}]}}
    access = assess_access(facts, [call])
    assert access['status'] == 'unverified'
    assert access['issues']


def test_post_critic_field_gap_gets_remaining_retry():
    state = init_state('p1')
    state.update(inspection={'status': 'complete'}, missing_fields=['Units'], debate_round=3, replans=1)
    assert after_verifier(state, Config()) == 'planner'
    state['replans'] = Config().max_replans
    assert after_verifier(state, Config()) == 'gate'


def test_targeted_context_finds_methods_beyond_first_keyword_matches():
    from core.tools import ToolBox
    paper = {'id': 'x', 'meta': {'doi': '10.1/x', 'title': 'x'}, 'sections': {
        'Introduction': 'Ct values are discussed. ' * 8,
        'Methods': 'Measurements were made by RT-qPCR and reported as Ct values.'}}
    result = ToolBox(paper, 'reader', 'recovery').call('read_required_context', {'fields': ['Units'], 'offset': 4})['result']
    assert not result.get('error')
    assert any(x['section'] == 'Methods' for x in result['snippets']['Units'])


def test_first_pass_ranks_pathogen_sheets_by_name_and_content():
    from core.inspection import inspect_data
    class Backend:
        def data_sources(self):
            return {'status': 'complete', 'sources': [{'url': 'https://example.org/data', 'file': 'raw.xlsx', 'format': '.xlsx'}]}
        def peek_table(self, url, file, sheet=None):
            heads = {'Fig_4b': [['', 'Viral RT-qPCR (TCID50 equivalent/ml)'], ['DAY', 'Cow #4', 'Cow #11'], ['1', '10', '20'], ['2', '30', '40']],
                     'Viral Load': [['id', 'day', 'copies/mL'], ['A', 0, 100], ['A', 1, 10]],
                     'Fig_6a': [['', 'VN antibody titer'], ['DAY', 'Cow #4'], ['1', '8']]}
            return {'sheet': sheet or 'Notes', 'sheets': ['Notes', 'Notes2', 'Notes3', 'Fig_6a', 'Fig_4b', 'Viral Load'],
                    'head': heads.get(sheet, [['Notes only']])}
    class LLM:
        def complete(self, *args, **kwargs):return {'mappings': []}
    ctx = SimpleNamespace(cfg=Config(), llm=LLM(), tool_backend=Backend())
    first = inspect_data(init_state('p1'), ctx)
    opened = {p.get('sheet') for p in first['inspection']['previews']}
    assert {'Fig_4b', 'Viral Load'} <= opened and 'Fig_6a' not in opened   # antibody sheet ranked down


def _review_case(column='log10_copies_per_mL'):
    from core.data_access import verify_table
    state = init_state('p1')
    call = {'id': 'locator-0-1', 'tool': 'verify_data_access', 'args': {}, 'result': verify_table(
        [['animal_id', 'day', column], ['A', 0, 10], ['A', 1, 5]], {'file': 'raw.csv'},
        {'individual_id': 'animal_id', 'time': 'day', 'measurement': column}, 'read_csv')}
    state['tool_log'] = [call]
    item = {'source_id': call['id'], 'relevance': 'relevant', 'measurement_kind': 'pathogen_load',
        'biomarker': 'pathogen load', 'units': 'log10 copies/mL', 'assay': 'RT-qPCR', 'reason': 'Individual pathogen kinetics.',
        'evidence': {key: [f"{call['id']}/{key}/{i}" for i in range(2 if key == 'individual_time' else 1)]
                     for key in ('measurement','units','assay','individual_time')}}
    return state, item


def test_reader_and_critic_evidence_required_before_public_handoff():
    from core.source_review import review_sources
    state, item = _review_case()
    class LLM:
        roles = []
        def complete(self, role, *args, **kwargs):
            self.roles.append(role);return {'sources': [item]}
    llm = LLM();update = review_sources(state, SimpleNamespace(cfg=Config(), llm=llm))
    assert llm.roles == ['reader.sources', 'critic.sources']
    assert update['source_reviews'][item['source_id']]['status'] == 'relevant'
    assert assess_access(update['facts'], state['tool_log'], update['source_reviews'])['status'] == 'verified'


def test_milk_score_is_rejected_even_if_both_models_misclassify_it():
    from core.source_review import review_sources
    state, item = _review_case('FR color')
    class LLM:
        def complete(self, *args, **kwargs):return {'sources': [item]}
    update = review_sources(state, SimpleNamespace(cfg=Config(), llm=LLM()))
    assert update['source_reviews'][item['source_id']]['status'] == 'irrelevant'
    assert not update['facts']


def test_critic_disagreement_and_invented_quotes_do_not_verify_science():
    from copy import deepcopy
    from core.source_review import review_sources
    for failure in ('critic_disagrees', 'fabricated_quote'):
        state, item = _review_case()
        class LLM:
            def complete(self, role, *args, **kwargs):
                result = deepcopy(item)
                if failure == 'critic_disagrees' and role == 'critic.sources':result['relevance'] = 'uncertain'
                if failure == 'fabricated_quote':result['evidence']['measurement'][0] = 'invented/evidence/id'
                return {'sources': [result]}
        update = review_sources(state, SimpleNamespace(cfg=Config(), llm=LLM()))
        assert update['source_reviews'][item['source_id']]['status'] == 'uncertain'
        assert not update['facts']


def test_source_review_budget_fails_closed_without_model_calls():
    from core.source_review import review_sources
    state, item = _review_case()
    class LLM:
        def complete(self, *args, **kwargs):raise AssertionError('Budget exhausted')
    update = review_sources(state, SimpleNamespace(cfg=Config(max_source_reviews=0), llm=LLM()))
    assert update['source_reviews'][item['source_id']]['status'] == 'uncertain'
    assert not update['facts']


def test_recovery_budget_and_visited_sources_are_not_reset_by_replans():
    from core.inspection import inspect_data
    class Backend:
        def data_sources(self):return {'status': 'complete', 'sources': [
            {'url': 'https://example.org', 'file': f'{i}.csv', 'format': '.csv'} for i in range(20)]}
        def peek_table(self, url, file, sheet=None):return {'head': [['id','day','load'],['A',0,1],['A',1,2]]}
    class LLM:
        def complete(self, *args, **kwargs):return {'mappings': []}
    state = init_state('p1');ctx = SimpleNamespace(cfg=Config(), llm=LLM(), tool_backend=Backend())
    for replan in (0,1,2,3):
        state['replans'] = replan;out = inspect_data(state,ctx)
        state['tool_log'] += out.pop('tool_log', []);state.update(out)
    assert state['inspection']['followup_previews'] == 4
    files = [p['file'] for p in state['inspection']['previews'] if p.get('file')]
    assert len(files) == 10 and len(set(files)) == 10


def test_full_graph_reconciles_and_retries_after_critic_changes_eligibility():
    import json
    from copy import deepcopy
    from pathlib import Path
    from core.llm import MockLLM
    from screener_graph import screen_paper
    from core.paper import FIXTURES
    script = json.loads((FIXTURES/'mock_responses.json').read_text())['p1']
    class LLM(MockLLM):
        extracted = 0
        reconciled = 0
        critics = 0
        planners = 0
        def complete(self, role, paper_id, *args, **kwargs):
            if role == 'planner':
                self.planners += 1
                return {'study_type':'animal','focus':'Resolve units after eligibility changes.','reflection':'Review exact units header.'}
            if role.startswith('reader.defend'):
                if role.endswith('.step'):return {'action':'finish','args':{}}
                return {'responses':[{'fact':'granularity','changed':True,'value':'individual_longitudinal',
                    'evidence':[{'quote':'Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.','section':'Results'}]}]}
            if role == 'critic':
                self.critics += 1
                if self.critics == 1:return {'verdicts':[{'fact':'granularity','position':'challenge','proposed_value':'individual_longitudinal',
                    'evidence':[{'quote':'Nasal viral load (log10 copies/mL) by day after inoculation for each of the 12 ferrets.','section':'Results'}]}]}
            if role == 'critic.final':return {'verdicts':[{'fact':'granularity','position':'agree','evidence':[]}]}
            if role == 'reader.step' and self.extracted:return {'action':'finish','args':{}}
            if role == 'reader.final':
                out = deepcopy(script['reader.final'][0]);self.extracted += 1
                if self.extracted == 1:out['facts']['granularity']['value'] = 'aggregate'
                return out
            if role == 'reader.reconcile':
                self.reconciled += 1;out = deepcopy(script['reader.reconcile'][0])
                # Wrong once: the verifier now rejects 'aggregate' against the verified individual-level
                # table immediately, and the retry has no new Units sentences to offer a second time.
                if self.reconciled <= 1:
                    out['facts']['granularity']['value'] = 'aggregate';out['necessary']['Units'] = 'missing'
                return out
            return super().complete(role,paper_id,*args,**kwargs)
    llm = LLM(Config());record = screen_paper('p1',SimpleNamespace(cfg=Config(),llm=llm))
    assert record['label']['derived'] == 'DE'
    # The scripted 'aggregate' claim quotes per-ferret data, so it is also unsupported: up to two replans.
    assert 1 <= record['path']['replans'] <= 2 and llm.planners == record['path']['replans'] + 1
    # The verifier now rejects an 'aggregate' claim that conflicts with the verified individual-level
    # table, so the correction may come from verification before the Critic has to challenge it.
    assert llm.critics >= 1 and llm.reconciled >= 2
    assert {x['cycle'] for x in record['path']['debate']} <= {0, 1, 2}
    assert not record['review']['required']


def test_duplicate_calls_share_review_and_uncertainty_can_retry_with_feedback():
    from copy import deepcopy
    from core.source_review import review_sources
    state, item = _review_case()
    alias = deepcopy(state['tool_log'][0]);alias['id'] = 'locator-1-1';state['tool_log'].append(alias)
    class LLM:
        calls = 0
        fix = False
        def complete(self, role, pid, system, user, schema, **kwargs):
            self.calls += 1;out = deepcopy(item)
            if self.fix:assert 'units evidence missing or not an exact quote' in user
            else:out['evidence']['units'][0] = 'invented/units/id'
            return {'sources': [out]}
    llm = LLM();ctx = SimpleNamespace(cfg=Config(),llm=llm)
    first = review_sources(state,ctx);assert llm.calls == 2
    assert first['source_reviews'][alias['id']]['status'] == 'uncertain'
    state['tool_log'] += first.pop('tool_log', []);state.update(first);state['replans'] = 1;llm.fix = True
    second = review_sources(state,ctx);assert llm.calls == 4
    assert second['source_reviews'][alias['id']]['status'] == 'relevant'
    assert second['source_reviews'][alias['id']]['attempts'] == 2


def test_scale_misreading_is_uncertain_not_permanently_irrelevant():
    # Hakki 2022: both models called linear copies "irrelevant" (measurement_kind unknown) by
    # comparing the first rows with the paper's log10 medians. Only a named wrong kind is final.
    from copy import deepcopy
    from core.source_review import review_sources
    for kind, expected in (('unknown', 'uncertain'), ('calibration', 'irrelevant'),
                           ('other_biomarker', 'irrelevant')):
        state, item = _review_case()
        misread = {**deepcopy(item), 'relevance': 'irrelevant', 'measurement_kind': kind,
                   'reason': 'values like 1 and 990 do not match the log10 median of 8.4'}
        class LLM:
            def complete(self, *args, **kwargs):return {'sources': [misread]}
        update = review_sources(state, SimpleNamespace(cfg=Config(), llm=LLM()))
        assert update['source_reviews'][item['source_id']]['status'] == expected, kind


def _table_result(tmp_path, rows, columns):
    import csv
    path = tmp_path / 'trajectories.csv'
    with open(path, 'w', newline='') as f:csv.writer(f).writerows(rows)
    return {'location': {'local_path': str(path), 'file': 'trajectories.csv'}, 'columns': columns}


def test_measurement_summary_covers_the_whole_table_and_reports_log10_peaks(tmp_path):
    from core.source_review import measurement_summary
    rows = [['participant', 'day', 'copy']]
    for pid, loads in (('1', [1, 990, 1e8, 1e6]), ('2', [1, 5e3, 1e9, 1e7]), ('3', [2, 3e8, '.', 10])):
        rows += [[pid, day, load] for day, load in enumerate(loads)]
    s = measurement_summary(_table_result(tmp_path, rows, {'individual_id': 'participant', 'time': 'day',
                                                            'measurement': 'copy'}))
    assert s['individuals'] == 3 and s['rows_with_values'] == 11 and s['max'] == 1e9
    assert s['median_individual_peak'] == 3e8 and s['log10_of_median_individual_peak'] == 8.48


def test_measurement_summary_reads_wide_tables_and_fails_quietly(tmp_path):
    from core.data_access import WIDE
    from core.source_review import measurement_summary
    rows = [['DAY', 'Cow #4', 'Cow #11'], [1, 100, 10], [2, 1000, 'ND'], [3, 10, 100000]]
    s = measurement_summary(_table_result(tmp_path, rows, {'individual_id': f'{WIDE}: Cow #4, Cow #11',
                                                            'time': 'DAY', 'measurement': 'cell values'}))
    assert s['individuals'] == 2 and s['median_individual_peak'] == 50500 and s['max'] == 100000
    assert measurement_summary({'location': {}, 'columns': {}}) is None
    assert measurement_summary(_table_result(tmp_path, rows, {'individual_id': 'missing', 'measurement': 'x'})) is None
