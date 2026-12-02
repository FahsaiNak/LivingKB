"""Human PDF requests preserve identity, validation and screening handoff rules."""
import hashlib,json
from pathlib import Path
import pymupdf
import pytest
from core import retrieve, sources, convert
from core.preparation import prepare_for_screening
from fake_sources import world, NEW_DOI, fake_record


PID='10_1000_new_paper'


def uploads(world):
    return world.inbox.parent/'uploads'


def fail_retrieval(world,monkeypatch):
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**kw:{'doi':NEW_DOI,'paper_id':'10_1000_new_paper',
        'title':'Daily viral load in a synthetic household cohort','delivered':False,
        'failure_types':['download_blocked'],'reason':'all sources exhausted',
        'attempts':[{'route':'pdf','failure_type':'download_blocked','error':'HTTP 403'}]})
    return prepare_for_screening(world,NEW_DOI)


def pdf(tmp_path,title='Daily viral load in a synthetic household cohort',doi=NEW_DOI,banner=''):
    path=tmp_path/'provided.pdf'
    with pymupdf.open() as doc:
        page=doc.new_page()
        page.insert_text((40,50),title,fontsize=10)
        page.insert_text((40,70),('DOI: '+doi) if doi else '',fontsize=10)
        page.insert_text((40,90),banner,fontsize=10)
        doc.save(path)
    return path


def valid_conversion(path,title):
    return convert.Converted('# '+title+'\n\n## Abstract\nHousehold cohorts with daily sampling '
        'are rare and valuable for kinetics. We measured viral RNA daily in 40 participants '
        'for 14 days after enrolment.\n\n## Results\n'+'Results sentence. '*160+'\n',title,'pdf')


def test_failed_retrieval_creates_idempotent_pending_request(world,monkeypatch):
    first=fail_retrieval(world,monkeypatch)
    assert first['status']=='awaiting_full_text' and not first['delivered']
    task=json.loads(Path(first['human_request_file']).read_text())
    assert task['doi']==NEW_DOI and task['requested_doi']==NEW_DOI
    assert task['title'].startswith('Daily viral load') and task['failure_types']==['download_blocked']
    assert task['status']=='awaiting_full_text' and 'label' not in task
    second=prepare_for_screening(world,NEW_DOI)
    again=json.loads(Path(second['human_request_file']).read_text())
    assert task['created_at']==again['created_at']
    assert not (world.inbox/'papers.json').exists()


def test_supplied_pdf_creates_hashed_handoff_and_resumes_offline(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    source=pdf(tmp_path)
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    report=submit_pdf(world,NEW_DOI,source,'Rachel','published')
    assert report['delivered']
    index=json.loads((world.inbox/'papers.json').read_text());meta=index[report['paper_id']]
    provenance=meta['retrieval']['human_submission']
    assert provenance['provided_by']=='Rachel' and provenance['provided_at']
    assert provenance['source_hash']=='sha256:'+hashlib.sha256(source.read_bytes()).hexdigest()
    assert (world.inbox/provenance['source_pdf']).read_bytes()==source.read_bytes()
    assert 'gold_label' not in meta and meta['version']=='published'
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:pytest.fail('resume must use validated handoff'))
    assert prepare_for_screening(world,NEW_DOI)['delivered']


@pytest.mark.parametrize('title,doi,banner',[
 ('An unrelated study',NEW_DOI,''),
 ('Daily viral load in a synthetic household cohort','10.1000/other',''),
 ('Daily viral load in a synthetic household cohort',NEW_DOI,'medRxiv preprint')])
def test_wrong_identity_or_preprint_does_not_resolve_request(world,monkeypatch,tmp_path,title,doi,banner):
    request=fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    result=submit_pdf(world,NEW_DOI,pdf(tmp_path,title,doi,banner),'Rachel','published')
    assert not result['delivered'] and result['status']=='awaiting_full_text'
    assert json.loads(Path(request['human_request_file']).read_text())['status']=='awaiting_full_text'
    assert not (world.inbox/'papers.json').exists()


