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
                'necessary_evidence': {'Units': [{'evidence_id': 'Units:0'}]}}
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
    assert result['reconciliation']['missing_reasons']['Units'].startswith('Rejected:')


def test_missing_field_retry_is_bounded():
    from core.steps import init_state, after_verifier
    state = init_state('p1')
    state.update(inspection={'status': 'budget_limited'}, missing_fields=['Units'], replans=Config().max_replans)
    assert after_verifier(state, Config()) == 'gate'


def test_verifier_cannot_skip_required_inspection():
    from core.steps import init_state, after_verifier
    assert after_verifier(init_state('p1'), Config()) == 'inspect_data'


def test_required_retries_name_missing_fields_in_recovery_question():
    from core.steps import init_state, gate
    state = init_state('p1')
    state.update(label='DME', rule='R6b', missing_fields=['Units'], critic_agreed=True,
                 inspection={'status': 'complete'})
    update = gate(state, SimpleNamespace(cfg=Config()))
    assert 'Units' in update['question']
    assert 'No supported label yet' in update['question']
    assert 'Verification recovery queued' in update['question']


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


def test_preview_order_puts_the_papers_own_data_before_tool_test_files():
    from core.inspection import _priority
    sha = 'd4' * 32
    sources = [
        {'format': '.csv', 'file': f'p/data/{sha}-ACE-2_binding.csv',
         'url': 'https://raw.githubusercontent.com/cov-lineages/pangolin/x/tests/test-data/ACE-2_binding.csv'},
        {'format': '.csv', 'file': f'p/data/{sha}-params_saliva_VL.csv',
         'url': 'https://raw.githubusercontent.com/lab/model/x/Data/params_saliva_VL.csv'},
        {'format': '.pdf', 'file': f'p/data/{sha}-supplement-Peer_Review_File.pdf',
         'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC1/bin/Peer_Review_File.pdf'},
        {'format': '.rds', 'file': f'p/data/{sha}-figure_S3.rds', 'url': 'https://zenodo.org/x/figure_S3.rds'},
        {'format': '.xlsx', 'file': f'p/data/{"0e"*32}-NIHMS1-supplement-raw_data.xlsx',
         'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC1/bin/NIHMS1-supplement-raw_data.xlsx'},
        {'format': '.rds', 'file': f'p/data/{sha}-processed-data.rds',
         'url': 'https://raw.githubusercontent.com/a/legacy/x/data_inference/processed-data.rds'},
    ]
    order = [s['file'].split('/')[-1][65:] for s in sorted(sources, key=_priority)]
    assert order[:2] == ['NIHMS1-supplement-raw_data.xlsx', 'processed-data.rds']
    assert order.index('ACE-2_binding.csv') > order.index('processed-data.rds')
    assert order[-1] == 'supplement-Peer_Review_File.pdf'


def test_figure_named_sheets_get_the_papers_caption():
    from core.inspection import figure_caption
    paper = {'text': 'Methods.\n\n**Figure 1.** | Viral kinetics after challenge. **b**, DENV-3 RNA in serum by RT-qPCR.\n'
                     'Figure 2. Antibody titres over time.'}
    assert figure_caption(paper, 'Figure 1B').startswith('Figure 1. | Viral kinetics after challenge.')
    assert 'DENV-3 RNA' in figure_caption(paper, 'Fig_1b')
    assert figure_caption(paper, 'Figure 2C').startswith('Figure 2. Antibody')
    assert figure_caption(paper, 'Day 6 DEG') == '' and figure_caption(paper, 'Figure 9') == ''


