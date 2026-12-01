"""Trace empirical data sources and verify inclusion against a target-KB snapshot."""
import hashlib
import json
import re
from .inspection import field_evidence_ok
from .rules import assess_eligibility
from .tools import ToolBox
from .kb import enabled as kb_enabled, creation_coverage, _doi as kb_doi, _split as kb_split, cohort_mentions
from .paper import normalize
from .llm import LLMError, LLMBackendError

MATCH_STRENGTH = {'identifier':0, 'related':1, 'cohort':2, 'candidate':3}
UNKNOWN = {'status':'unknown', 'verified':False, 'critic_confirmed':False,
           'additional_data':'unknown', 'matches':[], 'issues':[]}


def _source_schema(call_ids, evidence_ids, source_keys):
    selection = {'type':'array','maxItems':3,'items':{'enum':list(evidence_ids) or ['__none__']}}
    return {'type':'object','properties':{
        'origin':{'enum':['primary','reused','mixed','unknown']}, 'origin_evidence_ids':selection,
        'additional_data':{'enum':['yes','no','unknown']},'additions_evidence_ids':selection,
        'sources':{'type':'array','maxItems':4,'items':{'type':'object','properties':{
            'source_key':{'enum':list(source_keys)},
            **{k:{'type':'string','maxLength':240} for k in ('cohort','scope')},
            'contribution':{'enum':['original','reused','unknown']},
            'source_call_ids':{'type':'array','maxItems':4,'items':{'enum':call_ids or ['__none__']}},
            'evidence_ids':selection},
            'required':['source_key','cohort','scope','contribution','source_call_ids','evidence_ids'],
            'additionalProperties':False}}},
        'required':['origin','origin_evidence_ids','additional_data','additions_evidence_ids','sources'],
        'additionalProperties':False}


def provenance_choices(paper, context, log):
    """The harness owns identifiers, quotations and their original tool references."""
    choices = {}
    bodies = list(context['result'].get('source_passages',[]))
    bodies += list(context['result'].get('sections',{}).values())
    bodies += list(context['result'].get('source_references',[]))
    for body in bodies:
        for sentence in re.split(r'(?<=[.!?])\s+|\n+',body):
            sentence = sentence.strip()[:240]
            if len(sentence)<12 or any(e['quote']==sentence for e in choices.values()):continue
            choices[f'e{len(choices)}']={'quote':sentence,'tool_call_id':context['id']}
            if len(choices)>=48:break
        if len(choices)>=48:break
    candidates = {'current':{'source_doi':paper['meta']['doi'],'dataset_id':''}}
    for doi in context['result'].get('candidate_dois',[]):
        doi = doi.rstrip('.,;')
        if doi.lower()!=paper['meta']['doi'].lower():
            candidates[f'doi-{len(candidates)}']={'source_doi':doi,'dataset_id':''}
    for accession in dict.fromkeys(re.findall(r'\b(?:NCT\d{8}|GSE\d+|PRJ[A-Z]{2}\d+)\b',paper['text'])):
        if len(candidates)>=24:break
        candidates[f'dataset-{len(candidates)}']={'source_doi':'','dataset_id':accession}
    return choices,candidates


def expand_trace(out, choices, candidates):
    def proof(ids):return [dict(choices[eid]) for eid in ids if eid in choices]
    sources = []
    for source in out.get('sources',[]):
        key = source.get('source_key');ids = source.get('evidence_ids',[])
        invalid = ([] if key in candidates else ['unknown_source_key'])
        if any(eid not in choices for eid in ids):invalid.append('unknown_evidence_id')
        sources.append({**source,**candidates.get(key,{'source_doi':'','dataset_id':''}),
                        'evidence':proof(ids),'selection_errors':invalid})
    origin_ids = out.get('origin_evidence_ids',[]);addition_ids=out.get('additions_evidence_ids',[])
    return {**out,'sources':sources,'origin_evidence':proof(origin_ids),
            'additions_evidence':proof(addition_ids),
            'selection_issues':['unknown_evidence_id'] if any(i not in choices for i in origin_ids+addition_ids) else []}


