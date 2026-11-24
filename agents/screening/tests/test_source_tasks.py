"""Curator tasks for selected sources that are not ready to extract."""
from core.steps import source_tasks


def source(file, sheet=None, issues=('fields.Units: missing',), call='c1', status='needs_mapping'):
    return {'location': {'url': 'https://example.org', 'file': f'p/data/{"ab"*32}-{file}', **({'sheet': sheet} if sheet else {})},
            'source_review_id': call, 'extraction_readiness': {'status': status, 'issues': list(issues)}}


def test_repeated_verifications_of_one_file_share_one_task_with_merged_issues():
    tasks = source_tasks([source('raw_data.xlsx', 'data_samples', call='c1'),
                          source('raw_data.xlsx', 'data_samples', ('fields.Units: missing', 'Resolve time'), call='c2'),
                          source('data_samples.csv', call='c3')])
    assert len(tasks) == 2
    assert tasks[0]['source'] == 'raw_data.xlsx (sheet data_samples)'
    assert tasks[0]['question'] == ('Resolve this selected source only (raw_data.xlsx (sheet data_samples)): '
                                    'fields.Units: missing; Resolve time')
    assert tasks[1]['question'].startswith('Resolve this selected source only (data_samples.csv):')


def test_different_sheets_and_ready_sources():
    tasks = source_tasks([source('raw.xlsx', 'A'), source('raw.xlsx', 'B'), source('ok.csv', status='ready')])
    assert [t['source'] for t in tasks] == ['raw.xlsx (sheet A)', 'raw.xlsx (sheet B)']


def test_figure_needing_digitization_is_its_own_task_type():
    figure = {'location': {'paper_id': 'p', 'section': 'Results', 'figure': 'Figure 2'}, 'source_review_id': 'f1',
              'extraction_readiness': {'status': 'needs_digitization', 'issues': ['Retain digitized observations']}}
    (task,) = source_tasks([figure])
    assert task['type'] == 'digitize_source' and 'source' not in task


def test_human_tasks_report_lists_sources_in_plain_language():
    from core.task_report import human_tasks_md, recovery_tasks_md
    sources = [source('raw.xlsx', 'data', ('fields.Units: source-specific interpretation missing',
                                          'fields.Pathogen: source-specific interpretation missing'), call='c1'),
               source('raw.xlsx', 'data', ('Resolve source time unit and reference event',
                                          'fields.measurement: exact paper evidence missing'), call='c2')]
    record = {'paper': {'title': 'T', 'doi': '10.1/x'}, 'human_tasks': source_tasks(sources),
              'data_access': {'sources': sources}}
    rows = [{'paper_id': 'p1', 'record': record, '_entry_path': 'p1/screening.json'}]
    assert 'Nothing to do.' in human_tasks_md(rows)           # mapping is recovery work, not a decision
    text = recovery_tasks_md(rows)
    assert 'resolve_source_mapping' not in text and '**Complete the source mapping**' in text
    assert text.count('- [ ] `raw.xlsx (sheet data)`') == 1
    assert 'Not yet stated for this source: units, pathogen' in text
    assert 'Time: give the unit and what it counts from' in text
    assert 'Measurement column: name the table column that holds it' in text
    assert '1 papers have evidence the agent could not confirm by itself (1 with data sources to map before extraction)' in text
    assert '**Outcome**' not in text                           # no label-evidence block without label tasks


def test_report_names_sources_of_records_written_before_names_were_stored():
    from core.task_report import recovery_tasks_md
    old = source('data_samples.csv', call='c9')
    record = {'paper': {'title': 'T'}, 'data_access': {'sources': [old]},
              'human_tasks': [{'type': 'resolve_source_mapping', 'status': 'pending', 'source_review_id': 'c9',
                               'question': 'Resolve this selected source only: fields.Units: source-specific interpretation missing'}]}
    text = recovery_tasks_md([{'paper_id': 'p1', 'record': record, '_entry_path': 'p1/screening.json'}])
    assert '- [ ] `data_samples.csv`' in text and 'Not yet stated for this source: units' in text


def test_paper_with_label_evidence_and_mapping_shows_both_in_recovery():
    from core.task_report import recovery_tasks_md
    record = {'paper': {'title': 'T'}, 'facts': {}, 'data_access': {'sources': [source('figure_S1.rds')]},
              'human_tasks': source_tasks([source('figure_S1.rds')]),
              'verification_resolution': {'tasks': [{'type': 'recover_field_evidence', 'fields': ['TimeDays']}]}}
    text = recovery_tasks_md([{'paper_id': 'p1', 'record': record, '_entry_path': 'p1/screening.json'}])
    assert '1 with label evidence to confirm, 1 with data sources to map before extraction' in text
    assert text.index('**Outcome**') < text.index('**Complete the source mapping**')


def test_demographic_medians_do_not_count_as_sampling_evidence():
    from core.steps import SAMPLING_TERMS
    assert not SAMPLING_TERMS.search('The median age of the study patients was 48 years (IQR, 35-61 years) and 51.4% were female.')
    assert SAMPLING_TERMS.search('Only the median viral load per group was reported.')
    assert SAMPLING_TERMS.search('A single nasopharyngeal swab was collected at admission.')


def test_curator_review_lists_what_the_agent_tried_when_nothing_was_verified():
    from core.task_report import human_tasks_md
    sha = 'cd' * 32
    record = {'paper': {'title': 'T'}, 'facts': {}, 'data_access': {'sources': []},
              'human_tasks': [{'type': 'curator_review', 'status': 'pending', 'question': 'q'}],
              'review': {'reasons': ['uncertain eligibility, data or access; decision remains pending']},
              'inspection': {'status': 'budget_limited',
                             'previews': [{'file': f'p/data/{sha}-source.xlsx', 'sheet': 'Fig_4b'}],
                             'inventory': [{'status': 'irrelevant', 'section': 'Results', 'figure': 'Figure 2',
                                            'reason': 'clinical scores only'},
                                           {'status': 'budget_limited', 'file': f'p/data/{sha}-other.csv'}]},
              'tool_log': [{'id': 'locator-inspect-5', 'tool': 'verify_data_access',
                            'args': {'file': f'p/data/{sha}-source.xlsx', 'sheet': 'Fig_4b'},
                            'result': {'status': 'unverified', 'reason': 'individual, time and measurement must be distinct columns'}}] * 2}
    text = human_tasks_md([{'paper_id': 'p1', 'record': record, '_entry_path': 'p1/screening.json'}])
    assert '**What the agent tried** (no data source was verified)' in text
    assert 'Previewed: source.xlsx [Fig_4b]' in text
    assert 'Verification failed for `source.xlsx [Fig_4b]`: individual, time and measurement must be distinct columns (×2)' in text
    assert 'Judged irrelevant: `Figure 2 in Results` — clinical scores only' in text
    assert 'Preview budget ran out: 1 downloaded sources were never opened' in text
