import json
import pytest
from core.preparation import prepare_for_screening
from core import retrieve
from fake_sources import world, NEW_DOI


def test_preparation_ignores_novelty_and_keeps_labels_out_of_handoff(world):
    world.known.rows[NEW_DOI] = {'doi':NEW_DOI}
    report=prepare_for_screening(world,NEW_DOI)
    assert report['delivered']
    row=json.loads((world.inbox/'papers.json').read_text())[report['paper_id']]
    assert 'gold_label' not in row
    assert row['content_hash'].startswith('sha256:')


def test_valid_cache_is_checked_and_reused_without_fetch(world,monkeypatch):
    first=prepare_for_screening(world,NEW_DOI)
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k: (_ for _ in ()).throw(AssertionError('must reuse valid cache')))
    second=prepare_for_screening(world,NEW_DOI)
    assert second['delivered'] and second['cached']
    assert second['paper_id']==first['paper_id']


def test_tampered_cache_is_not_published_when_retry_fails(world,monkeypatch):
    first=prepare_for_screening(world,NEW_DOI)
    (world.inbox/first['paper_id']/'paper.md').write_text('# Wrong paper\n')
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k:{'delivered':False,'reason':'no full text','paper_id':first['paper_id']})
    result=prepare_for_screening(world,NEW_DOI)
    assert not result['delivered']
    assert first['paper_id'] not in json.loads((world.inbox/'papers.json').read_text())


def test_cached_metadata_cannot_escape_inbox(world,monkeypatch):
    first=prepare_for_screening(world,NEW_DOI)
    index=world.inbox/'papers.json';rows=json.loads(index.read_text())
    rows[first['paper_id']]['file']='../outside.md';index.write_text(json.dumps(rows))
    monkeypatch.setattr(retrieve,'retrieve',lambda *a,**k:{'delivered':False,'reason':'unavailable','paper_id':first['paper_id']})
    assert not prepare_for_screening(world,NEW_DOI)['delivered']


def test_json_tool_works_from_screening_without_core_import_collision(world):
    import subprocess,sys
    from pathlib import Path
    prepare_for_screening(world,NEW_DOI)
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([sys.executable,str(root.parent/'agents/retrieval/tool.py'),'prepare','--doi',NEW_DOI,
      '--inbox',str(world.inbox),'--offline'],cwd=root/'screening',capture_output=True,text=True,check=True)
    report=json.loads(result.stdout)
    assert report['delivered'] and report['cached']


PUBLISHER = 'https://www.nature.com/articles/example'


def publisher_page(world, monkeypatch, doi=NEW_DOI):
    monkeypatch.setattr(world.http, 'get_public', lambda url, **kw:
        (200, 'text/html', f'<meta content="{doi}" name="citation_doi">'.encode()))


def test_publisher_url_resolves_doi_and_survives_cached_preparation(world, monkeypatch):
    publisher_page(world, monkeypatch)
    first = prepare_for_screening(world, url=PUBLISHER)
    assert first['delivered'] and first['doi'] == NEW_DOI
    row = json.loads((world.inbox/'papers.json').read_text())[first['paper_id']]
    assert row['publisher_url'] == PUBLISHER
    assert row['source_url'] != PUBLISHER  # actual full-text conversion provenance stays intact
    assert prepare_for_screening(world, NEW_DOI)['cached']


def test_publisher_url_can_enrich_existing_cached_paper(world, monkeypatch):
    first = prepare_for_screening(world, NEW_DOI)
    publisher_page(world, monkeypatch)
    second = prepare_for_screening(world, NEW_DOI, url=PUBLISHER)
    assert second['cached']
    row = json.loads((world.inbox/'papers.json').read_text())[first['paper_id']]
    assert row['publisher_url'] == PUBLISHER
    assert prepare_for_screening(world, NEW_DOI)['cached']


def test_publisher_doi_mismatch_is_rejected(world, monkeypatch):
    import pytest
    publisher_page(world, monkeypatch, doi='10.1000/different')
    with pytest.raises(ValueError, match='DOI.*match'):
        prepare_for_screening(world, NEW_DOI, url=PUBLISHER)
    assert not (world.inbox/'papers.json').exists()


def test_url_only_without_article_doi_fails_explicitly(world, monkeypatch):
    import pytest
    publisher_page(world, monkeypatch, doi='')
    with pytest.raises(ValueError, match='DOI'):
        prepare_for_screening(world, url=PUBLISHER)