def validate_sources(out, paper, log):
    """Keep only real identifiers and exact source-relationship evidence."""
    sources, issues, rejected = [], list(out.get('selection_issues',[])), []
    if len(out.get('sources',[])) > 4:issues.append('source_budget_exceeded')
    calls = {c['id']:c for c in log if c['tool']=='verify_data_access'
             and c['result'].get('status') in {'verified','source_verified'}}
    for index,source in enumerate(out.get('sources',[])[:4]):
        doi = re.sub(r'^https?://(?:dx\.)?doi.org/', '', source.get('source_doi','').strip(), flags=re.I).lower().rstrip('.,;')
        dataset = source.get('dataset_id','').strip()
        doi_present = normalize(doi)==normalize(paper['meta']['doi']) or bool(re.search(
            r'(?<![\w/])'+re.escape(normalize(doi))+r'(?![\w/(-]|\.[\w])',normalize(paper['text'])))
        errors = list(source.get('selection_errors',[]))
        if not doi and not dataset:errors.append('source_identifier_missing')
        if doi and (not re.fullmatch(r'10\.\d{4,9}/\S+',doi) or not doi_present):errors.append('doi_not_in_source')
        if dataset and (len(dataset)<4 or dataset.lower() not in paper['text'].lower()):errors.append('dataset_not_in_source')
        if not source.get('scope'):errors.append('scope_missing')
        if not field_evidence_ok(source.get('evidence',[]),paper,log):errors.append('invalid_evidence_reference')
        if any(cid not in calls for cid in source.get('source_call_ids',[])):errors.append('invalid_artifact_binding')
        if errors:
            rejected.append({'candidate':source,'reasons':errors});issues.extend(errors);continue
        sources.append({**{k:v for k,v in source.items() if k!='selection_errors'},
                        'source_id':f'source-{index}','source_doi':doi})
    additional = out.get('additional_data','unknown');additions = out.get('additions_evidence',[])
    if additional!='unknown' and not field_evidence_ok(additions,paper,log):
        additional='unknown';issues.append('invalid_additions_evidence')
    return {'origin':out.get('origin','unknown'),'origin_evidence':out.get('origin_evidence',[]),
            'sources':sources,'additional_data':additional,'additions_evidence':additions,
            'rejected_candidates':rejected,'issues':list(dict.fromkeys(issues))}


def _excerpt_of(quote, texts, minimum=20):
    """True when `quote` is one of `texts` or a verbatim excerpt (at least `minimum` characters) of one."""
    quote = normalize(quote or '')
    return bool(quote) and any(quote == normalize(t) or (len(quote) >= minimum and quote in normalize(t))
                               for t in texts)


KB_QUOTE_FIELDS = ('title', 'cohort', 'cohort_aliases', 'collection_period', 'data_scope', 'source_dois',
                   'evidence')
_FIELD_LABEL = re.compile(r'^(?:' + '|'.join(KB_QUOTE_FIELDS) + r')\s*:\s*', re.I)


def _kb_quote_ok(quote, hit):
    """A KB quote must be copied from the record: the whole data_scope, or excerpts of its fields
    (title, cohort, aliases, collection period, data_scope, source DOIs) joined with ';', each
    optionally labelled with its field name ('collection_period: 2020-03-11 to 2022-07-28')."""
    if _excerpt_of(quote, [hit.get('data_scope', '')]):
        return True
    fields = [normalize(hit.get(name) or '') for name in KB_QUOTE_FIELDS]
    parts = [normalize(_FIELD_LABEL.sub('', part.strip())) for part in (quote or '').split(';')]
    parts = [part for part in parts if part]
    return (bool(parts) and sum(len(p) for p in parts) >= 10
            and all(any(part in field for field in fields if field) for part in parts))


