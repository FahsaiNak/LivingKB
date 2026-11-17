from core import sources
from core.versions import resolve_current
import pytest


class JsonHttp:
    def __init__(self, replies):
        self.replies = replies

    def get_json(self, url, **kwargs):
        return self.replies.get(url)


def test_preprint_follows_latest_published_link_not_api_array_order():
    doi = '10.1101/2022.02.10.479935'
    url = sources.BIORXIV + '/biorxiv/' + doi
    http = JsonHttp({url: {'collection': [
        {'doi': doi, 'version': '10', 'published': '10.1000/new', 'date': '2026-01-01'},
        {'doi': doi, 'version': '2', 'published': '10.1000/old', 'date': '2025-01-01'}]}})
    result = resolve_current(http, doi)
    assert result['resolved_doi'] == '10.1000/new'
    assert result['revision'] == 'v10'
    assert result['verified'] is True
    assert result['evidence_url'] == url


def test_unrelated_api_record_cannot_replace_requested_preprint():
    doi = '10.1101/2022.02.10.479935'
    http = JsonHttp({sources.BIORXIV + '/biorxiv/' + doi: {'collection': [
        {'doi': '10.1101/2020.01.01.000001', 'version': '1', 'published': '10.1000/unrelated'}]}})
    result = resolve_current(http, doi)
    assert not result or result['resolved_doi'] == doi


@pytest.mark.parametrize('pre',['10.1101/2022.02.10.479935','10.64898/2026.07.24.26358855'])
def test_journal_follows_new_doi_only_when_preprint_site_links_both_versions(pre):
    old, new = '10.1000/old', '10.1000/new'
    url = sources.BIORXIV + '/biorxiv/' + pre
    http = JsonHttp({url: {'collection': [
        {'doi': pre, 'version': '1', 'published': old},
        {'doi': pre, 'version': '2', 'published': new}]}})
    result = resolve_current(http, old, ['https://www.biorxiv.org/content/'+pre+'v1.full.pdf'])
    assert result['resolved_doi'] == new
    assert result['verified']
    assert result['preprint_doi'] == pre


def test_elife_resolves_reviewed_revision_to_verified_current_record():
    base = 'https://api.elifesciences.org/articles/92606'
    http = JsonHttp({base: {'id': '92606', 'doi': '10.7554/eLife.92606',
        'doiVersion': '10.7554/eLife.92606.3', 'status': 'vor', 'version': 1},
        base+'/versions': {'versions': [
            {'uri': 'https://doi.org/10.7554/eLife.92606.1'},
            {'doi': '10.7554/eLife.92606', 'status': 'vor'}]}})
    result = resolve_current(http, '10.7554/elife.92606.1')
    assert result['resolved_doi'] == '10.7554/elife.92606'
    assert result['revision'] == '10.7554/elife.92606.3'
    assert result['verified']


def test_unknown_elife_revision_is_not_treated_as_same_paper():
    base = 'https://api.elifesciences.org/articles/92606'
    http = JsonHttp({base: {'id': '92606', 'doi': '10.7554/eLife.92606',
        'doiVersion': '10.7554/eLife.92606.3', 'status': 'vor'}, base+'/versions': {'versions': []}})
    assert resolve_current(http, '10.7554/elife.92606.999') is None


def test_live_version_lookup_refreshes_metadata_and_offline_reuses_it(tmp_path):
    import httpx
    from core.http import Http
    doi='10.1101/2022.02.10.479935';url=sources.BIORXIV+'/biorxiv/'+doi
    revision={'value':1}
    def respond(request):
        return httpx.Response(200,json={'collection':[{'doi':doi,'version':str(revision['value']),
            'published':'NA'}]})
    http=Http(tmp_path)
    http.client=httpx.Client(transport=httpx.MockTransport(respond))
    assert resolve_current(http,doi)['revision']=='v1'
    revision['value']=2
    assert resolve_current(http,doi)['revision']=='v2'
    offline=Http(tmp_path,offline=True)
    assert resolve_current(offline,doi)['revision']=='v2'


def test_arxiv_without_a_publication_link_does_not_invent_a_new_doi():
    class ArxivHttp:
        def get(self,url,**kw):
            return 200,'application/atom+xml',b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
              <id>http://arxiv.org/abs/2405.00835v2</id><title>Current study</title>
              <summary>Current abstract.</summary></entry></feed>'''
    result=resolve_current(ArxivHttp(),'10.1016/j.sste.2024.100664',['https://arxiv.org/pdf/2405.00835'])
    assert result['resolved_doi']=='10.1016/j.sste.2024.100664'
    assert result['relation']=='no_newer_doi'


def test_arxiv_preprint_follows_its_explicit_journal_doi():
    class ArxivHttp:
        def get(self,url,**kw):
            return 200,'application/atom+xml',b'''<feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:r="http://arxiv.org/schemas/atom"><entry><id>http://arxiv.org/abs/2405.00835v2</id>
              <r:doi>10.1000/published</r:doi></entry></feed>'''
    result=resolve_current(ArxivHttp(),'10.48550/arxiv.2405.00835')
    assert result['resolved_doi']=='10.1000/published'
    assert result['revision']=='v2'
    assert result['verified']


def test_journal_can_find_updated_publication_without_a_preprint_url_hint():
    old,new,pre='10.1000/old','10.1000/new','10.1101/2022.02.10.479935'
    http=JsonHttp({sources.BIORXIV+'/pubs/medrxiv/'+old:{'collection':[
        {'published_doi':old,'biorxiv_doi':pre}]},
        sources.BIORXIV+'/medrxiv/'+pre:{'collection':[
            {'doi':pre,'version':'2','published':new}]}})
    result=resolve_current(http,old,[])
    assert result['resolved_doi']==new and result['verified']
    assert result['preprint_doi']==pre


def test_current_public_file_can_refresh_without_reusing_old_bytes(tmp_path,monkeypatch):
    import httpx
    from core.http import Http
    monkeypatch.setattr('core.http.socket.getaddrinfo',lambda *a,**kw:
        [(2,1,6,'',('8.8.8.8',443))])
    state={'body':b'old full text'}
    http=Http(tmp_path)
    http.client=httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=state['body'])))
    url='https://cdn.elifesciences.org/articles/92606/elife-92606-v1.xml'
    assert http.get_public(url)[2]==b'old full text'
    state['body']=b'updated full text'
    assert http.get_public(url,refresh=True)[2]==b'updated full text'
    assert Http(tmp_path,offline=True).get_public(url,refresh=True)[2]==b'updated full text'
