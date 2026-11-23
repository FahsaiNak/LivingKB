import json
from core.retrieval_tools import RetrievalTools
from test_desk import publish


def test_real_tools_use_acquired_bytes_and_separate_data_budget(tmp_path,monkeypatch):
    inbox=tmp_path/'inbox';publish(inbox)
    tool=RetrievalTools(inbox,tmp_path/'cache')
    index_before=(inbox/'papers.json').read_bytes()
    data=tool.for_paper('p1')
    def call(action,**kwargs):
        assert action=='acquire' and data.data_inbox==inbox
        assert (data.data_inbox/'papers.json').exists()
        path=data.data_inbox/'raw.csv';path.write_text('subject,day,load\na,0,10\na,1,1\n')
        return {'status':'acquired','inspected_sources':['https://example.org/data'],
          'artifacts':[{'file':'raw.csv','filename':'raw.csv','data_candidate':True,'source_url':'https://example.org/data'}]}
    monkeypatch.setattr(data,'_call',call)
    result=data.list_repo_files('https://example.org/data')
    assert result['files']==['raw.csv']
    assert data.peek_table('https://example.org/data','raw.csv')['head'][1]==['a','0','10']
    assert 'gold_label' not in json.dumps(result)
    assert data.peek_table('https://example.org/data','../outside.csv').get('error')
    assert (inbox/'papers.json').read_bytes()==index_before
    assert not (tmp_path/'data').exists()


def test_real_kb_lookup_does_not_return_reference_statuses(tmp_path):
    inbox=tmp_path/'inbox';publish(inbox)
    kb=tmp_path/'kb.csv';kb.write_text('study_id,doi,title,cohort,status,gold_label\nx,10.1000/one,Test,cohort,DIGESTED,DE\n')
    data=RetrievalTools(inbox,tmp_path/'cache',kb_index=kb).for_paper('p1')
    result=data.kb_lookup('10.1000/one')
    assert result['matches'][0]['study_id']=='x'
    assert 'status' not in result['matches'][0] and 'gold_label' not in result['matches'][0]


def test_xlsx_preview_reads_values_without_running_formulas(tmp_path,monkeypatch):
    from openpyxl import Workbook
    inbox=tmp_path/'inbox';publish(inbox)
    data=RetrievalTools(inbox,tmp_path/'cache').for_paper('p1')
    data.data_inbox.mkdir(parents=True,exist_ok=True)
    book=Workbook();sheet=book.active;sheet.append(['subject','day','load']);sheet.append(['a',0,10]);sheet.append(['a',1,'=1+1'])
    book.save(data.data_inbox/'raw.xlsx');book.close()
    monkeypatch.setattr(data,'list_repo_files',lambda url:{'files':['raw.xlsx']})
    result=data.peek_table('https://example.org/data','raw.xlsx')
    assert result['head'][1]==['a','0','10']
    assert result['head'][2][2] is None


def test_xlsx_preview_selects_named_sheet(tmp_path, monkeypatch):
    from openpyxl import Workbook
    inbox = tmp_path/'inbox'; publish(inbox)
    data = RetrievalTools(inbox, tmp_path/'cache').for_paper('p1')
    data.data_inbox.mkdir(parents=True,exist_ok=True)
    book = Workbook(); book.active.title = 'Notes'; book.active.append(['README only'])
    sheet = book.create_sheet('Viral loads')
    sheet.append(['individual', 'day', 'load']); sheet.append(['A', 1, 100]); sheet.append(['A', 2, 10])
    book.save(data.data_inbox/'raw.xlsx'); book.close()
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': ['raw.xlsx']})
    result = data.peek_table('https://example.org/data', 'raw.xlsx', sheet='Viral loads')
    assert result['sheet'] == 'Viral loads'
    assert result['head'][1] == ['A', '1', '100']
    assert result['sha256']
    assert data.peek_table('https://example.org/data', 'raw.xlsx', sheet='Missing')['error']


def test_preview_accepts_provenance_url_of_already_acquired_artifact(tmp_path):
    inbox = tmp_path/'inbox'; publish(inbox)
    data = RetrievalTools(inbox, tmp_path/'cache').for_paper('p1')
    data.data_inbox.mkdir(parents=True,exist_ok=True)
    (data.data_inbox/'raw.csv').write_text('subject,day,load\nA,1,100\nA,2,10\n')
    data.result = {'status': 'acquired', 'inspected_sources': ['https://example.org/repository'],
                   'artifacts': [{'file': 'raw.csv', 'source_url': 'https://example.org/repository/raw.csv'}]}
    assert data.peek_table('https://example.org/repository/raw.csv', 'raw.csv')['head'][1] == ['A', '1', '100']
    assert data.peek_table('https://unrelated.example/raw.csv', 'raw.csv').get('error')