def test_private_publisher_url_rejected_before_fetch(world, monkeypatch):
    import pytest
    monkeypatch.setattr(world.http, 'get_public', lambda *a, **kw: pytest.fail('must not fetch'))
    with pytest.raises(ValueError):
        prepare_for_screening(world, NEW_DOI, url='https://127.0.0.1/paper')


def test_json_tool_accepts_url_and_reuses_validated_handoff(world):
    import gzip
    import subprocess
    import sys
    from pathlib import Path
    prepare_for_screening(world, NEW_DOI)
    world.http.cache_dir = world.inbox.parent/'cache'
    path = world.http._path('public:' + PUBLISHER)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps({'status':200, 'content_type':'text/html'}).encode()
        + b'\n' + f'<meta name="citation_doi" content="{NEW_DOI}">'.encode()))
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([sys.executable, str(root.parent/'agents/retrieval/tool.py'), 'prepare', '--url', PUBLISHER,
        '--inbox', str(world.inbox), '--cache-dir', str(world.http.cache_dir), '--offline'],
        cwd=root/'screening', capture_output=True, text=True, check=True)
    report = json.loads(result.stdout)
    assert report['delivered'] and report['cached'] and report['doi'] == NEW_DOI


def test_blocked_download_is_not_reported_as_content_validation(world, monkeypatch):
    monkeypatch.setattr(retrieve, 'available_routes', lambda *a:
        ({'pdf': ['https://www.nature.com/article.pdf']}, [], None))
    monkeypatch.setattr(world.http, 'get', lambda url: (403, 'text/html', b'Access denied'))
    result = prepare_for_screening(world, NEW_DOI)
    assert not result['delivered']
    assert result['failure_types'] == ['download_blocked']
    assert result['attempts'][0]['failure_type'] == 'download_blocked'
    assert 'validation' not in result['reason']


def test_invalid_xml_is_recorded_as_conversion_failure(world, monkeypatch):
    from core import sources
    monkeypatch.setattr(sources, 'epmc_fulltext_xml', lambda *a: b'<article><body>')
    monkeypatch.setattr(sources, 'pmc_cloud_files', lambda *a: [])
    monkeypatch.setattr(world.http, 'get', lambda url: (403, 'text/html', b'Access denied'))
    result = prepare_for_screening(world, NEW_DOI)
    assert not result['delivered']
    assert result['failure_types'] == ['conversion_failed', 'download_blocked', 'no_source_found']
    assert 'ParseError' in result['attempts'][0]['error']
    assert result['attempts'][-1]['route'] == 'pdf'


def test_pmc_cloud_recovers_unavailable_xml_with_actual_source_provenance(world, monkeypatch):
    from core import sources
    from pathlib import Path
    monkeypatch.setattr(sources, 'epmc_fulltext_xml', lambda *a: None)
    monkeypatch.setattr(sources, 'pmc_cloud_files', lambda *a:
        [{'xml_url': 'https://pmc-oa-opendata.s3.amazonaws.com/PMC0000001.1/PMC0000001.1.xml', 'pdf_url': None}])
    xml = (Path(__file__).parent/'data/mini_jats.xml').read_bytes().replace(
        b'</body>', b'<sec><title>Discussion</title><p>' + b'Original text. '*200 + b'</p></sec></body>')
    monkeypatch.setattr(world.http, 'get_public', lambda url, **kw: (200, 'application/xml', xml))
    report = prepare_for_screening(world, NEW_DOI)
    assert report['delivered']
    assert report['route'] == 'jats_pmc_cloud'
    meta = json.loads((world.inbox/report['paper_id']/f"{report['paper_id']}.meta.json").read_text())
    assert meta['source_url'].startswith('https://pmc-oa-opendata.s3.amazonaws.com/')


def test_pdf_validation_failure_tries_next_discovered_pdf(world, monkeypatch):
    from core import convert
    from pathlib import Path
    urls = ['https://www.nature.com/damaged.pdf', 'https://www.nature.com/full.pdf']
    monkeypatch.setattr(retrieve, 'available_routes', lambda *a: ({'pdf': urls}, [], None))
    monkeypatch.setattr(world.http, 'get', lambda url: (200, 'application/pdf',
        b'%PDF damaged' if url == urls[0] else b'%PDF complete'))
    xml = (Path(__file__).parent/'data/mini_jats.xml').read_bytes()
    good = convert.jats_to_markdown(xml).markdown + '\n' + 'Additional methods. '*200
    def extract(path, title):
        md = '# Study\n## Abstract\nMissing abstract.\n## Methods\n' + 'Methods. '*300
        return convert.Converted(md if path.read_bytes().endswith(b'damaged') else good, title, 'pdf')
    monkeypatch.setattr(convert, 'pdf_to_markdown', extract)
    result = prepare_for_screening(world, NEW_DOI)
    assert result['delivered']
    assert len(result['attempts']) == 2
    assert result['attempts'][0]['failure_type'] == 'content_validation_failed'
    meta = json.loads((world.inbox/result['paper_id']/f"{result['paper_id']}.meta.json").read_text())
    assert meta['source_url'] == urls[1]