def test_corrupted_conversion_stays_pending_with_reason(world,monkeypatch,tmp_path):
    request=fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',lambda p,t:convert.Converted('# '+t,t,'pdf'))
    result=submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')
    assert not result['delivered'] and result['validation_issues']
    task=json.loads(Path(request['human_request_file']).read_text())
    assert task['last_submission']['validation_issues']
    assert not (world.inbox/'papers.json').exists()


def test_submission_requires_existing_request(world,tmp_path):
    from core.human_fulltext import submit_pdf
    with pytest.raises(ValueError,match='request'):
        submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')


def test_similar_doi_with_different_punctuation_is_rejected(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    result=submit_pdf(world,NEW_DOI,pdf(tmp_path,doi='10.1000/newpaper'),'Rachel','published')
    assert not result['delivered'] and 'DOI' in result['validation_issues'][0]['message']


def test_cached_submission_rejects_tampered_original_pdf(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    report=submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')
    rows=json.loads((world.inbox/'papers.json').read_text())
    file=world.inbox/rows[report['paper_id']]['retrieval']['human_submission']['source_pdf']
    file.write_bytes(b'tampered')
    assert not prepare_for_screening(world,NEW_DOI)['delivered']


def test_changed_doi_preserves_verified_version_proof(world,monkeypatch,tmp_path):
    from core.human_fulltext import request_pdf,submit_pdf
    proof={'requested_doi':'10.1101/2020.01.01.123456','resolved_doi':NEW_DOI,'steps':[
      {'requested_doi':'10.1101/2020.01.01.123456','resolved_doi':NEW_DOI,'verified':True,
       'provider':'biorxiv','relation':'published_version',
       'evidence_url':'https://api.biorxiv.org/details/biorxiv/10.1101/2020.01.01.123456'}]}
    request_pdf(world,{'doi':NEW_DOI,'requested_doi':proof['requested_doi'],
      'title':'Daily viral load in a synthetic household cohort','version_resolution':proof})
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    report=submit_pdf(world,proof['requested_doi'],pdf(tmp_path),'Rachel','published')
    assert report['version_resolution']==proof and report['doi']==NEW_DOI
    rows=json.loads((world.inbox/'papers.json').read_text())
    assert rows[report['paper_id']]['retrieval']['version_resolution']==proof


def test_automatic_recovery_closes_existing_human_request(world,monkeypatch):
    from core.human_fulltext import request_pdf
    pending=request_pdf(world,{'doi':NEW_DOI,'title':'Daily viral load in a synthetic household cohort'})
    result=prepare_for_screening(world,NEW_DOI)
    assert result['delivered']
    assert json.loads((uploads(world)/'done'/f'{PID}.json').read_text())['status']=='resolved'


def test_url_only_human_submission_resumes_without_network(world,monkeypatch,tmp_path):
    from core.human_fulltext import request_pdf,submit_pdf
    url='https://www.nature.com/articles/example'
    request_pdf(world,{'doi':NEW_DOI,'publisher_url':url,'title':'Daily viral load in a synthetic household cohort'})
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    assert submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')['delivered']
    monkeypatch.setattr(world.http,'get_public',lambda *a,**kw:pytest.fail('must resume offline'))
    assert prepare_for_screening(world,url=url)['delivered']


def test_malformed_pdf_stays_pending(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    file=tmp_path/'broken.pdf';file.write_bytes(b'%PDF-not-a-real-file')
    result=submit_pdf(world,NEW_DOI,file,'Rachel','published')
    assert not result['delivered'] and result['validation_issues']


def test_preprint_submission_requires_requested_revision(world,monkeypatch,tmp_path):
    from core.human_fulltext import request_pdf,submit_pdf
    doi='10.1101/2025.01.01.123456'
    request_pdf(world,{'doi':doi,'title':'Daily viral load in a synthetic household cohort',
      'version_checks':[{'relation':'latest_preprint_revision','revision':'v2'}]})
    with pytest.raises(ValueError,match='revision'):
        submit_pdf(world,doi,pdf(tmp_path,doi=doi),'Rachel','v1')


def test_resolved_request_cannot_supply_a_different_doi_with_same_filename(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf,ready_submission
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    assert submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')['delivered']
    assert ready_submission(world,'10.1000/new-paper') is None


def test_doi_matching_rejects_a_longer_numeric_prefix(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    result=submit_pdf(world,NEW_DOI,pdf(tmp_path,doi='110.1000/new.paper'),'Rachel','published')
    assert not result['delivered']


def test_publisher_doi_on_last_page_is_accepted_with_title_on_first(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    path=tmp_path/'footer-doi.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40,50),'Daily viral load in a synthetic household cohort',fontsize=10)
        doc.new_page().insert_text((40,50),'Methods and results',fontsize=10)
        doc.new_page().insert_text((40,50),'DOI: '+NEW_DOI,fontsize=10)
        doc.save(path)
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    result=submit_pdf(world,NEW_DOI,path,'User','published')
    assert result['delivered']
    row=json.loads((world.inbox/'papers.json').read_text())[result['paper_id']]
    assert row['retrieval']['human_submission']['doi_pdf_pages']==[3]


def test_submit_dir_matches_by_doi_text_and_skips_unrelated(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    folder=tmp_path/'pdfs';folder.mkdir()
    pdf(tmp_path).rename(folder/'anything.pdf')
    pdf(tmp_path,doi='10.9999/unrelated').rename(folder/'other.pdf')
    result=submit_dir(world,folder,'Rachel','published')
    rows={r['pdf']:r for r in result['results']}
    assert rows['anything.pdf']['outcome']=='accepted' and rows['anything.pdf']['requested_doi']==NEW_DOI
    assert rows['other.pdf']['outcome']=='skipped'
    assert result['summary']=={'accepted':1,'skipped':1} and result['still_pending']==0
    again=submit_dir(world,folder,'Rachel','published')
    assert {r['outcome'] for r in again['results']}=={'skipped'}


def test_paper_id_filename_hint_without_run_dir(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    folder=uploads(world);folder.mkdir(parents=True,exist_ok=True)
    pdf(tmp_path).rename(folder/(PID+'.pdf'))
    result=submit_dir(world,folder,'Rachel','published',overrides={PID:'author_manuscript'})
    row=result['results'][0]
    assert row['matched_by']=='filename' and row['version']=='author_manuscript'
    assert row['outcome']=='accepted'
    meta=json.loads((world.inbox/'papers.json').read_text())[row['paper_id']]
    assert meta['version']=='author_manuscript'


def test_entry_number_filenames_are_no_longer_hints(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    folder=uploads(world);folder.mkdir(parents=True,exist_ok=True)
    pdf(tmp_path,title='Some other paper',doi='10.9999/x').rename(folder/'003.pdf')
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    assert row['outcome']=='skipped'


def test_submit_dir_reports_rejected_validation(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    folder=tmp_path/'pdfs';folder.mkdir()
    pdf(tmp_path,banner='bioRxiv preprint').rename(folder/'x.pdf')
    result=submit_dir(world,folder,'Rachel','published')
    assert result['results'][0]['outcome']=='rejected' and result['still_pending']==1


def test_submit_dir_misnamed_pdf_falls_back_to_doi_in_text(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    folder=tmp_path/'pdfs';folder.mkdir()
    pdf(tmp_path).rename(folder/'10_1000_something_else.pdf')   # belongs to NEW_DOI, named for another paper
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    assert row['outcome']=='accepted' and row['requested_doi']==NEW_DOI
    assert row['matched_by']=='identity found in PDF'


def test_submit_dir_ignores_pending_doi_cited_only_in_references(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    folder=tmp_path/'pdfs';folder.mkdir()
    pdf(tmp_path,title='Some other paper',doi='10.9999/x',banner='Ref 12. doi:'+NEW_DOI).rename(folder/'c.pdf')
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    assert row['outcome']=='skipped' and row['reason']=='no pending request matches this PDF'


@pytest.mark.parametrize('printed,ok',[(NEW_DOI+'.',True),(NEW_DOI+'.2',False),(NEW_DOI+'/x',False)])
def test_doi_followed_by_sentence_period_is_identifiable(printed,ok):
    import re
    from core.human_fulltext import _doi_pattern
    assert bool(re.search(_doi_pattern(NEW_DOI),'Cite as doi:'+printed+'\nNext line',re.I))==ok


def no_doi_pdf(tmp_path,author_line):
    path=pdf(tmp_path,doi=None,banner=author_line)
    return path


@pytest.mark.parametrize('authors,line,ok',[
    (['Alford','Kasel'],'Robert H. ALFORD, Julius A. Kasel',True),
    (['Muller'],'Anna Müller and Bo Wu',True),
    (['Wu'],'Bo Wuhan Smith',False),
    (['Alford'],'Someone Else',False),
])
def test_pdf_without_doi_accepted_by_title_and_first_author(world,monkeypatch,tmp_path,authors,line,ok):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import request_path,submit_pdf
    path=request_path(world.inbox,NEW_DOI);task=json.loads(path.read_text())
    task['authors']=authors;path.write_text(json.dumps(task))
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    report=submit_pdf(world,NEW_DOI,no_doi_pdf(tmp_path,line),'Rachel','published')
    assert report['delivered']==ok
    path=request_path(world.inbox,NEW_DOI);task=json.loads(path.read_text());sub=task['last_submission']
    if ok:
        assert sub['identity']=='title_and_first_author' and sub['first_author']==authors[0]
        meta=json.loads((world.inbox/'papers.json').read_text())[report['paper_id']]
        assert any(w['code']=='IDENTITY_NO_DOI' for w in meta['retrieval']['warnings'])
    else:
        assert 'first author' in report['validation_issues'][0]['message']


def test_pdf_without_doi_looks_up_missing_first_author(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import request_path,submit_pdf
    path=request_path(world.inbox,NEW_DOI);task=json.loads(path.read_text())
    task['authors']=[];path.write_text(json.dumps(task))
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    monkeypatch.setattr(sources,'openalex_work',lambda http,doi:({'authors':['Rvachev','Longini']},{}))
    assert submit_pdf(world,NEW_DOI,no_doi_pdf(tmp_path,'Leonid A. Rvachev'),'Rachel','published')['delivered']
    monkeypatch.setattr(sources,'openalex_work',lambda http,doi:(_ for _ in ()).throw(OSError('offline')))
    task=json.loads(request_path(world.inbox,NEW_DOI).read_text())
    assert task['authors']==['Rvachev','Longini']


def test_pdf_without_doi_and_unknown_author_stays_pending(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import request_path,submit_pdf
    path=request_path(world.inbox,NEW_DOI);task=json.loads(path.read_text())
    task['authors']=[];path.write_text(json.dumps(task))
    monkeypatch.setattr(sources,'openalex_work',lambda http,doi:(_ for _ in ()).throw(OSError('offline')))
    report=submit_pdf(world,NEW_DOI,no_doi_pdf(tmp_path,'Leonid A. Rvachev'),'Rachel','published')
    assert not report['delivered'] and 'no first author is known' in report['validation_issues'][0]['message']


def test_title_tolerates_scan_confusables_but_not_other_changes():
    from core.human_fulltext import _title_in
    title='Evaluation of influenza A/Hong Kong/123/77 (H1N1) ts-1A2 viruses'
    assert _title_in(title,'Evaluation of Influenza A/Hong Kong/123/77 (HlNl) ts-lA2 Viruses')
    assert not _title_in(title,'Evaluation of influenza A/Hong Kong/123/77 (H3N2) ts-1A2 viruses')


def test_group_authored_pdf_without_doi_finds_first_author_on_later_page(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import request_path,submit_pdf
    path=request_path(world.inbox,NEW_DOI);task=json.loads(path.read_text())
    task['authors']=['Babiker'];path.write_text(json.dumps(task))
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    source=tmp_path/'group.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40,50),'Daily viral load in a synthetic household cohort',fontsize=10)
        doc.new_page().insert_text((40,50),'Collaborative Group',fontsize=10)
        doc.new_page().insert_text((40,50),'Writing committee: Abdel Babiker, Sarah Darby',fontsize=10)
        doc.save(source)
    assert submit_pdf(world,NEW_DOI,source,'Rachel','published')['delivered']
    sub=json.loads(request_path(world.inbox,NEW_DOI).read_text())['last_submission']
    assert sub['first_author_pdf_pages']==[3]


def book(tmp_path,chapter_start=20,length=50,offset=10,title='Daily viral load in a synthetic household cohort'):
    """A whole-book PDF; printed page n is PDF page n+offset; the chapter opens PDF page chapter_start."""
    path=tmp_path/'book.pdf'
    with pymupdf.open() as doc:
        for p in range(1,length+1):
            page=doc.new_page()
            printed=p-offset
            if p==chapter_start:
                page.insert_text((40,50),title,fontsize=10)
                page.insert_text((40,70),'DOI: '+NEW_DOI,fontsize=10)
            elif printed>0:
                page.insert_text((40,50),f'{printed} BOOK PART HEADER',fontsize=10)
            page.insert_text((40,90),'Body text of the book.',fontsize=10)
        doc.save(path)
    return path


def chapter_world(world,monkeypatch,tmp_path,first,last):
    fail_retrieval(world,monkeypatch)
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    monkeypatch.setattr(sources,'openalex_work',lambda http,doi:({},{'biblio':{'first_page':first,'last_page':last}}))
    folder=uploads(world);folder.mkdir(parents=True,exist_ok=True)
    book(tmp_path).rename(folder/(PID+'.pdf'))
    return folder


def test_whole_book_named_for_chapter_request_submits_only_that_chapter(world,monkeypatch,tmp_path):
    from core.human_fulltext import submit_dir
    folder=chapter_world(world,monkeypatch,tmp_path,'10','17')   # printed 10-17 -> PDF 20-27
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    assert row['outcome']=='accepted' and row['chapter']['pdf_pages']==[20,27]
    sub=json.loads((world.inbox/'papers.json').read_text())[row['paper_id']]['retrieval']['human_submission']
    assert sub['extracted_from']['source_filename']==PID+'.pdf' and sub['extracted_from']['source_pages']==50
    with pymupdf.open(world.inbox/sub['source_pdf']) as chapter:
        assert len(chapter)==8


def test_chapter_extraction_refuses_when_title_does_not_open_the_range(world,monkeypatch,tmp_path):
    from core.human_fulltext import submit_dir
    folder=chapter_world(world,monkeypatch,tmp_path,'12','17')   # PDF 22: not the chapter start
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    assert row['outcome']=='skipped' and 'chapter title is not on PDF page 22' in row['reason']


def test_manual_chapter_pages_override(world,monkeypatch,tmp_path):
    from core.human_fulltext import submit_dir
    folder=chapter_world(world,monkeypatch,tmp_path,None,None)
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    assert row['outcome']=='skipped' and 'give --chapter-pages' in row['reason']
    row=submit_dir(world,folder,'Rachel','published',chapter_pages={PID:(20,30)})['results'][0]
    assert row['outcome']=='accepted' and row['chapter']['method']=='manual_page_range'


def test_author_manuscript_banner_cannot_be_declared_published(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    source=pdf(tmp_path,banner='NIH-PA Author Manuscript')
    rejected=submit_pdf(world,NEW_DOI,source,'Rachel','published')
    assert not rejected['delivered'] and 'author_manuscript' in rejected['validation_issues'][0]['message']
    assert submit_pdf(world,NEW_DOI,source,'Rachel','author_manuscript')['delivered']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_request_created_in_open_and_moved_to_done_on_acceptance(world,monkeypatch,tmp_path):
    request=fail_retrieval(world,monkeypatch)
    up=uploads(world)
    assert (up/'open'/f'{PID}.json').exists() and not (up/'done'/f'{PID}.json').exists()
    assert request['human_request_file']==str(up/'open'/f'{PID}.json')
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    report=submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')
    assert not (up/'open'/f'{PID}.json').exists() and (up/'done'/f'{PID}.json').exists()
    assert report['human_request_file']==str(up/'done'/f'{PID}.json')
    assert json.loads((up/'done'/f'{PID}.json').read_text())['status']=='resolved'


def test_accepted_pdf_stored_in_paper_folder(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    source=pdf(tmp_path)
    report=submit_pdf(world,NEW_DOI,source,'Rachel','published')
    meta=json.loads((world.inbox/'papers.json').read_text())[report['paper_id']]
    rel=meta['retrieval']['human_submission']['source_pdf']
    assert rel==f"{report['paper_id']}/human/{sha(source)[:16]}.pdf"
    assert (world.inbox/rel).exists()
    assert not list((uploads(world)/'.staging').glob('*'))


def test_accepted_drop_moves_to_done(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    up=uploads(world);up.mkdir(parents=True,exist_ok=True)
    pdf(tmp_path).rename(up/f'{PID}.pdf')
    assert submit_dir(world,up,'Rachel','published')['results'][0]['outcome']=='accepted'
    assert not (up/f'{PID}.pdf').exists() and (up/'done'/f'{PID}.pdf').exists()


def test_rejected_pdf_creates_no_inbox_folder(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import submit_dir
    up=uploads(world);up.mkdir(parents=True,exist_ok=True)
    pdf(tmp_path,banner='bioRxiv preprint').rename(up/f'{PID}.pdf')
    row=submit_dir(world,up,'Rachel','published')['results'][0]
    assert row['outcome']=='rejected'
    assert (up/f'{PID}.pdf').exists()
    assert list((up/'rejected').glob(f'{PID}-*.pdf'))
    assert not (world.inbox/PID/'human').exists()
    task=json.loads((up/'open'/f'{PID}.json').read_text())
    assert task['last_submission']['source_pdf'].startswith('uploads/rejected/')
    assert (world.inbox.parent/task['last_submission']['source_pdf']).exists()
    assert not list((up/'.staging').glob('*'))


def test_resolved_by_different_doi_uses_resolved_id_for_pdf_and_requested_id_for_request(world,monkeypatch,tmp_path):
    from core.human_fulltext import request_pdf,submit_pdf
    requested='10.1101/2020.01.01.123456'
    request_pdf(world,{'doi':NEW_DOI,'requested_doi':requested,
      'title':'Daily viral load in a synthetic household cohort'})
    rid=retrieve.paper_id_for(requested)
    assert (uploads(world)/'open'/f'{rid}.json').exists()
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    report=submit_pdf(world,requested,pdf(tmp_path),'Rachel','published')
    assert report['paper_id']==PID
    assert (world.inbox/PID/'human').is_dir() and not (world.inbox/rid/'human').exists()
    assert (uploads(world)/'done'/f'{rid}.json').exists()


def test_rerequest_moves_done_back_to_open_keeping_last_submission(world,monkeypatch,tmp_path):
    fail_retrieval(world,monkeypatch)
    from core.human_fulltext import request_pdf,submit_pdf
    monkeypatch.setattr(convert,'pdf_to_markdown',valid_conversion)
    submit_pdf(world,NEW_DOI,pdf(tmp_path),'Rachel','published')
    up=uploads(world)
    again=request_pdf(world,{'doi':NEW_DOI,'title':'Daily viral load in a synthetic household cohort'})
    assert (up/'open'/f'{PID}.json').exists() and not (up/'done'/f'{PID}.json').exists()
    assert again['human_request_file']==str(up/'open'/f'{PID}.json')
    task=json.loads((up/'open'/f'{PID}.json').read_text())
    assert task['status']=='awaiting_full_text' and task['last_submission']['provided_by']=='Rachel'


def test_automatic_recovery_moves_request_to_done(world,monkeypatch):
    from core.human_fulltext import request_pdf
    request_pdf(world,{'doi':NEW_DOI,'title':'Daily viral load in a synthetic household cohort'})
    assert prepare_for_screening(world,NEW_DOI)['delivered']
    up=uploads(world)
    assert not (up/'open'/f'{PID}.json').exists() and (up/'done'/f'{PID}.json').exists()


def test_chapter_cutout_in_paper_human_folder(world,monkeypatch,tmp_path):
    import re
    from core.human_fulltext import submit_dir
    folder=chapter_world(world,monkeypatch,tmp_path,'10','17')
    row=submit_dir(world,folder,'Rachel','published')['results'][0]
    src=json.loads((world.inbox/'papers.json').read_text())[row['paper_id']]['retrieval']['human_submission']['source_pdf']
    assert re.fullmatch(rf"{row['paper_id']}/human/[0-9a-f]{{16}}_p20-27\.pdf",src)
    assert (world.inbox/src).exists()
    assert (folder/'done'/f'{PID}.pdf').exists() and not (folder/f'{PID}.pdf').exists()
    assert not list((folder/'.staging').glob('*'))