def validate_coverage(proposal, provenance, matches, critic_confirmed=False, combined=False, paper=None):
    """Candidate identities cannot stand in for evidence of observation coverage. With combined=True
    (one publication filed as several KB records) partial edges may together cover a source.

    A source/record pair is accepted when at least one of its edges is valid: the models often repeat a
    pair once per quote, and one weak quote must not discard the others. A source quote may come from
    the traced evidence or, verbatim, from the paper itself; a KB quote from any KB record field."""
    from .paper import quote_in_paper
    sources = {s['source_id']:s for s in provenance['sources']}
    accepted, issues = [], []
    edges = {}
    for item in proposal.get('matches',[]):
        edges.setdefault((item.get('source_id'),item.get('kb_record_id')),[]).append(item)
    for pair, items in edges.items():
        source = sources.get(pair[0]);hit = matches.get(pair[1])
        def quoted(item):
            quote = item.get('source_quote') or ''
            return ((_excerpt_of(quote, [e['quote'] for e in source['evidence']])
                     or (paper is not None and len(normalize(quote)) >= 20 and quote_in_paper(quote, paper)))
                    and _kb_quote_ok(item.get('kb_quote'), hit))
        valid = [item for item in items if source and hit and hit.get('data_scope') and quoted(item)]
        if not valid:
            issues.append('Coverage match lacks source evidence or a real KB data-scope quote.');continue
        if len({item.get('coverage') for item in valid}) > 1:
            issues.append('Duplicate or contradictory source/KB coverage comparison.');continue
        item = valid[0]
        linked = {kb_doi(d) for d in kb_split(hit.get('source_dois',''))}
        same_identifier = ((source.get('source_doi') and (source['source_doi'] in (hit.get('doi'),hit.get('source_doi'))
                                                          or kb_doi(source['source_doi']) in linked))
                           or (source.get('dataset_id') and source['dataset_id']==hit.get('dataset_id')))
        if not same_identifier and item.get('coverage') != 'none':
            issues.append('Coverage match has no exact source DOI or dataset identifier.');continue
        accepted.append(item)
    status = proposal.get('status','unknown')
    all_ids = {m['source_id'] for m in accepted if m.get('coverage')=='all'}
    covered_ids = {m['source_id'] for m in accepted if m.get('coverage') in ({'all','partial'} if combined else {'all'})}
    if not critic_confirmed:
        issues.append('Critic has not independently confirmed the coverage assessment.')
    if status == 'all' and (not sources or covered_ids!=set(sources) or provenance['additional_data']!='no'):
        issues.append('Complete inclusion requires every source covered and evidenced absence of additional observations.')
    if status == 'partial' and (not any(m.get('coverage') in {'all','partial'} for m in accepted)
                                or provenance['additional_data']!='yes'):
        issues.append('Partial overlap requires evidenced additional observations and at least one supported overlap.')
    if status == 'none':
        negative = {(m['source_id'],m['kb_record_id']) for m in accepted if m['coverage']=='none'}
        if negative != {(sid,kid) for sid in sources for kid in matches}:
            issues.append('No coverage requires supported non-overlap comparisons for every source/candidate pair.')
    if status not in {'all','partial','none','unknown'}:issues.append('Invalid coverage status.')
    if status == 'partial' and not any(s.get('contribution') == 'original' and s['source_id'] not in all_ids for s in sources.values()):
        issues.append('Additional observations need a distinguishable original-source scope.')
    if status == 'unknown':issues.append(proposal.get('reason') or 'Coverage assessment unresolved.')
    if provenance['issues']:issues.extend(provenance['issues'])
    return {'status':status if not issues else 'unknown', 'verified':not issues and status!='unknown',
            'critic_confirmed':critic_confirmed, 'additional_data':provenance['additional_data'],
            'matches':accepted, 'issues':issues}


def publication_provenance(provenance, paper, state, records=None):
    """One source standing for every observation the publication reports or analyses, evidenced by the
    trace's origin/additions quotes, the Reader's empirical fact and, for the matched KB records, their
    curated study evidence (KB studies.csv) where it quotes this paper - e.g. the sentence naming each
    source the paper pooled, which the trace may have missed. None without evidence to quote."""
    from .paper import quote_in_paper
    curated = [{'quote': q.strip(), 'source': f"KB study evidence ({m.get('study_id')})"}
               for m in (records or {}).values() for q in (m.get('evidence') or '').split(' | ')
               if q.strip() and quote_in_paper(q.strip(), paper)]
    evidence, seen = [], set()
    for item in (provenance.get('origin_evidence') or []) + (provenance.get('additions_evidence') or []) \
            + (state['facts'].get('empirical',{}).get('evidence') or []) + curated:
        if isinstance(item,dict) and item.get('quote') and item['quote'] not in seen:
            seen.add(item['quote']);evidence.append(item)
    if not evidence:
        return None
    calls = [c['id'] for c in state['tool_log'] if c['tool']=='verify_data_access'
             and c['result'].get('status') in {'verified','source_verified'}]
    source = {'source_id':'publication','source_doi':kb_doi(paper['meta']['doi']),'dataset_id':'','cohort':'',
              'scope':'All observations this publication reports or analyses, including data reused from other studies',
              'contribution':'original','source_call_ids':calls,'evidence':evidence}
    return {**{k:v for k,v in provenance.items() if k not in {'semantic_review','rejected_candidates'}},
            'sources':[source],'issues':[],'additional_data':'unknown'}


RELATION = {'identifier': "filed under this publication's own DOI",
            'related': 'lists this publication among the publications whose observations it contains',
            'cohort': 'names the same cohort (not proof of shared participants)',
            'candidate': 'title/cohort/scope text match only'}


def _curated_from(match, paper):
    """A KB record filed under this publication's own DOI whose rows OPKC curators imported from it."""
    return (match.get('match_type') == 'identifier' and match.get('record_origin') == 'opkc_import'
            and kb_doi(paper['meta']['doi']) == match.get('doi'))


