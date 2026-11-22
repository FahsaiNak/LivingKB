"""PMC title discovery and direct full-text fallback, without network access."""
import json
from urllib.parse import parse_qs, urlparse
import pytest
from core import sources, retrieve
from core.preparation import prepare_for_screening
from fake_sources import world, NEW_DOI, fake_record

PMC_BY_TITLE = sources.pmc_by_title


class SearchHttp:
    def __init__(self, doi=NEW_DOI, title='Daily viral load in a synthetic household cohort'):
        self.doi, self.title, self.urls = doi, title, []

    def get_json(self, url):
        self.urls.append(url)
        if 'esearch.fcgi' in url:
            return {'esearchresult': {'idlist': ['42']}}
        return {'result': {'uids': ['42'], '42': {'title': self.title,
            'articleids': [{'idtype': 'doi', 'value': self.doi},
                           {'idtype': 'pmcid', 'value': 'PMC42'}]}}}


def test_title_search_uses_pmc_and_verifies_title_and_doi():
    http = SearchHttp()
    record = sources.pmc_by_title(http, http.title + '.', NEW_DOI)
    assert record['pmcid'] == 'PMC42'
    query = parse_qs(urlparse(http.urls[0]).query)
    assert query['db'] == ['pmc'] and '[Title]' in query['term'][0]


@pytest.mark.parametrize('doi,title', [
    ('10.1000/other', 'Daily viral load in a synthetic household cohort'),
    (NEW_DOI, 'Correction to daily viral load in a synthetic household cohort'),
    ('', 'Daily viral load in a synthetic household cohort')])
def test_title_search_rejects_unverified_candidates(doi, title):
    assert sources.pmc_by_title(SearchHttp(doi, title),
        'Daily viral load in a synthetic household cohort', NEW_DOI) is None


JATS = b'''<article><front><article-meta><article-id pub-id-type="doi">10.1000/new.paper</article-id>
<title-group><article-title>Daily viral load in a synthetic household cohort</article-title></title-group>
</article-meta></front><body><sec><title>Results</title><p>''' + b'Full text. ' * 250 + b'</p></sec><sec><title>Data availability</title><p>Data are public.</p></sec></body></article>'


def test_oai_unwraps_article_and_normalizes_jats_namespace():
    class OaiHttp:
        def get_public(self, url, **kwargs):
            assert 'metadataPrefix=pmc' in url and kwargs['max_bytes'] == 16_000_000
            return 200, 'application/xml', b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><GetRecord><record><metadata>' + JATS + b'</metadata></record></GetRecord></OAI-PMH>'
    body = sources.pmc_oai_xml(OaiHttp(), 'PMC42')
    conv = retrieve.convert.jats_to_markdown(body)
    assert conv.source_doi == NEW_DOI and 'Full text.' in conv.markdown


def test_oai_permission_error_is_not_treated_as_full_text():
    class OaiHttp:
        def get_public(self, url, **kwargs):
            return 200, 'application/xml', b'<OAI-PMH><error code="cannotDisseminateFormat">Full text unavailable</error></OAI-PMH>'
    with pytest.raises(ValueError, match='cannotDisseminateFormat'):
        sources.pmc_oai_xml(OaiHttp(), 'PMC42')


def test_title_discovery_recovers_missing_pmcid(world, monkeypatch):
    record = fake_record(NEW_DOI, 'Daily viral load in a synthetic household cohort')
    monkeypatch.setattr(sources, 'epmc_by_doi', lambda *a: record)
    monkeypatch.setattr(world.http, 'get_json', SearchHttp().get_json)
    monkeypatch.setattr(sources, 'pmc_by_title', PMC_BY_TITLE)
    result = prepare_for_screening(world, NEW_DOI)
    assert result['delivered']
    assert result['pmc_discovery']['pmcid'] == 'PMC42'
    row = json.loads((world.inbox/'papers.json').read_text())[result['paper_id']]
    assert row['retrieval']['pmc_discovery']['method'] == 'title_search'


def test_direct_oai_recovers_when_existing_xml_is_missing(world, monkeypatch):
    monkeypatch.setattr(sources, 'epmc_fulltext_xml', lambda *a: None)
    monkeypatch.setattr(sources, 'pmc_cloud_files', lambda *a: [])
    monkeypatch.setattr(sources, 'pmc_oai_xml', lambda *a: JATS)
    record = fake_record(NEW_DOI, 'Daily viral load in a synthetic household cohort', 'PMC42')
    record['abstract'] = ''
    monkeypatch.setattr(sources, 'epmc_by_doi', lambda *a: record)
    result = prepare_for_screening(world, NEW_DOI)
    assert result['delivered'] and result['route'] == 'jats_pmc_oai'
    row = json.loads((world.inbox/'papers.json').read_text())[result['paper_id']]
    assert 'api/oai/' in row['source_url']


def test_direct_oai_rejects_other_doi(world, monkeypatch):
    monkeypatch.setattr(sources, 'epmc_fulltext_xml', lambda *a: None)
    monkeypatch.setattr(sources, 'pmc_cloud_files', lambda *a: [])
    monkeypatch.setattr(sources, 'pmc_oai_xml', lambda *a: JATS.replace(NEW_DOI.encode(), b'10.1000/other'))
    monkeypatch.setattr(world.http, 'get', lambda *a: (403, 'text/html', b'blocked'))
    result = prepare_for_screening(world, NEW_DOI)
    assert not result['delivered']
    assert any(a.get('failure_type') == 'wrong_version' for a in result['attempts'])


def test_title_search_reports_api_failure_instead_of_no_match():
    class FailedHttp:
        def get_json(self, url):
            return None
    with pytest.raises(ValueError, match='PMC title search failed'):
        sources.pmc_by_title(FailedHttp(), 'Study title', NEW_DOI)


def test_oai_reads_permission_error_from_http_400():
    class OaiHttp:
        def get_public(self, url, **kwargs):
            return 400, 'application/xml', b'<OAI-PMH><error code="cannotDisseminateFormat">Full text unavailable</error></OAI-PMH>'
    with pytest.raises(ValueError, match='cannotDisseminateFormat'):
        sources.pmc_oai_xml(OaiHttp(), 'PMC42')
