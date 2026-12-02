"""Verified version links from preprint services, never inferred from title similarity."""
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

from . import sources

ELIFE = 'https://api.elifesciences.org/articles/'
ARXIV = 'https://export.arxiv.org/api/query?id_list='


def elife_abstract(data):
    block = data.get('abstract') or ''
    if isinstance(block, str):
        return sources._abstract_text(block)
    def paragraphs(node):
        if isinstance(node, list):
            return [text for item in node for text in paragraphs(item)]
        if isinstance(node, dict):
            if node.get('type') == 'paragraph':
                return [sources._abstract_text(node.get('text'))]
            return paragraphs(node.get('content', []))
        return []
    return ' '.join(paragraphs(block))


def elife_article(http, doi, refresh=False):
    match = re.fullmatch(r'10\.7554/elife\.(\d+)(?:\.\d+)?', sources.normalize_doi(doi))
    if not match:
        return None
    url = ELIFE + match[1]
    data = http.get_json(url, refresh=True) if refresh else http.get_json(url)
    if not data or str(data.get('id')) != match[1]:
        return None
    allowed = {sources.normalize_doi(data.get(k)) for k in ('doi','doiVersion')}
    if sources.normalize_doi(doi) not in allowed:
        history = (http.get_json(url+'/versions', refresh=True) if refresh
                   else http.get_json(url+'/versions')) or {}
        allowed.update(sources.normalize_doi(v.get(key))
                       for v in history.get('versions', []) for key in ('uri','doi','doiVersion'))
    return data if sources.normalize_doi(doi) in allowed else None


def arxiv_article(http, identifier, refresh=True):
    identifier = re.sub(r'v\d+$', '', identifier)
    if not re.fullmatch(r'\d{4}\.\d{4,5}', identifier):
        return None
    url = ARXIV + identifier
    status, _, body = http.get(url, refresh=True) if refresh else http.get(url)
    if status != 200:
        return None
    ns = {'a':'http://www.w3.org/2005/Atom', 'r':'http://arxiv.org/schemas/atom'}
    for entry in ET.fromstring(body).findall('a:entry', ns):
        actual = (entry.findtext('a:id', '', ns)).rsplit('/',1)[-1]
        if re.sub(r'v\d+$', '', actual) != identifier:
            continue
        published = sources.normalize_doi(entry.findtext('r:doi', '', ns))
        return {'published_doi':published or None, 'revision':actual,
                'title':entry.findtext('a:title', '', ns),
                'abstract':entry.findtext('a:summary', '', ns),
                'pdf_url':'https://arxiv.org/pdf/'+actual, 'evidence_url':url}
    return None


def resolve_current(http, doi, source_urls=None):
    """Return a verified current identifier, or None when no relationship is established."""
    doi = sources.normalize_doi(doi)
    if doi.startswith('10.7554/elife.'):
        data = elife_article(http, doi, refresh=True)
        if not data or data.get('status') != 'vor':
            return None
        target = sources.normalize_doi(data.get('doi'))
        return {'requested_doi':doi, 'resolved_doi':target, 'provider':'elife',
                'relation':'version_of_record', 'revision':sources.normalize_doi(data.get('doiVersion')),
                'publication_version':data.get('version'), 'version_date':data.get('versionDate'),
                'verified':True, 'evidence_url':ELIFE+str(data['id'])}

    pre = doi if sources.is_rxiv(doi) else None
    server, journal_linked = None, False
    for url in source_urls or ():
        parsed = urlsplit(url)
        if parsed.hostname in {'www.biorxiv.org','www.medrxiv.org','biorxiv.org','medrxiv.org'}:
            match = re.search(r'(?:(10\.(?:1101|64898))/)?(\d{4}\.\d{2}\.\d{2}\.\d+)', parsed.path)
            if match:
                pre, server = (match[1] or '10.1101')+'/'+match[2], parsed.hostname.removeprefix('www.').split('.')[0]
                break
    arxiv_hint = any(urlsplit(url).hostname in {'arxiv.org','www.arxiv.org','export.arxiv.org'}
                     for url in source_urls or ())
    if not pre and source_urls is not None and not arxiv_hint:
        for candidate_server in ('biorxiv','medrxiv'):
            pubs = http.get_json(f'{sources.BIORXIV}/pubs/{candidate_server}/{doi}',refresh=True) or {}
            matches = {sources.normalize_doi(v.get('biorxiv_doi')) for v in pubs.get('collection',[])
                       if sources.normalize_doi(v.get('published_doi')) == doi
                       and sources.is_rxiv(sources.normalize_doi(v.get('biorxiv_doi')))}
            if len(matches) > 1:
                return None
            if matches:
                pre,server,journal_linked = matches.pop(),candidate_server,True
                break
    if pre:
        versions = sources.preprint_versions(http, pre, refresh=True)
        if not versions:
            return None
        latest = versions[-1]
        target = latest.get('published_doi') or pre
        if not re.fullmatch(r'10\.\d{4,9}/\S+', target):
            return None
        if doi != pre:
            # A journal input must be explicitly linked by the preprint site;
            # discovering a PDF with a similar title is not enough.
            known = {v.get('published_doi') for v in versions}
            if doi not in known and not journal_linked:
                url = f'{sources.BIORXIV}/pubs/{server or latest["server"]}/{doi}'
                pubs = http.get_json(url, refresh=True) or {}
                if not any(sources.normalize_doi(v.get('biorxiv_doi')) == pre
                           and sources.normalize_doi(v.get('published_doi')) == doi
                           for v in pubs.get('collection', [])):
                    return None
            if target == pre:
                target = doi  # Never downgrade a journal input to an older preprint.
        return {'requested_doi':doi, 'resolved_doi':target, 'provider':latest['server'],
                'relation':'published_version' if target != pre else 'latest_preprint_revision',
                'revision':latest['version'], 'preprint_doi':pre, 'verified':True,
                'evidence_url':f'{sources.BIORXIV}/{latest["server"]}/{pre}'}

    arxiv_id = doi.removeprefix('10.48550/arxiv.') if doi.startswith('10.48550/arxiv.') else None
    for url in source_urls or ():
        parsed = urlsplit(url)
        if parsed.hostname in {'arxiv.org','www.arxiv.org','export.arxiv.org'}:
            arxiv_id = parsed.path.rsplit('/',1)[-1].removesuffix('.pdf')
    if arxiv_id:
        record = arxiv_article(http, arxiv_id)
        if not record:
            return None
        target = record['published_doi']
        # arXiv's publication field proves a preprint-to-journal relationship.
        # It cannot prove two different journal DOIs are versions of each other.
        if target and target != doi and not doi.startswith('10.48550/arxiv.'):
            return None
        return {'requested_doi':doi, 'resolved_doi':target or doi, 'provider':'arxiv',
                'relation':('published_version' if target else 'latest_preprint_revision'
                            if doi.startswith('10.48550/arxiv.') else 'no_newer_doi'),
                'revision':('v'+record['revision'].rsplit('v',1)[-1]
                            if doi.startswith('10.48550/arxiv.') else record['revision']), 'verified':True,
                'evidence_url':record['evidence_url']}
    return None