def test_cloud_abstract_and_metadata_are_not_accepted_as_full_text(world, monkeypatch):
    from core import sources
    from pathlib import Path
    import xml.etree.ElementTree as ET
    root = ET.fromstring((Path(__file__).parent/'data/mini_jats.xml').read_bytes()).find('article')
    root.remove(root.find('body'))
    meta = root.find('.//article-meta')
    ET.SubElement(meta.find('abstract'), 'p').text = 'Abstract text only. '*200
    custom = ET.SubElement(ET.SubElement(meta, 'custom-meta-group'), 'custom-meta')
    ET.SubElement(custom, 'meta-name').text = 'Data availability'
    ET.SubElement(custom, 'meta-value').text = 'Data are available from the authors.'
    monkeypatch.setattr(sources, 'epmc_fulltext_xml', lambda *a: None)
    monkeypatch.setattr(sources, 'pmc_cloud_files', lambda *a:
        [{'xml_url': 'https://pmc-oa-opendata.s3.amazonaws.com/PMC0000001.1/PMC0000001.1.xml', 'pdf_url': None}])
    monkeypatch.setattr(world.http, 'get_public', lambda *a, **kw: (200, 'application/xml', ET.tostring(root)))
    monkeypatch.setattr(world.http, 'get', lambda *a: (403, 'text/html', b'Denied'))
    report = prepare_for_screening(world, NEW_DOI)
    assert not report['delivered']
    assert not (world.inbox/'papers.json').exists()


def test_publisher_page_can_supply_missing_pdf_without_accepting_page_as_fulltext(world, monkeypatch):
    from core import sources, convert
    from pathlib import Path
    page = 'https://www.nature.com/articles/study'
    pdf = page + '.pdf'
    monkeypatch.setattr(retrieve, 'available_routes', lambda *a: ({'publisher_pdf': page}, [], None))
    xml = (Path(__file__).parent/'data/mini_jats.xml').read_bytes()
    good = convert.jats_to_markdown(xml)
    good.markdown += '\n' + 'Original methods. '*200
    def fetch(url, **kwargs):
        if url == page:
            return 200, 'text/html', f'<meta name="citation_doi" content="{NEW_DOI}"><meta name="citation_pdf_url" content="{pdf}">'.encode()
        assert url == pdf
        return 200, 'application/pdf', b'%PDF complete'
    monkeypatch.setattr(world.http, 'get_public', fetch)
    monkeypatch.setattr(convert, 'pdf_to_markdown', lambda *a: good)
    result = prepare_for_screening(world, NEW_DOI)
    assert result['delivered']
    meta = json.loads((world.inbox/result['paper_id']/f"{result['paper_id']}.meta.json").read_text())
    assert meta['source_url'] == pdf


@pytest.mark.parametrize('message,kind', [
    ('dataset URL must use HTTPS on a supported public repository host', 'unsupported_source'),
    ('HTTP 404 from https://www.nature.com/missing', 'download_failed')])
def test_publisher_source_errors_are_not_conversion_failures(world, monkeypatch, message, kind):
    monkeypatch.setattr(retrieve, 'available_routes', lambda *a:
        ({'publisher_pdf': 'https://www.nature.com/missing'}, [], None))
    def unavailable(*a, **kw):
        raise ValueError(message)
    monkeypatch.setattr(world.http, 'get_public', unavailable)
    report = prepare_for_screening(world, NEW_DOI)
    assert not report['delivered']
    assert report['failure_types'] == [kind]