def _inclusion_confirmed(match, paper):
    return bool(match.get('link_confirmed')) or _curated_from(match, paper)


def _for_models(matches, paper):
    """KB records as the models see them: the relation spelled out and the curator's confirmation as an
    explicit yes/no, instead of internal match types that read like a weaker kind of link."""
    out = {}
    for rid, m in matches.items():
        record = {k: v for k, v in m.items() if k not in ('match_type', 'link_confirmed', 'record_id', 'record_origin')
                  and v not in ('', None)}
        record['relation_to_publication'] = ('curated by OPKC from this publication and filed under its DOI'
                                             if _curated_from(m, paper) else RELATION.get(m.get('match_type'), m.get('match_type')))
        record['inclusion_confirmed_by_curator'] = _inclusion_confirmed(m, paper)
        out[rid] = record
    return out


def _combined(matches):
    """Totals over several KB records, read from their data_scope, so the models need not add them up."""
    rows = individuals = 0
    days = []
    for m in matches.values():
        scope = m.get('data_scope') or ''
        rows += int((re.search(r'(\d+) measurement rows', scope) or [0, 0])[1])
        individuals += int((re.search(r'(\d+) distinct individuals', scope) or [0, 0])[1])
        span = re.search(r'TimeDays (-?\d+(?:\.\d+)?) to (-?\d+(?:\.\d+)?)', scope)   # a full stop may end it
        if span:
            days += [float(span[1]), float(span[2])]
    return {'records': len(matches), 'measurement_rows': rows,
            'distinct_individuals_summed_across_records': individuals,
            'note': 'Each record has its own StudyID, so individuals add up across records.',
            **({'TimeDays_span': f'{min(days):g} to {max(days):g}'} if days else {})}


def assess_coverage(provenance, matches, paper, ctx, state, publication_level=False):
    """Librarian proposes source/KB coverage edges against the KB data_scope; the Critic challenges them."""
    edge = {'type':'object','properties':{'source_id':{'enum':[s['source_id'] for s in provenance['sources']]},
        'kb_record_id':{'enum':list(matches)},'coverage':{'enum':['all','partial','none','unknown']},
        'source_quote':{'type':'string','maxLength':240},'kb_quote':{'type':'string','maxLength':1000}},
        'required':['source_id','kb_record_id','coverage','source_quote','kb_quote'],'additionalProperties':False}
    schema = {'type':'object','properties':{'status':{'enum':['all','partial','none','unknown']},
        'matches':{'type':'array','maxItems':8,'items':edge},'reason':{'type':'string','maxLength':600}},
        'required':['status','matches','reason'],'additionalProperties':False}
    system = ('Compare the specific source observations with actual KB record data_scope. DOI/cohort/preprint '
        'identity alone is only a candidate. Return all only if every relevant observation OF THE SOURCE is '
        'in the KB records, i.e. the source has no patients, measurements or follow-up that the KB records lack; '
        'extra patients, measurements or follow-up IN THE KB never prevent all. Return partial when the source '
        'has observations the KB records lack (its additions), naming them. '
        'Return none for related candidates only with an explicit non-overlap comparison for every source/candidate pair. '
        'Missing KB scope or uncertain comparison is unknown. Quote source evidence and exact KB data_scope; '
        'do not invent matches or use a screening/reference label as inclusion proof. '
        'Coverage is about the SOURCE observations: all means every one of them is already in the KB records; '
        'KB records that hold MORE (other people, periods, variants, specimens) are still all. Use partial '
        'only when the source has observations the KB records lack, and name them; never lower coverage '
        'because the KB holds extra data. kb_quote may be an exact excerpt of data_scope.')
    confirmed = [rid for rid, m in matches.items() if _inclusion_confirmed(m, paper)]
    if confirmed:
        system += (' Curators have established (OPKC curated these records from this publication, or KB '
            'studies.csv confirms the link) that this publication\'s '
            'observations are included in KB records ' + ', '.join(confirmed) + ' (inclusion_confirmed_by_curator=true). Treat that as inclusion '
            'evidence: return all for them unless the source and the KB record contradict each other on '
            'collection period, host, specimen or assay; state any contradiction found.')
    if publication_level:
        system += (' These KB records are filed under this publication\'s own DOI. Compare every observation the '
            'publication reports or analyses, including data it reused from other studies, with the combined '
            'data_scope of all records: hosts, specimens, individuals, assays, units and time span. Several '
            'records together may cover the publication: compare against combined_kb_records (totals over all '
            'records) rather than any single record. Return all only if they cover every such observation.')
    payload = json.dumps({'provenance':provenance,'kb_matches':_for_models(matches, paper),
                          **({'combined_kb_records':_combined(matches)} if publication_level and len(matches) > 1 else {})},
                         ensure_ascii=False)
    # A model backend failure here (e.g. a GPU kernel crash on one prompt) leaves this paper's coverage
    # unresolved for review instead of stopping the whole screening run.
    try:
        proposal = ctx.llm.complete('librarian.coverage',paper['id'],system,payload,schema,tier=state['tier'])
    except LLMBackendError as exc:
        return {**UNKNOWN,'additional_data':provenance.get('additional_data','unknown'),
                'issues':[f'Coverage model failed; comparison left for review: {exc}'[:300]],'model_failure':'librarian.coverage'}
    review_schema = {'type':'object','properties':{'confirmed':{'type':'boolean'},'reason':{'type':'string','maxLength':600}},
                     'required':['confirmed','reason'],'additionalProperties':False}
    try:
        review = ctx.llm.complete('critic.coverage',paper['id'],system+' Independently challenge the proposed coverage; '
        'confirm only if identifiers, observation scope, additions and every edge are supported. KB counts LARGER '
        'than the publication\'s (more individuals, rows, samples, a longer period) are consistent with all; only a '
        'publication count above the KB\'s, or a host, specimen, assay or period the KB records lack, is a mismatch.',
        payload+'\nProposal:\n'+json.dumps(proposal),review_schema,tier=state['tier'])
    except LLMBackendError as exc:
        review = {'confirmed': False, 'reason': f'Critic model failed; not confirmed: {exc}'[:600], 'model_failure': True}
    if publication_level:
        # Whether observations beyond the KB exist is exactly what this comparison decides.
        provenance = {**provenance,'additional_data':{'all':'no','partial':'yes'}.get(proposal.get('status'),'unknown')}
    coverage = validate_coverage(proposal,provenance,matches,review.get('confirmed') is True,combined=publication_level,
                                 paper=paper)
    coverage.update(librarian_assessment=proposal,critic_assessment=review)
    return coverage


