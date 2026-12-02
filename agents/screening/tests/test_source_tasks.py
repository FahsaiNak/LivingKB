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


def test_source_mapping_is_not_listed_in_recovery_or_human_tasks():
    from core.task_report import human_tasks_md, recovery_tasks_md
    sources = [source('raw.xlsx', 'data', ('fields.Units: source-specific interpretation missing',), call='c1')]
    record = {'paper': {'title': 'T'}, 'facts': {}, 'human_tasks': source_tasks(sources), 'data_access': {'sources': sources}}
    rows = [{'paper_id': 'p1', 'record': record, '_entry_path': 'p1/screening.json'}]
    assert 'Nothing to do.' in human_tasks_md(rows)
    text = recovery_tasks_md(rows)
    assert 'Nothing queued.' in text and 'source_mapping_tasks.md' in text
    assert record['human_tasks'][0]['type'] == 'resolve_source_mapping'      # still in the record, for action


def test_label_evidence_stays_in_recovery_tasks():
    from core.task_report import recovery_tasks_md
    record = {'paper': {'title': 'T'}, 'facts': {}, 'data_access': {'sources': [source('figure_S1.rds')]},
              'human_tasks': source_tasks([source('figure_S1.rds')]),
              'verification_resolution': {'tasks': [{'type': 'recover_field_evidence', 'fields': ['TimeDays']}]}}
    text = recovery_tasks_md([{'paper_id': 'p1', 'record': record, '_entry_path': 'p1/screening.json'}])
    assert '1 papers have evidence the agent could not confirm by itself.' in text
    assert '**Outcome**' in text and '**Complete the source mapping**' not in text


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
