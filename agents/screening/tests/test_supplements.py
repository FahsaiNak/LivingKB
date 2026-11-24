"""Named supplementary data files that acquisition never downloaded (Science journals block it)."""
from types import SimpleNamespace

from core.supplements import missing_data_files, named_data_files


def test_named_data_file_prefers_the_availability_sentence():
    text = ('Other Supplementary Material includes: movie S1 Data file S1 MDAR checklist\n'
            'Data and materials availability: tabulated data underlying the figures are provided in data file S1.')
    assert named_data_files(text) == [('Data file S1', 'Data and materials availability: tabulated data underlying '
                                                       'the figures are provided in data file S1.')]
    assert named_data_files('Supplementary Data 2 lists primers. We analysed data 3 times.') == [
        ('Supplementary Data 2', 'Supplementary Data 2 lists primers.')]


def test_no_request_when_any_table_was_acquired():
    text = 'Tabulated data are provided in data file S1.'
    assert missing_data_files(text, [{'format': '.pdf', 'file': 'p/data/x-paper.pdf'}]) == [
        ('Data file S1', text)]
    assert missing_data_files(text, [{'format': '.xlsx', 'file': 'p/data/x-41591_MOESM3_ESM.xlsx'}]) == []


def test_finalize_helper_opens_a_request_and_a_human_task():
    from core.steps import _supplement_requests
    calls = []
    class Backend:
        def request_data_files(self, names, statement=''):
            calls.append((names, statement))
            return {'request_file': '/desk/uploads/data/open/p1.json'}
    state = {'inspection': {'catalog': {'sources': [{'format': '.pdf', 'file': 'p1/data/x.pdf'}]}}}
    paper = {'text': 'Data availability: tabulated data underlying the figures are provided in data file S1.'}
    tasks = _supplement_requests(state, SimpleNamespace(tool_backend=Backend()), paper)
    assert calls == [(['Data file S1'], paper['text'])]
    assert tasks[0]['type'] == 'provide_supplementary_file' and tasks[0]['request_file'].endswith('p1.json')