def inclusion_established(coverage):
    """True when verified, Critic-confirmed complete coverage rests only on curator-established inclusion:
    every accepted record is OPKC-curated under the paper's own DOI (identifier match, opkc_import rows)
    or a related record whose link to the paper is confirmed in studies.csv. Such a DAI needs no curator
    review; DAI inferred from unconfirmed links or cohort matches still does."""
    if not (coverage.get('status') == 'all' and coverage.get('verified') and coverage.get('critic_confirmed')
            and coverage.get('additional_data') == 'no'):
        return False
    records = {m.get('record_id'): m for m in coverage.get('kb_records') or []}
    used = [records.get(m.get('kb_record_id')) for m in coverage.get('matches') or []]
    return bool(used) and all(m is not None and ((m.get('match_type') == 'identifier' and m.get('record_origin') == 'opkc_import')
                                                 or (m.get('match_type') == 'related' and m.get('link_confirmed')))
                              for m in used)


def own_records(matches, paper):
    """KB records filed under this publication's DOI or listing it as a source: its own observations."""
    paper_doi = kb_doi(paper['meta']['doi'])
    return {rid:m for rid,m in matches.items() if m.get('match_type') in ('identifier','related')
            and (paper_doi in (m.get('doi'),m.get('source_doi'))
                 or paper_doi in {kb_doi(d) for d in kb_split(m.get('source_dois',''))})}