def test_gene_expression_sheets_are_not_queued_and_large_repositories_get_extra_previews():
    from core.inspection import _OTHER, EXTRA_PREVIEWS_PER, MAX_EXTRA_PREVIEWS
    assert _OTHER.search('Differentially expressed genes day 6 post infection') and _OTHER.search('Day 8 DEG')
    assert not _OTHER.search('Viral load by day')
    assert min(MAX_EXTRA_PREVIEWS, 455 // EXTRA_PREVIEWS_PER) == 4 and min(MAX_EXTRA_PREVIEWS, 12 // EXTRA_PREVIEWS_PER) == 0


def test_paper_named_files_and_repo_data_folders_are_previewed_first():
    from core.inspection import _priority, mark_paper_named
    sha = 'ef' * 32
    sources = [
        {'format': '.csv', 'file': f'p/data/{sha}-fit_summary.csv', 'url': 'https://raw.githubusercontent.com/a/r/x/results/fit_summary.csv'},
        {'format': '.csv', 'file': f'p/data/{sha}-cohort.csv', 'url': 'https://raw.githubusercontent.com/a/r/x/data/cohort.csv'},
        {'format': '.csv', 'file': f'p/data/{sha}-trajectories.csv', 'url': 'https://raw.githubusercontent.com/a/r/x/Data/trajectories.csv'},
        {'format': '.csv', 'file': f'p/data/{sha}-plot_values.csv', 'url': 'https://raw.githubusercontent.com/a/r/x/figures/plot_values.csv'},
    ]
    mark_paper_named(sources, 'Data availability: the raw trajectories are in trajectories.csv on GitHub.')
    names = [s['file'].split('/')[-1][65:] for s in sorted(sources, key=_priority)]
    assert names[0] == 'trajectories.csv' and names[1] == 'cohort.csv'
    assert set(names[2:]) == {'fit_summary.csv', 'plot_values.csv'}



def test_plain_words_do_not_mark_files_as_paper_named():
    from core.inspection import mark_paper_named
    sha = 'ab' * 32
    sources = [{'file': f'p/data/{sha}-symptoms.RDS'}, {'file': f'p/data/{sha}-ct_dat_refined.csv'}]
    mark_paper_named(sources, 'Symptoms were recorded daily; values are in ct_dat_refined on GitHub.')
    assert not sources[0].get('paper_named') and sources[1].get('paper_named')


def test_main_figure_data_rank_before_supplementary_figure_data():
    """Savela 2022: '\\bfig' skipped 'SI_Fig_4A_data.xlsx' (underscore is a word character), so SI storage
    tables were previewed while the Fig 2 kinetics files were treated as ancillary and never reached."""
    from core.inspection import _priority
    sha = 'a1' * 32
    url = 'https://data.caltech.edu/records/x/files/'
    sources = [{'format': '.xlsx', 'file': f'p/data/{sha}-{n}', 'url': url + n, 'kinetic_header': True}
               for n in ('SI_Fig_4A_data.xlsx', 'SI_Fig_3A_data.xlsx', 'Fig_2A_data.xlsx', 'Fig_1_panelA_Participant_Swab_data.xlsx')]
    names = [s['file'].split('/')[-1][65:] for s in sorted(sources, key=_priority)]
    assert names[:2] == ['Fig_1_panelA_Participant_Swab_data.xlsx', 'Fig_2A_data.xlsx']


def test_header_scan_ranks_measurement_tables_and_skips_archived_copies():
    """Wongnak 2024: symptom/temperature tables and an alphabetically earlier per-arm subset were previewed
    first; the full Analysis_Data/Unblinded_all_analysis.csv was never reached."""
    from core.inspection import _priority, kinetic_header, scan_headers
    assert kinetic_header(['ID', 'Time', 'Trt', 'log10_viral_load'])
    assert not kinetic_header(['ID', 'Time', 'heart_rate', 'temperature'])
    sha = 'b2' * 32
    base = 'https://raw.githubusercontent.com/a/r/x/Analysis_Data/'
    tables = {
        'symptom_data.csv': (['ID', 'Time', 'heart_rate'], 900),
        'Ineffective_analysis.csv': (['ID', 'Time', 'log10_viral_load'], 400),
        'Unblinded_all_analysis.csv': (['ID', 'Time', 'log10_viral_load'], 1000),
        'Archive/Unblinded_all_analysis.csv': (['ID', 'Time', 'log10_viral_load'], 1300),
    }
    class Box:
        def _t_peek_table(self, url, file):
            header, size = tables[url[len(base):]]
            return {'head': [header, ['1', '0', '5']], 'local_path': None, 'size': size}
    sources = [{'format': '.csv', 'file': f'p/data/{sha}-{n.split("/")[-1]}', 'url': base + n} for n in tables]
    scan_headers(Box(), sources)
    for s in sources:   # sizes come from the file on disk in a real run
        s['table_bytes'] = tables[s['url'][len(base):]][1]
    order = [s['url'][len(base):] for s in sorted(sources, key=_priority)]
    assert order[0] == 'Unblinded_all_analysis.csv'
    assert order.index('Ineffective_analysis.csv') < order.index('symptom_data.csv')
    assert order.index('Archive/Unblinded_all_analysis.csv') > order.index('Ineffective_analysis.csv')


def test_relevant_table_with_unreadable_layout_goes_to_source_review_not_dme():
    """Halwe 2024 Fig 3C: one row per cow, one column per day. The Locator judged it individual kinetics but
    the structure check cannot map it; it is recorded for source review (DE + mapping task if relevant)."""
    from core.inspection import inspect_data
    from core.data_access import assess_access
    from core.steps import init_state
    halwe = [[None, 'Milk viral load (Cq-value)', None, None], ['Stable', 'Animal', 'd0', 'd1'],
             [None, None, 'Pool', 'Pool'], ['H5N1 B3.13', '#87', 45, 20.2], [None, '#92', 45, 22.2]]
    class Backend:
        def data_sources(self):
            return {'status': 'complete', 'sources': [{'url': 'https://example.org/sd', 'file': 'MOESM7.xlsx', 'format': '.xlsx'}]}
        def peek_table(self, url, file, sheet=None, row_offset=0):
            return {'sheet': 'FIgure 3C', 'sheets': ['FIgure 3C'], 'head': halwe, 'file': file}
    class LLM:
        def complete(self, *args, **kwargs):
            return {'mappings': [{'source_id': 'file-0', 'relevance': 'individual_kinetics', 'id_column': 'Animal',
                                  'time_column': '', 'value_column': '', 'reason': 'Milk Cq per cow by day.'}]}
    result = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(), llm=LLM(), tool_backend=Backend()))
    recorded = [c for c in result['tool_log'] if c['result'].get('layout_unresolved')]
    assert len(recorded) == 1 and recorded[0]['result']['status'] == 'source_verified'
    assert recorded[0]['tool'] == 'verify_data_access' and recorded[0]['from_call']
    facts = {'access': {'value': 'public', 'evidence': [{'tool_call_id': recorded[0]['id']}]},
             'data_exists': {'value': 'yes'}}
    access = assess_access(facts, result['tool_log'], {recorded[0]['id']: {'status': 'relevant',
                                                                           'representative_call_id': recorded[0]['id']}})
    assert access['status'] == 'source_verified'
    assert access['sources'][0]['extraction_readiness']['status'] == 'needs_mapping'


def test_tables_without_repeated_measurements_are_not_recorded_as_unread_layouts():
    """Puhach 2022: one swab per person. A 'no repeated measurements' failure is evidence against kinetics."""
    from core.inspection import inspect_data
    from core.steps import init_state
    class Backend:
        def data_sources(self):
            return {'status': 'complete', 'sources': [{'url': 'https://example.org/sd', 'file': 'MOESM3.xlsx', 'format': '.xlsx'}]}
        def peek_table(self, url, file, sheet=None, row_offset=0):
            return {'sheet': 'S1', 'sheets': ['S1'], 'file': file,
                    'head': [['sample number', 'DPOS', 'RNA load/ml'], ['1', '2', '7.1'], ['2', '3', '6.0']]}
    class LLM:
        def complete(self, *args, **kwargs):
            return {'mappings': [{'source_id': 'file-0', 'relevance': 'individual_kinetics', 'id_column': 'sample number',
                                  'time_column': 'DPOS', 'value_column': 'RNA load/ml', 'reason': 'Loads by day.'}]}
    result = inspect_data(init_state('p1'), SimpleNamespace(cfg=Config(), llm=LLM(), tool_backend=Backend()))
    assert not any(c['result'].get('layout_unresolved') for c in result['tool_log'])
