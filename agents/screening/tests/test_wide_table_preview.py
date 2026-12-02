"""Wide tables: the Locator must see (and be able to verify) every column, not just the first 20.

Regression for 10.7554/elife.81849, where PersonID is column 35 and screening mapped Lineage instead.
"""
import json

from core.retrieval_tools import RetrievalTools
from core.steps import _fmt_tool
from test_desk import publish

HEADERS = [f'Covariate_{i:02d}' for i in range(1, 35)] + ['PersonID']


def wide_tool(tmp_path, monkeypatch, headers=HEADERS, suffix='csv'):
    inbox = tmp_path / 'inbox'; publish(inbox)
    data = RetrievalTools(inbox, tmp_path / 'cache').for_paper('p1')
    data.data_inbox.mkdir(parents=True,exist_ok=True)
    rows = [headers] + [[f'v{r}_{c}' for c in range(len(headers) - 1)] + [str(100 + r // 3)] for r in range(9)]
    # Covariate_01 is time, Covariate_02 the measurement: repeated per person.
    for r, row in enumerate(rows[1:]):
        row[0], row[1] = str(r % 3), str(20 + r)
    if suffix == 'csv':
        (data.data_inbox / 'wide.csv').write_text('\n'.join(','.join(row) for row in rows) + '\n')
    else:
        from openpyxl import Workbook
        book = Workbook(); [book.active.append(row) for row in rows]
        book.save(data.data_inbox / 'wide.xlsx'); book.close()
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': [f'wide.{suffix}']})
    return data


def test_csv_preview_keeps_every_column(tmp_path, monkeypatch):
    result = wide_tool(tmp_path, monkeypatch).peek_table('https://example.org/data', 'wide.csv')
    assert result['head'][0][-1] == 'PersonID' and len(result['head'][0]) == 35
    assert result['column_count'] == 35 and not result.get('columns_truncated')


def test_xlsx_preview_keeps_every_column(tmp_path, monkeypatch):
    result = wide_tool(tmp_path, monkeypatch, suffix='xlsx').peek_table('https://example.org/data', 'wide.xlsx')
    assert result['head'][0][-1] == 'PersonID' and result['column_count'] == 35


def test_very_wide_preview_is_capped_and_says_so(tmp_path, monkeypatch):
    headers = [f'c{i}' for i in range(250)]
    result = wide_tool(tmp_path, monkeypatch, headers=headers).peek_table('https://example.org/data', 'wide.csv')
    assert len(result['head'][0]) == 200 and result['column_count'] == 250 and result['columns_truncated'] is True


def test_identifier_beyond_column_20_can_be_verified(tmp_path, monkeypatch):
    from core.data_access import inspect_source
    data = wide_tool(tmp_path, monkeypatch)
    box = type('Box', (), {'backend': data, 'paper': {'text': ''},
                           '_t_peek_table': lambda self, url, file, **kw: data.peek_table(url, file, **kw)})()
    result = inspect_source(box, url='https://example.org/data', file='wide.csv',
                            id_column='PersonID', time_column='Covariate_01', value_column='Covariate_02')
    assert result['status'] == 'verified', result.get('reason')


def test_locator_transcript_lists_every_header(tmp_path, monkeypatch):
    long_headers = [f'A_rather_long_descriptive_column_name_{i:02d}' for i in range(1, 35)] + ['PersonID']
    result = wide_tool(tmp_path, monkeypatch, headers=long_headers).peek_table('https://example.org/data', 'wide.csv')
    line = _fmt_tool({'id': 'locator-0-1', 'tool': 'peek_table', 'args': {'file': 'wide.csv'}, 'result': result})
    assert 'PersonID' in line and '"column_count": 35' in line
    assert json.dumps(long_headers[-2]) in line


def test_verification_records_the_exact_acquired_file_and_rds_method(tmp_path, monkeypatch):
    import pandas as pd
    import pytest
    from core.data_access import inspect_source
    pyreadr = pytest.importorskip('pyreadr')
    data = wide_tool(tmp_path, monkeypatch)
    stored = 'p1/data/' + 'c3' * 32 + '-processed-data.rds'
    (data.data_inbox / stored).parent.mkdir(parents=True, exist_ok=True)
    pyreadr.write_rds(str(data.data_inbox / stored), pd.DataFrame({'id': ['a', 'a', 'b', 'b'], 't': [0.0, 1.0, 0.0, 1.0],
                                                                   'ct_value': [30.0, 25.0, 31.0, 27.0]}))
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': [stored]})
    box = type('Box', (), {'backend': data, 'paper': {'text': ''},
                           '_t_peek_table': lambda self, url, file, **kw: data.peek_table(url, file, **kw)})()
    result = inspect_source(box, url='https://example.org/data', file='processed-data.rds',
                            id_column='id', time_column='t', value_column='ct_value')
    assert result['status'] == 'verified', result.get('reason')
    assert result['location']['file'] == stored and result['extraction_method'] == 'read_rds'


def test_repository_url_alone_explains_what_verification_needs():
    from core.data_access import inspect_source
    box = type('Box', (), {'backend': object(), 'paper': {'text': '', 'sections': {}}})()
    reason = inspect_source(box, url='https://github.com/example/repo')['reason']
    assert 'file=' in reason and 'repository URL alone' in reason


def test_same_individual_header_as_id_and_value_is_verified_as_wide():
    from core.data_access import verify_table, WIDE
    head = [['DAY', 'Cow #4 HL', 'Cow #4 FL'], ['1 DPI', '2981301', '551'], ['2', '231564601', '48'], ['3', '423333429', '238']]
    result = verify_table(head, {'file': 'f.xlsx'}, {'individual_id': 'Cow #4 HL', 'time': 'DAY', 'measurement': 'Cow #4 HL'}, 'read_spreadsheet')
    assert result['status'] == 'verified' and result['layout'] == 'wide'
    assert result['columns']['individual_id'].startswith(WIDE)
    variables = [['DAY', 'Ct', 'load'], ['1', '20', '5'], ['2', '22', '4'], ['3', '25', '3']]
    assert verify_table(variables, {}, {'individual_id': 'Ct', 'time': 'DAY', 'measurement': 'Ct'}, 'read_csv')['status'] != 'verified'


def test_repeats_beyond_the_preview_are_found_in_the_full_file(tmp_path, monkeypatch):
    from core.data_access import inspect_source
    data = wide_tool(tmp_path, monkeypatch)
    rows = ['id,sample_date,ct_pcr'] + [f'{i},2024-04-0{1 + k},{20 + k}' for k in range(2) for i in range(1, 15)]
    (data.data_inbox / 'long.csv').write_text('\n'.join(rows) + '\n')   # first 11 data rows: 11 different ids
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': ['long.csv']})
    box = type('Box', (), {'backend': data, 'paper': {'text': ''},
                           '_t_peek_table': lambda self, url, file, **kw: data.peek_table(url, file, **kw)})()
    result = inspect_source(box, url='https://example.org/data', file='long.csv',
                            id_column='id', time_column='sample_date', value_column='ct_pcr')
    assert result['status'] == 'verified', result.get('reason')
    assert result['repeats_found_in'] == 'full_table' and len(result['preview']) <= 12


WONGNAK_HEADER = ['ID', 'Time', 'Trt', 'Site', 'Timepoint_ID', 'Swab_ID', 'Rand_date', 'Any_dose', 'N_dose',
                  'Time_since_last_dose', 'Any_dose_mRNA', 'N_dose_mRNA', 'Weight', 'BMI', 'Plate', 'Fever_Baseline',
                  'BARCODE', 'Age', 'Sex', 'Symptom_onset', 'Variant', 'CT_NS', 'CT_RNaseP', 'Per_protocol_sample',
                  'Lab', 'Lot no.', 'censor', 'log10_viral_load', 'log10_cens_vl', 'Variant2', 'Country']


def test_wide_header_preview_keeps_measurement_columns_visible():
    # Wongnak 2024: log10_viral_load is column 28 of 31; a plain 20-column cut hid it from the mapper.
    from core.inspection import _preview_prompt, preview_columns
    keep = [WONGNAK_HEADER[j] for j in preview_columns(WONGNAK_HEADER)]
    assert len(keep) == 20 and keep[:2] == ['ID', 'Time']
    assert {'CT_NS', 'log10_viral_load'} <= set(keep)
    row = [f'v{j}' for j in range(len(WONGNAK_HEADER))]
    shown = _preview_prompt({'source_id': 'file-1', 'format': 'csv', 'head': [WONGNAK_HEADER, row]})
    assert shown['head'][0] == keep and shown['head'][1][keep.index('log10_viral_load')] == 'v27'
    assert shown['all_columns'] == WONGNAK_HEADER


def test_narrow_preview_is_unchanged():
    from core.inspection import _preview_prompt
    head = [['id', 'day', 'copies'], ['A', '0', '10']]
    shown = _preview_prompt({'source_id': 'file-1', 'format': 'csv', 'head': head})
    assert shown['head'] == head and 'all_columns' not in shown


def test_wide_header_preview_keeps_a_late_individual_column_visible():
    from core.inspection import preview_columns
    assert HEADERS[preview_columns(HEADERS)[-1]] == 'PersonID'