def test_followup_row_windows_preserve_header_and_enforce_bound(tmp_path, monkeypatch):
    inbox = tmp_path/'inbox';publish(inbox)
    data = RetrievalTools(inbox,tmp_path/'cache').for_paper('p1')
    data.data_inbox.mkdir(parents=True,exist_ok=True)
    (data.data_inbox/'raw.csv').write_text('subject,day,load\n' + ''.join(f'A,{i},{100-i}\n' for i in range(30)))
    monkeypatch.setattr(data,'list_repo_files',lambda url:{'files':['raw.csv']})
    sample = data.peek_table('https://example.org/data','raw.csv',row_offset=11)
    assert sample['head'][0] == ['subject','day','load']
    assert sample['head'][1] == ['A','11','89']
    assert len(sample['head']) == 12
    assert data.peek_table('https://example.org/data','raw.csv',row_offset=501)['error']


SHA = 'a1' * 32


def _acquired(tmp_path, monkeypatch, files):
    inbox = tmp_path/'inbox'; publish(inbox)
    data = RetrievalTools(inbox, tmp_path/'cache').for_paper('p1')
    for file, text in files.items():
        (data.data_inbox/file).parent.mkdir(parents=True, exist_ok=True)
        (data.data_inbox/file).write_text(text)
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': list(files)})
    return data


def test_preview_resolves_shortened_names_of_one_acquired_file(tmp_path, monkeypatch):
    stored = f'p1/data/{SHA}-raw_data.csv'
    data = _acquired(tmp_path, monkeypatch, {stored: 'Ind,Time,Ct\nA,0,30\nA,1,25\n'})
    for name in (stored, f'{SHA}-raw_data.csv', 'raw_data.csv'):
        result = data.peek_table('https://example.org/data', name)
        assert result['file'] == stored and result['head'][1] == ['A', '0', '30']
    assert data.peek_table('https://example.org/data', 'raw_data.csv')['requested_file'] == 'raw_data.csv'
    assert data.peek_table('https://example.org/data', 'other.csv')['error'] == 'file is not an acquired artifact for this paper'


def test_preview_refuses_an_ambiguous_short_name(tmp_path, monkeypatch):
    data = _acquired(tmp_path, monkeypatch, {f'p1/data/{SHA}-raw.csv': 'a,b\n1,2\n',
                                              f'p1/data/{"b2"*32}-raw.csv': 'a,b\n3,4\n'})
    assert 'several acquired files match' in data.peek_table('https://example.org/data', 'raw.csv')['error']


def test_rds_data_frame_previews_with_header_and_row_window(tmp_path, monkeypatch):
    import pandas as pd
    import pytest
    pyreadr = pytest.importorskip('pyreadr')
    data = _acquired(tmp_path, monkeypatch, {})
    path = data.data_inbox/'processed-data.rds'
    pyreadr.write_rds(str(path), pd.DataFrame({'id': ['a']*20, 't': [float(i) for i in range(20)],
                                               'ct_value': [30.0 - i/2 for i in range(19)] + [None]}))
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': ['processed-data.rds']})
    result = data.peek_table('https://example.org/data', 'processed-data.rds')
    assert result['head'][0] == ['id', 't', 'ct_value'] and result['head'][1] == ['a', '0.0', '30.0']
    assert len(result['head']) == 12 and result['sha256']
    later = data.peek_table('https://example.org/data', 'processed-data.rds', row_offset=15)
    assert later['head'][0] == ['id', 't', 'ct_value'] and later['head'][-1] == ['a', '19.0', None]


def test_non_data_frame_rds_is_a_preview_error_not_a_crash(tmp_path, monkeypatch):
    data = _acquired(tmp_path, monkeypatch, {'model.rds': 'not an R file'})
    assert data.peek_table('https://example.org/data', 'model.rds')['error'].startswith('table preview failed')


def test_one_file_listed_under_two_source_urls_is_not_ambiguous(tmp_path, monkeypatch):
    stored = f'p1/data/{SHA}-processed.csv'
    data = _acquired(tmp_path, monkeypatch, {stored: 'id,t,ct\na,0,30\na,1,25\n'})
    monkeypatch.setattr(data, 'list_repo_files', lambda url: {'files': [stored, stored]})
    assert data.peek_table('https://example.org/data', 'processed.csv')['file'] == stored
