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