def test_preparation_uses_verified_updated_doi_and_preserves_request(world, monkeypatch):
    from core import versions
    requested = '10.1101/2022.02.10.479935'
    proof = {'requested_doi':requested,'resolved_doi':NEW_DOI,'verified':True,
             'provider':'biorxiv','relation':'published_version','revision':'v2',
             'evidence_url':sources_url(requested)}
    monkeypatch.setattr(versions, 'resolve_current', lambda http, doi, *a:
        proof if doi == requested else None)
    result = prepare_for_screening(world, requested)
    assert result['delivered'] and result['doi'] == NEW_DOI
    assert result['requested_doi'] == requested
    assert result['version_resolution']['steps'] == [proof]
    index = json.loads((world.inbox/'papers.json').read_text())
    assert retrieve.paper_id_for(requested) not in index
    row = index[result['paper_id']]
    assert row['requested_doi'] == requested
    assert row['retrieval']['version_resolution'] == result['version_resolution']
    assert requested in row['retrieval']['related_versions']
    assert 'gold_label' not in row


def sources_url(doi):
    return 'https://api.biorxiv.org/details/biorxiv/'+doi


def test_version_resolution_cycles_do_not_publish_a_handoff(world, monkeypatch):
    from core import versions
    a,b='10.1101/2020.01.01.000001','10.1101/2020.01.02.000002'
    monkeypatch.setattr(versions,'resolve_current',lambda http,doi,*args:
        {'requested_doi':doi,'resolved_doi':b if doi==a else a,'verified':True,
         'provider':'biorxiv','relation':'published_version','evidence_url':sources_url(doi)})
    report = prepare_for_screening(world,a)
    assert not report['delivered']
    assert 'cycle' in report['reason']
    assert not (world.inbox/'papers.json').exists()


def test_cached_preprint_is_not_reused_after_a_new_revision(world, monkeypatch):
    from core import sources
    from fake_sources import fake_record
    doi='10.1101/2022.02.10.479935'
    revision={'number':1}
    xml = sources.epmc_fulltext_xml(world.http,'PMC0000001')
    monkeypatch.setattr(world.http,'get',lambda *a,**kw:(200,'application/xml',xml))
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:fake_record(doi,'Study','PMC0000001'))
    monkeypatch.setattr(sources,'preprint_versions',lambda *a,**kw:
        [{'version':f"v{revision['number']}",'doi':doi,'server':'biorxiv','published_doi':None,
          'jats_url':f"https://www.biorxiv.org/content/{doi}v{revision['number']}.source.xml"}])
    first=prepare_for_screening(world,doi)
    assert first['delivered']
    revision['number']=2
    report = prepare_for_screening(world, doi)
    assert report['delivered'] and not report['cached']
    meta=json.loads((world.inbox/report['paper_id']/f"{report['paper_id']}.meta.json").read_text())
    assert meta['version']=='v2'
    assert prepare_for_screening(world,doi)['cached']


@pytest.mark.parametrize('source_doi,delivered',[('10.7554/elife.92606',True),('10.1000/unrelated',False)])
def test_elife_updated_full_text_uses_current_metadata_and_embedded_doi(world, monkeypatch,source_doi,delivered):
    from core import sources
    from pathlib import Path
    old,new='10.7554/elife.92606.3','10.7554/elife.92606'
    api='https://api.elifesciences.org/articles/92606'
    xml_url='https://cdn.elifesciences.org/articles/92606/elife-92606-v1.xml'
    abstract='Household cohorts with daily sampling are rare and valuable for kinetics. We measured viral RNA daily in 40 participants for 14 days after enrolment.'
    xml=(Path(__file__).parent/'data/mini_jats.xml').read_bytes().replace(
        b'</article-meta>',f'<article-id pub-id-type="doi">{source_doi}</article-id></article-meta>'.encode())
    xml=xml.replace(b'</body>',b'<sec><title>Discussion</title><p>'+b'Original methods. '*200+b'</p></sec></body>')
    monkeypatch.setattr(world.http,'get_json',lambda url,**kw: {'id':'92606','status':'vor',
        'doi':new,'doiVersion':old,'version':1,'xml':xml_url,'abstract':abstract} if url==api else None)
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:{'is_preprint':True,'abstract':'Stale abstract.'})
    monkeypatch.setattr(world.http,'get_public',lambda url,**kw:(200,'application/xml',xml))
    report=prepare_for_screening(world,old)
    if not delivered:
        assert not report['delivered']
        assert 'wrong_version' in report['failure_types']
        return
    assert report['delivered'] and report['doi']==new
    assert report['route']=='jats_elife'
    assert report['fidelity']==1.0
    meta=json.loads((world.inbox/report['paper_id']/f"{report['paper_id']}.meta.json").read_text())
    assert meta['source_url']==xml_url
    assert not meta['is_preprint'] and meta['version']=='published'
    assert meta['retrieval']['version_resolution']['steps'][0]['revision']==old


