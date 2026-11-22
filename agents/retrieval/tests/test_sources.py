from core.sources import _epmc_record

from core import sources


def test_cloud_fallback_checks_doi_and_excludes_author_manuscripts():
    class PublicHttp:
        def get_public(self, url, **kwargs):
            import json
            if '?list-type=' in url:
                return 200, 'application/xml', b'''<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
                  <CommonPrefixes><Prefix>PMC42.1/</Prefix></CommonPrefixes>
                  <CommonPrefixes><Prefix>PMC42.2/</Prefix></CommonPrefixes>
                  <CommonPrefixes><Prefix>PMC42.3/</Prefix></CommonPrefixes></ListBucketResult>'''
            version = int(url.split('PMC42.')[-1].split('.')[0])
            return 200, 'application/json', json.dumps({
                'pmcid': 'PMC42', 'doi': '10.1000/wrong' if version == 2 else '10.1000/study',
                'is_manuscript': version == 1,
                'xml_url': f's3://pmc-oa-opendata/PMC42.{version}/PMC42.{version}.xml?md5=abc',
                'pdf_url': None}).encode()
    result = sources.pmc_cloud_files(PublicHttp(), 'PMC42', '10.1000/study')
    assert result == [{'xml_url': 'https://pmc-oa-opendata.s3.amazonaws.com/PMC42.3/PMC42.3.xml?md5=abc',
                       'pdf_url': None}]


def test_abstract_html_removal_preserves_inequalities_and_decodes_entities():
    record = _epmc_record({'abstractText': '<h4>Results</h4>Measurements were <92 copies '
        'in one group and >156 in another; P&lt;0.01 &amp; precision &lt;10.'})
    abstract = record['abstract']
    assert 'Measurements were <92 copies in one group and >156 in another' in abstract
    assert 'P<0.01 & precision <10.' in abstract
    assert '<h4>' not in abstract


def test_openalex_keeps_alternative_published_pdfs_without_submitted_versions(monkeypatch):
    record = sources._openalex_record({'best_oa_location': {'pdf_url': None}, 'locations': [
        {'is_oa': True, 'version': 'publishedVersion', 'pdf_url': 'https://example.org/published.pdf'},
        {'is_oa': True, 'version': 'submittedVersion', 'pdf_url': 'https://example.org/preprint.pdf'}]})
    assert record['pdf_urls'] == ['https://example.org/published.pdf']
    from core import retrieve
    monkeypatch.setattr(sources, 'openalex_work', lambda *a: (record, None))
    monkeypatch.setattr(sources, 'preprint_versions', lambda *a: [])
    routes, _, _ = retrieve.available_routes(None, '10.1000/study', None)
    assert routes['pdf'] == ['https://example.org/published.pdf']


def test_publisher_pdf_discovery_requires_exact_doi_and_keeps_ojs_paper_links():
    import pytest
    class PublisherHttp:
        def get_public(self, url, **kw):
            return 200, 'text/html', b'''<meta name="citation_doi" content="10.18637/jss.v098.i10">
              <a class="galley-link file" href="https://www.jstatsoft.org/article/view/v098i10/1428">Paper</a>
              <a class="galley-link file" href="https://www.jstatsoft.org/code.zip">R package</a>'''
    result = sources.publisher_pdf_urls(PublisherHttp(), 'https://doi.org/10.18637/jss.v098.i10',
                                        '10.18637/jss.v098.i10')
    assert result == ['https://www.jstatsoft.org/article/view/v098i10/1428']
    with pytest.raises(ValueError, match='DOI'):
        sources.publisher_pdf_urls(PublisherHttp(), 'https://doi.org/10.18637/jss.v098.i10',
                                    '10.18637/jss.v098.i11')


def test_publisher_discovery_uses_https_doi_instead_of_stale_http_landing_page():
    record = sources._openalex_record({'doi': 'https://doi.org/10.18637/jss.v098.i10',
        'primary_location': {'landing_page_url': 'http://www.jstatsoft.org/old'}})
    assert record['publisher_url'] == 'https://doi.org/10.18637/jss.v098.i10'