def excluded_coverage(state, ctx, values):
    """A scientific exclusion (NA/MO) still gets a KB check when the KB holds records filed under, or
    listing, this publication: if they cover its observations the paper is DAI, which outranks the
    exclusion (an exclusion can rest on a misread; the KB holding its data is the stronger fact)."""
    from .steps import _paper, _done
    excluded = {'origin':'not_applicable','sources':[],'additional_data':'unknown','additions_evidence':[],'issues':[]}
    if not kb_enabled(ctx):
        return {'data_provenance':excluded,'data_coverage':creation_coverage(),
                **_done('resolve_provenance','scientific exclusion; no DAI assessment')}
    paper = _paper(state['paper_id'],ctx)
    kb = ToolBox(paper,'librarian',f"provenance-x-{state['replans']}-{len(state['tool_log'])}",backend=getattr(ctx,'tool_backend',None))
    current = kb.call('kb_lookup',{'query':paper['meta']['doi']})
    result = current['result']
    signature = hashlib.sha256(json.dumps({'excluded':True,'values':{k:values.get(k) for k in ('in_domain','empirical','granularity')},
        'snapshot':result.get('snapshot_sha256')},sort_keys=True).encode()).hexdigest()
    previous = state.get('data_provenance',{})
    if previous.get('basis_hash')==signature:
        return {'tool_log':kb.calls, **_done('resolve_provenance','reuse KB check of the excluded paper for an unchanged basis')}
    own = own_records({m['record_id']:m for m in result.get('matches',[])}, paper) if result.get('status')=='available' else {}
    publication = publication_provenance({'origin_evidence':[],'additions_evidence':[]},paper,state,own) if own else None
    if publication is None:
        return {'data_provenance':{**excluded,'basis_hash':signature},'data_coverage':{**UNKNOWN,'mode':'snapshot','issues':[]},
                'tool_log':kb.calls, **_done('resolve_provenance','scientific exclusion; no own KB records, no DAI assessment')}
    coverage = assess_coverage(publication,own,paper,ctx,state,publication_level=True)
    coverage.update(basis='publication_doi_excluded',mode='snapshot',snapshot_sha256=result.get('snapshot_sha256'),
                    lookup_tool_call_ids=[c['id'] for c in kb.calls],kb_records=list(own.values()))
    return {'data_provenance':{**excluded,'basis_hash':signature},'data_coverage':coverage,'tool_log':kb.calls,
            **_done('resolve_provenance',f"scientific exclusion with own KB records; KB coverage={coverage['status']}")}