def test_preprint_latest_abstract_not_old_journal_abstract_is_used(world, monkeypatch):
    from core import sources
    doi='10.1101/2022.02.10.479935'
    xml_abstract='Household cohorts with daily sampling are rare and valuable for kinetics. We measured viral RNA daily in 40 participants for 14 days after enrolment.'
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:{'doi':doi,'title':'Current paper',
        'abstract':'A stale sentence that is not in the latest manuscript version.', 'pdf_urls':[]})
    monkeypatch.setattr(sources,'preprint_versions',lambda *a,**kw:[{'doi':doi,'version':'v2',
        'abstract':xml_abstract,'server':'biorxiv','published_doi':None,
        'jats_url':'https://www.biorxiv.org/content/'+doi+'v2.source.xml'}])
    from pathlib import Path
    xml=(Path(__file__).parent/'data/mini_jats.xml').read_bytes().replace(
        b'</body>',b'<sec><title>Discussion</title><p>'+b'Original methods. '*200+b'</p></sec></body>')
    monkeypatch.setattr(world.http,'get',lambda *a,**kw:(200,'application/xml',xml))
    report=prepare_for_screening(world,doi)
    assert report['delivered'] and report['fidelity']==1.0
    meta=json.loads((world.inbox/report['paper_id']/f"{report['paper_id']}.meta.json").read_text())
    assert meta['version']=='v2' and meta['is_preprint']


def test_acquisition_uses_the_same_automatic_version_resolution(world, monkeypatch):
    from core import versions, acquisition
    old='10.1101/2022.02.10.479935'
    monkeypatch.setattr(versions,'resolve_current',lambda http,doi,*args:
        {'requested_doi':old,'resolved_doi':NEW_DOI,'verified':True,'provider':'biorxiv',
         'relation':'published_version','evidence_url':sources_url(old)} if doi==old else None)
    monkeypatch.setattr(world.http,'get_public',lambda *a,**kw:(404,'text/plain',b''))
    pid,ready=acquisition.prepare_paper(world,doi=old)
    assert ready and pid==retrieve.paper_id_for(NEW_DOI)


def test_latest_preprint_cannot_fall_back_to_unversioned_pmc_content(world,monkeypatch):
    from core import sources
    from fake_sources import fake_record
    doi='10.1101/2022.02.10.479935'
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:fake_record(doi,'Study','PMC0000001'))
    monkeypatch.setattr(sources,'preprint_versions',lambda *a,**kw:[{
        'doi':doi,'server':'biorxiv','published_doi':None,'version':'v2',
        'jats_url':f'https://www.biorxiv.org/content/{doi}v2.source.xml',
        'pdf_url':f'https://www.biorxiv.org/content/{doi}v2.full.pdf'}])
    monkeypatch.setattr(world.http,'get',lambda *a,**kw:(403,'text/html',b'Denied'))
    report=prepare_for_screening(world,doi)
    assert not report['delivered']
    assert 'jats_pmc' not in report['routes_available']
    assert not (world.inbox/'papers.json').exists()


def test_cached_elife_record_is_refreshed_when_current_publication_version_changes(world,monkeypatch):
    from core import sources
    from pathlib import Path
    old,new='10.7554/elife.92606.3','10.7554/elife.92606'
    state={'version':1}
    api='https://api.elifesciences.org/articles/92606'
    xml=(Path(__file__).parent/'data/mini_jats.xml').read_bytes().replace(b'</article-meta>',
        f'<article-id pub-id-type="doi">{new}</article-id></article-meta>'.encode())
    xml=xml.replace(b'</body>',b'<sec><title>Discussion</title><p>'+b'Original methods. '*200+b'</p></sec></body>')
    monkeypatch.setattr(sources,'epmc_by_doi',lambda *a:None)
    monkeypatch.setattr(world.http,'get_json',lambda url,**kw:{'id':'92606','status':'vor','doi':new,
        'doiVersion':old,'version':state['version'],
        'xml':f"https://cdn.elifesciences.org/articles/92606/elife-92606-v{state['version']}.xml"}
        if url==api else None)
    monkeypatch.setattr(world.http,'get_public',lambda *a,**kw:(200,'application/xml',xml))
    assert prepare_for_screening(world,old)['delivered']
    state['version']=2
    report=prepare_for_screening(world,old)
    assert report['delivered'] and not report['cached']
    meta=json.loads((world.inbox/report['paper_id']/f"{report['paper_id']}.meta.json").read_text())
    assert meta['source_url'].endswith('-v2.xml')
    assert prepare_for_screening(world,old)['cached']
