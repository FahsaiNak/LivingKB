"""Bounded exact excerpts and schema-governed vocabulary; never fabricated quotes."""
import re
from functools import lru_cache

from agent.columns import load_schema
from agent import settings
from agents.common.interpretation import contextual_only, contradictions, exact


def _text(value):
    return value.casefold().translate(str.maketrans({'–': '-', '−': '-', '‑': '-'}))


def _pattern(term):
    return r'(?<!\w)' + ''.join('[-–−‑]' if c in '-–−‑' else re.escape(c) for c in term) + r'(?!\w)'


@lru_cache(maxsize=8)
def _aliases(path,mtime,size):
    return load_schema()['ingestion_policy'].get('semantic_aliases',{})


def aliases():
    path=settings.schema_path();stat=path.stat()
    return _aliases(str(path.resolve()),stat.st_mtime_ns,stat.st_size)


def supporting_term(field, value, quote):
    values = aliases().get(field,{})
    for term in [value, *values.get(value, [])]:
        match = re.search(_pattern(term), quote, re.I)
        if match:
            return quote[match.start():match.end()]
    return None


def canonical_value(field, value):
    values = aliases().get(field,{})
    for canonical, terms in values.items():
        if _text(value) in {_text(t) for t in [canonical, *terms]}:
            return canonical
    return value


def semantic_options(paper, source=None, review=None):
    """Candidate normalizations backed by exact text, not inferred table values."""
    options = {}
    for field, values in aliases().items():
        for canonical, terms in values.items():
            matches = sorted([m for term in [canonical, *terms]
                              for m in list(re.finditer(_pattern(term), paper, re.I))[:12]],key=lambda m:m.start())
            for match in matches:
                start, end = max(0,match.start()-80), min(len(paper),match.end()+180)
                quote=paper[start:end]
                if contextual_only(quote) or contradictions((source or {}).get('columns') or {},{field:canonical},{field:quote},'',''):
                    continue
                options.setdefault(field, []).append({'value':canonical,'quote':quote})
                break
    # Preserve screening's per-measurement interpretation instead of throwing it
    # away and selecting a global paper dictionary match again.
    review=review or {}
    for field,key in [('Units','units'),('AssayType','assay')]:
        r,c=review.get('reader') or {},review.get('critic') or {}
        value=canonical_value(field,r.get(key,''))
        if not value or value.lower()!=canonical_value(field,c.get(key,'')).lower():continue
        for proof in (r.get('evidence') or {}).get(key,[]):
            quote=proof.get('quote','')
            if exact(quote,paper) and supporting_term(field,value,quote) and not contextual_only(quote) and not contradictions((source or {}).get('columns') or {},{field:value},{field:quote},'',''):
                options[field]=[{'value':value,'quote':quote}]
                break
    context=(source or {}).get('extraction_context') or review.get('extraction_context') or {}
    for field,binding in context.get('bindings',{}).items():
        if binding.get('value') and binding.get('scope') in {'selected_source','current_cohort'} and exact(binding.get('quote',''),paper) and not contextual_only(binding['quote']):
            options[field]=[{'value':canonical_value(field,binding['value']),'quote':binding['quote']}]
    return options


def time_options(paper, columns=None):
    """Expose original time-axis text; no inferred or rewritten reference events."""
    column=(columns or {}).get('time','')
    declared=re.fullmatch(r'(?i)(days?|hours?|weeks?|minutes?|seconds?)[_ ](?:since|post|after|relative_to)[_ ](.+)',column)
    if declared:
        return [{'time_unit':declared[1].lower().rstrip('s')+'s','time_anchor':declared[2].replace('_',' '),
                 'time_quote':column,'time_quote_source':'table_header','time_evidence_index':0}]
    pattern = r'(?i)(?<![a-z])(days?|hours?|weeks?|minutes?|seconds?)\s+(since|after|from|relative to)\s+([^\n.]{4,100})'
    options = []
    for match in re.finditer(pattern, paper):
        # Stop at converted figure labels, numeric ticks or a new capitalized label.
        event = re.split(r'\d|(?<=[a-z])(?=[A-Z])', match.group(3))[0].strip()
        event = re.sub(r'\s+values?[a-z]?$', '', event).strip()
        if len(event) < 4:
            continue
        options.append({'time_unit': match.group(1).lower().rstrip('s')+'s',
                        'time_anchor': event, 'time_quote': match.group(0),
                        'time_evidence_index': len(options)})
        if len(options) == 8:
            break
    observed_axes = [o for o in options if re.search(r'(?i)\bsince\b', o['time_quote'])
                     and not re.search(r'(?i)predict|model|estimate', o['time_quote'])]
    selected = observed_axes or options
    return [{**o, 'time_evidence_index': i} for i, o in enumerate(selected)]


def identifier_options(paper):
    options = []
    for match in re.finditer(r'(?i)asterisks?[^\n]{0,160}', paper):
        quote = paper[max(0,match.start()-50):min(len(paper),match.end()+100)]
        if re.search(r'(?i)participant ID|individual identifier|individual ID', quote):
            options.append({'identifier_cleanup': 'strip_asterisk_annotation', 'identifier_quote': quote})
    return options[:3]


def source_view(paper, limit=8000):
    """Rank exact source windows, retaining their locations and bounded size.

    Full source bytes remain available for validation and search_paper. Character
    bounds are a conservative budget, not a claim about actual model token usage.
    """
    if len(paper) <= limit:
        return paper
    patterns = [r'(?i)(?:we|our study) (?:enrolled|enroled|recruited|sampled|retrieved|pooled)[^.\n]{0,180}',
                r'(?i)converted[^.\n]{0,140}cop(?:y|ies)',r'(?i)(?:milk|nose and throat|plasma|serum|dairy cattle)[^.\n]{0,120}',
                r'(?i)time relative to[^.\n]{0,180}', r'(?i)days since[^.\n]{0,160}',
                r'(?i)saliva.{0,30}(?:RT.qPCR|Ct)', r'(?i)(?:RT.qPCR|Ct).{0,30}saliva',
                r'(?i)nasal swab RT.qPCR', r'(?i)asterisks?[^.\n]{0,180}',
                r'(?i)Ct values|CN values|cycle threshold|TaqPath|Alinity|Sofia',
                r'(?i)humans|participants|viral genome loads|antigen',
                r'(?i)days|hours|weeks|infection']
    selected, spans, used = [], [], 0
    for pattern in patterns:
        for match in list(re.finditer(pattern, paper))[:8]:
            start, end = max(0, match.start()-180), min(len(paper), match.end()+300)
            if any(start < b and end > a for a,b in spans):
                continue
            excerpt = f'[source characters {start}:{end}]\n' + paper[start:end]
            if used + len(excerpt) + 2 > limit:
                continue
            selected.append((start, excerpt));spans.append((start,end));used += len(excerpt)+2
    if not selected:
        return paper[:limit]
    return '\n\n'.join(x[1] for x in sorted(selected))
