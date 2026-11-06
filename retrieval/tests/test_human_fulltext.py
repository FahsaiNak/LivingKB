"""Human PDF requests preserve identity, validation and screening handoff rules."""
import hashlib,json
from pathlib import Path
import pymupdf
import pytest
from core import retrieve, sources, convert
from core.preparation import prepare_for_screening
from test_agent import world, NEW_DOI, fake_record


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
        page.insert_text((40,70),'DOI: '+doi,fontsize=10)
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
    assert json.loads(Path(pending['human_request_file']).read_text())['status']=='resolved'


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