def resolve_provenance(state, ctx):
    from .steps import _paper, _done
    values = {k:v['value'] for k,v in state['facts'].items()}
    if assess_eligibility(values)['status']=='ineligible':
        return excluded_coverage(state, ctx, values)
    paper = _paper(state['paper_id'],ctx)
    kb = ToolBox(paper,'librarian',f"provenance-{state['replans']}-{len(state['tool_log'])}",backend=getattr(ctx,'tool_backend',None))
    current = kb.call('kb_lookup',{'query':paper['meta']['doi']}) if kb_enabled(ctx) else {'result':{'status':'skipped'}}
    signature = hashlib.sha256(json.dumps({'values':{k:values.get(k) for k in ('in_domain','empirical','granularity','kb_relation')},'snapshot':current['result'].get('snapshot_sha256'),'kb_enabled':kb_enabled(ctx),
        'sources':[c['id'] for c in state['tool_log'] if c['tool']=='verify_data_access']},sort_keys=True).encode()).hexdigest()
    previous = state.get('data_provenance',{})
    if previous.get('basis_hash')==signature:
        return {'tool_log':kb.calls, **_done('resolve_provenance','reuse source/coverage assessment for unchanged evidence and KB snapshot')}
    prior_calls = [c for c in state['tool_log'] if c['tool']=='kb_lookup'
                        and c['result'].get('snapshot_sha256') == current['result'].get('snapshot_sha256')
                        and c['result'].get('matches')]
    prior_candidates = [c['result'] for c in prior_calls]
    needs_trace = bool(prior_candidates) or values.get('empirical')!='new_data' or (kb_enabled(ctx) and current['result'].get('record_count')!=0 and values.get('kb_relation') not in (None,'new')) or current['result'].get('matches')
    reader = ToolBox(paper,'reader',f"provenance-{state['replans']}-{len(state['tool_log'])}")
    if needs_trace:
        context = reader.call('read_data_provenance_context',{})
        ids = [c['id'] for c in state['tool_log'] if c['tool']=='verify_data_access' and c['result'].get('status') in {'verified','source_verified'}]
        previews = []
        for call in state['tool_log']:
            if call['id'] not in ids:continue
            result = call['result'];head = result.get('preview',[])
            if isinstance(head,list) and head:
                columns = list(map(str,head[0]));indices = [columns.index(str(v)) for v in result.get('columns',{}).values() if str(v) in columns]
                head = [[str(row[i])[:100] for i in indices if i<len(row)] for row in head[:3]]
            elif isinstance(head,str):head = head[:600]
            previews.append({'id':call['id'], 'location':{k:v for k,v in result.get('location',{}).items() if k in {'url','file','sheet'}},
                             'columns':result.get('columns',{}), 'preview':head})
            if len(previews)==6:break
        choices,candidates = provenance_choices(paper,context,state['tool_log'])
        try:
            out = ctx.llm.complete('reader.provenance',paper['id'],
                'Trace the origins of the specific empirical observations relevant to screening. Reuse is not ineligibility. '
                'Identify source-study DOIs/dataset accessions with exact evidence connecting them to these observations, '
                'not merely unrelated bibliography citations. Separate reused observations from new patients, measurements '
                'or follow-up. State whether additional observations exist only with an exact supporting quote. '
                'A secondary analysis is not necessarily modeling-only. No reference labels or guessed identifiers. '
                'source_call_ids must bind each source to actual verified artifact calls where available; use [] otherwise. '
                'Select evidence IDs and source keys supplied by the harness; never generate quotations or tool IDs. '
                'Current-study primary observations use source_key=current. A reference to an earlier cohort or '
                'assay is not proof these observations are reused. Do not invent evidence of no additions. '
                'Unknown origins remain unresolved. At most four sources.',
                json.dumps({'context':context, 'reader_fact':state['facts'].get('empirical'),
                            'verified_sources':previews,'evidence_choices':choices,'source_candidates':candidates, 'omitted_verified_calls':max(0,len(ids)-len(previews))},ensure_ascii=False),
                _source_schema(ids,choices,candidates),tier=state['tier'])
            provenance = validate_sources(expand_trace(out,choices,candidates),paper,state['tool_log']+reader.calls)
            review_schema = {'type':'object','properties':{
                'origin_confirmed':{'type':'boolean'},'additional_data_confirmed':{'type':'boolean'},
                'confirmed_source_ids':{'type':'array','items':{'enum':[s['source_id'] for s in provenance['sources']] or ['__none__']}},
                'reason':{'type':'string','maxLength':400}},
                'required':['origin_confirmed','additional_data_confirmed','confirmed_source_ids','reason'],'additionalProperties':False}
            review = ctx.llm.complete('critic.provenance',paper['id'],
                'Independently verify the meaning of the selected evidence for these exact observations. '
                'The current publication can be their original source. Resolve disagreements with the Reader fact using '
                'the supplied context, not by assuming the Reader or trace is right. An assay-development or enrolment '
                'sentence alone cannot prove no additional observations. Unrelated references and a matching DOI alone '
                'do not prove a source relationship. Confirm each source only when its observation scope, contribution '
                'and artifact binding are supported. Return only the supplied source IDs; explain uncertainty.',
                json.dumps({'trace':provenance,'context':context,'reader_fact':state['facts'].get('empirical'),
                            'verified_sources':previews}),review_schema,tier=state['tier'])
            provenance['semantic_review']=review
            if not review['origin_confirmed']:
                provenance['origin']='unknown';provenance['issues'].append('origin_not_confirmed')
            if provenance['additional_data']!='unknown' and not review['additional_data_confirmed']:
                provenance['additional_data']='unknown';provenance['issues'].append('additions_claim_not_confirmed')
            accepted=[]
            for source in provenance['sources']:
                if source['source_id'] in review['confirmed_source_ids']:accepted.append(source)
                else:
                    provenance['rejected_candidates'].append({'candidate':source,'reasons':['source_relationship_not_confirmed']})
                    provenance['issues'].append('source_relationship_not_confirmed')
            provenance['sources']=accepted
        except LLMBackendError:
            raise
        except LLMError as exc:
            provenance = {'origin':'unknown','sources':[],'additional_data':'unknown','additions_evidence':[],
                          'issues':['provenance_response_invalid'],'response_error':str(exc)}

    else:
        evidence = state['facts'].get('empirical',{}).get('evidence',[])
        provenance = {'origin':'primary','additional_data':'yes','additions_evidence':evidence,'issues':[],
            'sources':[{'source_id':'source-0','source_doi':paper['meta']['doi'],'dataset_id':'','cohort':'',
                        'scope':'Current-study empirical observations','contribution':'original',
                        'source_call_ids':[c['id'] for c in state['tool_log'] if c['tool']=='verify_data_access' and c['result'].get('status') in {'verified','source_verified'}],
                        'evidence':evidence}]}
    provenance['basis_hash'] = signature
    # Rejected candidate sources are looked up too: an unconfirmed origin may still be a KB study, and a
    # no-match can only be asserted once every identifier the trace proposed has been checked.
    candidates = provenance['sources'] + [r.get('candidate') or {} for r in provenance.get('rejected_candidates') or []]
    queries = list(dict.fromkeys(identifier for s in candidates for identifier in
                                (s.get('source_doi'),s.get('dataset_id'),s.get('cohort')) if identifier and identifier!=paper['meta']['doi']))
    if kb_enabled(ctx):
        for query in queries[:12]:kb.call('kb_lookup',{'query':query})
        # A cohort the KB already holds (e.g. 'NBA', 'ATACCC') named anywhere in the paper is a candidate
        # even when no DOI links them: an earlier/later paper on the same participants.
        index = getattr(getattr(getattr(ctx,'tool_backend',None),'tools',None),'kb_index',None)
        for name in [n for n in cohort_mentions(index, paper.get('text') or '') if n not in queries][:6]:
            kb.call('kb_lookup',{'query':name})
    results = [c['result'] for c in kb.calls]
    snapshots = {r.get('snapshot_sha256') for r in results}
    available = all(r.get('status')=='available' and not r.get('truncated') for r in results) and len(snapshots)==1 and all(isinstance(h,str) and re.fullmatch(r'[a-f0-9]{64}',h) for h in snapshots)
    matches = {}
    for m in (m for result in results+prior_candidates for m in result.get('matches',[])):
        # One record can be found by several lookups (its DOI, then a cohort name): keep the strongest.
        kept = matches.get(m['record_id'])
        if kept is None or MATCH_STRENGTH.get(m.get('match_type'),9) < MATCH_STRENGTH.get(kept.get('match_type'),9):
            matches[m['record_id']] = {**m, 'link_confirmed': bool(m.get('link_confirmed') or (kept or {}).get('link_confirmed'))}
        elif m.get('link_confirmed'):
            kept['link_confirmed'] = True
    coverage = {**UNKNOWN,'additional_data':provenance['additional_data']}
    if not kb_enabled(ctx):
        coverage = creation_coverage()
    elif available and current['result'].get('record_count')==0:
        coverage.update(status='none',verified=True,basis='empty_snapshot',issues=[])
    elif not available:
        coverage['issues'] = ['Target KB unavailable, truncated, or changed snapshot; no-match cannot be asserted.']
    else:
        # Records filed under this publication's DOI, or listing it as a source, hold this publication's
        # observations as curated into the KB: compare the publication as a whole with them, whether or
        # not every upstream origin was traced (a reused source's DOI is often never printed).
        own = own_records(matches, paper)
        publication = (publication_provenance(provenance,paper,state,own)
                       if own and 'provenance_response_invalid' not in provenance['issues'] else None)
        if publication is not None:
            coverage = assess_coverage(publication,own,paper,ctx,state,publication_level=True)
            coverage.update(basis='publication_doi',provenance_issues=list(provenance['issues']))
        elif not matches and 'provenance_response_invalid' not in provenance['issues']:
            # Nothing in the KB for the paper's DOI, its cohort names, or any proposed source identifier
            # (accepted or rejected): an unresolved origin cannot point at KB data, so there is no overlap.
            coverage.update(status='none',verified=True,issues=[],critic_confirmed=False,
                            basis='no_kb_match',provenance_issues=list(provenance['issues']))
        elif not provenance['sources'] or provenance['issues'] or provenance['origin']=='unknown':
            coverage['issues'] = ['Relevant source-data origins are not fully established.'] + provenance['issues']
        else:
            coverage = assess_coverage(provenance,matches,paper,ctx,state)
    if kb_enabled(ctx):coverage['mode']='snapshot'
    coverage.update(snapshot_sha256=next(iter(snapshots)) if available else None,
                    lookup_tool_call_ids=list(dict.fromkeys(c['id'] for c in kb.calls+prior_calls)),kb_records=list(matches.values()))
    return {'data_provenance':provenance,'data_coverage':coverage,'tool_log':reader.calls+kb.calls,
            **_done('resolve_provenance',f"{len(provenance['sources'])} source origins; KB coverage={coverage['status']}")}


def remaining_access(access, provenance, coverage):
    """Partial overlap only hands off sources bound to the uncovered observations."""
    if coverage.get('status')!='partial' or access['access']!='public':return access
    included = {m['source_id'] for m in coverage['matches'] if m['coverage']=='all'}
    remaining = [s for s in provenance['sources'] if s['source_id'] not in included]
    calls = {cid for s in remaining for cid in s.get('source_call_ids',[])}
    sources = [{**s,'observation_scope':[{'source_id':p['source_id'],'scope':p.get('scope',''),
                'evidence':p.get('evidence',[])} for p in remaining if s.get('evidence_tool_call_id') in p.get('source_call_ids',[])]}
               for s in access['sources'] if s.get('evidence_tool_call_id') in calls]
    issues = list(access['issues'])
    if not sources:issues.append('Additional observations after partial KB overlap lack a verified source binding.')
    return {**access,'sources':sources,'issues':issues,'status':access['status'] if sources else 'unverified'}
