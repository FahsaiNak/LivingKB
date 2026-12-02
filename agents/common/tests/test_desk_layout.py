"""Desk folder-layout rules are shared by every stage; they must stay stable and retrieval-compatible."""
from agents.common import desk_layout as layout


def test_paper_id_matches_retrieval_rule():
    assert layout.paper_id_for('https://doi.org/10.1038/S41564-022-01105-z') == '10_1038_s41564_022_01105_z'
    assert layout.paper_id_for('doi:10.1101/2020.03.09.20032896v2') == '10_1101_2020_03_09_20032896'


def test_entry_id_prefers_queue_stem_then_doi_then_url():
    assert layout.entry_id({'doi': '10.1/x'}, 'custom.json') == 'custom'
    assert layout.entry_id({'doi': '10.1/x'}) == '10_1_x'
    assert layout.entry_id({'doi': None, 'url': 'https://a.org/p'}).startswith('url_')
    assert layout.entry_id({'doi': None, 'url': 'https://a.org/p'}) == layout.entry_id(
        {'doi': None, 'url': 'https://a.org/p'})


def test_request_file_locations(tmp_path):
    inbox = tmp_path / 'desk' / 'inbox'
    assert layout.request_file(inbox, 'p', 'awaiting_full_text') == tmp_path / 'desk/uploads/open/p.json'
    assert layout.request_file(inbox, 'p', 'resolved') == tmp_path / 'desk/uploads/done/p.json'


def test_find_request_prefers_open(tmp_path):
    inbox = tmp_path / 'desk' / 'inbox'
    open_file = tmp_path / 'desk/uploads/open/p.json'
    done_file = tmp_path / 'desk/uploads/done/p.json'
    assert layout.find_request(inbox, 'p') is None
    done_file.parent.mkdir(parents=True)
    done_file.write_text('{}')
    assert layout.find_request(inbox, 'p') == done_file
    open_file.parent.mkdir(parents=True)
    open_file.write_text('{}')
    assert layout.find_request(inbox, 'p') == open_file


def test_human_pdf_rel():
    h = 'ab' * 32
    assert layout.human_pdf_rel('p', h) == 'p/human/abababababababab.pdf'
    assert layout.human_pdf_rel('p', h, (3, 9)) == 'p/human/abababababababab_p3-9.pdf'


def test_entry_files_ignores_hidden_and_subdirs(tmp_path):
    (tmp_path / 'b.json').write_text('{}')
    (tmp_path / 'a.json').write_text('{}')
    (tmp_path / '.tmp.json').write_text('{}')
    (tmp_path / 'notes.txt').write_text('x')
    (tmp_path / 'reports').mkdir()
    (tmp_path / 'reports' / 'x.json').write_text('{}')
    assert layout.entry_files(tmp_path) == [tmp_path / 'a.json', tmp_path / 'b.json']


def test_reports_and_uploads_dirs(tmp_path):
    assert layout.REPORTS == 'reports'
    assert layout.reports_dir(tmp_path) == tmp_path / 'reports'
    assert layout.uploads_dir(tmp_path / 'desk' / 'inbox') == tmp_path / 'desk' / 'uploads'


def test_paper_scoped_records_and_legacy_paths(tmp_path):
    run=tmp_path/'run';run.mkdir()
    path=layout.record_file(run,'p1')
    assert path==run/'p1/screening.json'
    path.parent.mkdir();path.write_text('{}')
    legacy=run/'p2.json';legacy.write_text('{}')
    assert layout.record_file(run,'p2')==legacy
    assert layout.entry_files(run)==[path,legacy]
    assert layout.record_id(path)=='p1' and layout.record_id(legacy)=='p2'
