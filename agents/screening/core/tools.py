"""Read-only tools for the evidence agents (spec: "Tools").

Every call is logged with an id like "locator-0-2" (agent, attempt, n) so a
fact can cite a tool result as evidence and the Verifier can check that the
call really happened. Ids are per agent, so parallel runs stay deterministic.

The demo reads fixtures/repos.json offline. Production uses the scoped retrieval
backend to acquire and preview real files. verify_data_access checks those
previews or a named source in the validated paper.
"""
import csv
import inspect
import io
import json
import re
from pathlib import Path

from .paper import normalize, offline_fixtures
from .vocabulary import VOCABULARY

URL_RE = re.compile(r"https?://[^\s)>\]]+")

# Which tools each role may call (AutoCodeRover-style section-aware search for the Reader).
ROLE_TOOLS = {
    "reader": ["list_sections", "read_section", "search_paper", "read_required_context", "read_data_provenance_context", "schema_vocabulary"],
    "locator": ["read_section", "find_data_links", "list_repo_files", "peek_table", "verify_data_access", "inspect_figure", "list_data_sources", "schema_vocabulary"],
    "librarian": ["kb_lookup", "schema_vocabulary"],
}


def missing_required(fn, args):
    """Required parameter names of bound method `fn` that are absent from `args`.

    Mirrors the signature introspection `_react` (steps.py ~line 150) uses to
    advertise argument names. A parameter is required when it has no default and
    is positional (`self` is already dropped because `fn` is bound; `*args`,
    `**kwargs`, and keyword-only/defaulted params are never required).
    """
    required = [p.name for p in inspect.signature(fn).parameters.values()
                if p.default is inspect.Parameter.empty
                and p.kind in (p.POSITIONAL_OR_KEYWORD, p.POSITIONAL_ONLY)]
    return [name for name in required if name not in args]


# Where an abstract starts inside the Title section of papers whose abstract has no heading.
ABSTRACT_START = re.compile(r'(?im)^[#*_>\s]*(abstract|summary|background)\b[\s*_.:]*')


def _name_words(name):
    """Section-name words without a plural 's' ('Conclusions' ~ 'conclusion')."""
    return {w[:-1] if len(w) > 3 and w.endswith('s') else w for w in normalize(name).split()}


def _resolve_section(sections, name):
    """Body of the section an agent most likely meant by a name the paper does not use, or None.

    'Abstract' resolves to the abstract inside the Title section when the paper has no abstract
    heading; otherwise a name resolves to the one section whose name contains all its words
    ('METHODS' -> 'MATERIALS AND METHODS', 'Conclusion' -> 'CONCLUSIONS'). Ambiguous or unknown
    names stay unresolved, so the caller reports the section list."""
    wanted = _name_words(name)
    if not wanted:
        return None
    if wanted == {'abstract'} and 'Title' in sections:
        title = sections['Title']
        match = ABSTRACT_START.search(title)
        return title[match.start():].lstrip() if match else title
    candidates = [k for k in sections if wanted <= _name_words(k)]
    return sections[candidates[0]] if len(candidates) == 1 else None


class ToolBox:
    def __init__(self, paper, agent, attempt, fixtures=None, backend=None, ctx=None, tier='small'):
        self.paper, self.agent, self.attempt = paper, agent, attempt
        self._fixtures = fixtures
        self.backend = backend
        self.ctx, self.tier = ctx, tier  # ctx gives figure inspection its vision model
        self.calls = []  # new tool_log entries made through this box

    @property
    def fixtures(self):
        return Path(self._fixtures) if self._fixtures is not None else offline_fixtures()

    # ------------------------------------------------------------ dispatch
    def call(self, name, args):
        args = args or {}
        fn = getattr(self, f"_t_{name}", None)
        if fn is None or name not in ROLE_TOOLS.get(self.agent, []):
            result = {"error": f"tool '{name}' not available to {self.agent}"}
        else:
            # The librarian decides kb_relation by looking up the paper DOI, but
            # gpt-4o-mini keeps emitting kb_lookup with an empty query and never
            # copies the DOI into args. The DOI is already in self.paper, so when
            # the librarian's kb_lookup query is missing/blank, default it to the
            # paper DOI (exactly what the provenance path supplies) before we
            # dispatch. Scoped to librarian + kb_lookup + empty query so every
            # other tool/role keeps the nudge-on-error behavior, and a missing or
            # blank DOI is left untouched so it still falls through to the nudge.
            if self.agent == "librarian" and name == "kb_lookup" and not str((args.get("query") or "")).strip():
                doi = (self.paper.get("meta") or {}).get("doi")
                if str(doi or "").strip():
                    args = {**args, "query": doi}
            try:
                result = fn(**args)
            except TypeError as e:
                # Nudge-on-error, like the structured-output recovery in llm.py:
                # when a required argument is missing, tell the model (in the
                # tool's own vocabulary) what to supply and to retry. Other
                # TypeErrors are not missing-argument cases and surface as before.
                missing = missing_required(fn, args)
                if missing:
                    names = ", ".join(f"`{m}`" for m in missing)
                    result = {"error": f"{name} requires {names}: retry the {name} call "
                                       f"supplying a value for {names}."}
                else:
                    result = {"error": f"bad arguments: {e}"}
        entry = {
            "id": f"{self.agent}-{self.attempt}-{len(self.calls) + 1}",
            "agent": self.agent, "tool": name, "args": args, "result": result,
        }
        self.calls.append(entry)
        return entry

    # ------------------------------------------------------------ paper tools
    def _t_schema_vocabulary(self, fields=None):
        return {'version': VOCABULARY['version'], 'guidance_only': True,
                'fields': {k:v for k,v in VOCABULARY['fields'].items() if not fields or k in fields}}

    def _t_read_data_provenance_context(self):
        sections = {k:v[:2000] for k,v in self.paper['sections'].items()
                    if re.search(r'(?i)method|data|acknowledg|result',k)}
        if not sections:sections = {k:v[:8000] for k,v in self.paper['sections'].items()}
        passages = []
        for name, body in sorted(self.paper['sections'].items(), key=lambda item:not re.search(r'(?i)method|population|data',item[0])):
            if re.search(r'(?i)reference|bibliograph', name):continue
            for match in re.finditer(r'(?i)(?:we used|we reused|obtained|published|previous|prospective|additional|no new).{0,70}(?:data|study|studies|cohort|participant|measurement)',body):
                quote = body[max(0,match.start()-100):match.end()+900]
                if quote not in passages:passages.append(quote)
                if len(passages)>=4:break
            if len(passages)>=4:break
        references = '\n\n'.join(v for k,v in self.paper['sections'].items() if re.search(r'(?i)reference|bibliograph',k))
        cited = ' '.join(passages)
        authors = re.findall(r'([A-Z][A-Za-z-]+)\s+et\s+al[.,\s_*]*(\d{4})',cited)
        groups = re.findall(r'[\[(]([\d, \u2013-]+)[\])]|(?<=\.)(\d{1,3})\b',cited)
        numbers = {n for group in groups for text in group for n in re.findall(r'\d+',text)}
        numbers.update(x.translate(str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹','0123456789')) for x in re.findall(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+',cited))
        selected = [entry[:1200] for entry in re.split(r'\n\s*\n|\n(?=\s*(?:\[\d+\]|\d+[.)])\s)',references)
                    if any(author in entry and year in entry for author,year in authors)
                    or any(re.match(r'^[\s*_-]*\[?'+number+r'[.)\]\s]',entry) for number in numbers)][:6]
        dois = []
        for doi in re.findall(r'10\.\d{4,9}/[^\s<>\]"]+',self.paper['text']):
            doi=doi.rstrip('.,;:*')
            while doi.endswith(')') and doi.count(')')>doi.count('('):doi=doi[:-1]
            if doi not in dois:dois.append(doi)
        return {'paper':{k:self.paper['meta'][k] for k in ('doi','title')},
                'sections':dict(list(sections.items())[:4]), 'source_passages':passages,
                'source_references':selected,
                'candidate_dois':dois[:20]}

    def _t_list_sections(self):
        return list(self.paper["sections"].keys())

    def _t_read_section(self, name):
        sections = self.paper["sections"]
        for k, v in sections.items():
            if normalize(k) == normalize(name):
                return v[:3000]
        # Agents ask for the conventional names first ('Abstract', 'METHODS'); resolve those to the
        # paper's own section instead of failing (the most common tool error in the v8 audit).
        body = _resolve_section(sections, name)
        if body is not None:
            return body[:3000]
        return {"error": f"no section '{name}'; use one of the listed section names exactly. Tables and "
                         "figures are inside sections, not sections of their own.",
                "sections": list(sections)}

    def _t_read_required_context(self, fields=None, offset=0):
        """Ranked evidence candidates per required field (see core/field_search.py).

        Retries pass an offset so targeted (missing) fields move on to the next-ranked sentences."""
        from .field_search import RULES, search
        offset = max(0, min(int(offset), 16))
        # Callers step by 4 per retry; ranked lists step by 2 so the best candidates stay in view.
        snippets = search(self.paper, fields, offset // 2)
        for field, spec in VOCABULARY['fields'].items():
            if field in RULES or field in snippets:
                continue
            hits = []   # fields without ranking rules keep the vocabulary keyword search
            for section, body in self.paper['sections'].items():
                if section.lower() in {'references', 'title'}:
                    continue
                for match in re.finditer(spec['context_pattern'], body):
                    hits.append({'section': section, 'quote': body[max(0, match.start()-80):match.end()+140]})
                    if len(hits) >= offset + 4:
                        break
            snippets[field] = hits[offset:offset + 4] or hits[:4]
        return {'paper': {k: self.paper['meta'][k] for k in ('doi', 'title')}, 'snippets': snippets}

    def _t_search_paper(self, query):
        words = list(dict.fromkeys(w for w in normalize(query).split() if len(w) > 2))
        hits, partial = [], []
        for sec, body in self.paper["sections"].items():
            for sent in re.split(r"(?<=[.!?])\s+", body):
                text = normalize(sent)
                found = sum(w in text for w in words)
                if words and found == len(words):
                    hits.append({"section": sec, "sentence": sent.strip()})
                elif found >= max(2, (len(words) + 1) // 2):
                    partial.append((-found, len(partial), {"section": sec, "sentence": sent.strip()}))
        if hits:
            return hits[:8]
        # Queries are often field names or task phrases ('IndivID TimeDays Biomarker') that no
        # sentence contains in full: fall back to the sentences sharing the most query words.
        if partial:
            return {"note": "no sentence contains every word; these share the most words with the query. "
                            "Search with words the paper itself would use.",
                    "partial_matches": [item for _, _, item in sorted(partial, key=lambda x: x[:2])[:8]]}
        return {"error": "no match; search with words the paper itself would use (e.g. 'serial samples', "
                         "'viral load', 'days after'), not field names, and fewer of them"}

    def _t_find_data_links(self):
        out = []
        for sec, body in self.paper["sections"].items():
            for url in URL_RE.findall(body):
                out.append({"section": sec, "url": url.rstrip(".,")})
        for url in self.paper.get('meta', {}).get('supplement_urls', []):
            if not any(item['url'] == url for item in out):
                out.append({'section': 'Supplementary material', 'url': url})
        da = '\n\n'.join(v for k, v in self.paper['sections'].items()
                         if 'availability' in k.lower() or 'data sharing' in k.lower()) or None
        return {"links": out, "data_availability_statement": da}

    # ------------------------------------------------------------ repo tools (offline fixture)
    def _repos(self):
        return json.loads((self.fixtures / "repos.json").read_text())

    def _t_list_data_sources(self):
        from .inspection import paper_sources
        if self.backend is not None:
            result = self.backend.data_sources()
        else:
            repos = self._repos()
            sources = []
            for url in dict.fromkeys(u.rstrip('.,/') for u in URL_RE.findall(self.paper['text'])):
                for file in repos.get(url, {}).get('files', []):
                    if file.lower().endswith(('.csv', '.tsv', '.xlsx', '.rds', '.pdf', '.docx')):
                        sources.append({'url': url, 'file': file, 'format': '.' + file.rsplit('.', 1)[-1].lower()})
            result = {'status': 'complete', 'sources': sources, 'source_errors': []}
        result = {**result, 'sources': [{**source, 'source_id': f'file-{i}'}
                                      for i, source in enumerate(result.get('sources', []))]}
        result['sources'] += paper_sources(self.paper)
        return result

    def _t_list_repo_files(self, url):
        if self.backend is not None:
            return self.backend.list_repo_files(url)
        repo = self._repos().get(url.rstrip("/"))
        return {"files": repo["files"]} if repo else {"error": "repository not found or not reachable"}

    def _t_peek_table(self, url, file, sheet=None, row_offset=0):
        if self.backend is not None:
            return self.backend.peek_table(url, file, **({"sheet": sheet} if sheet else {}), **({"row_offset": row_offset} if row_offset else {}))
        repo = self._repos().get(url.rstrip("/"))
        if not repo or file not in repo.get("tables", {}):
            return {"error": "file not found or not a table"}
        rows = list(csv.reader(io.StringIO(repo["tables"][file])))
        return {"head": rows[:1] + rows[1+row_offset:12+row_offset], "row_offset": row_offset}

    def _t_verify_data_access(self, url='', file='', section='', table='', figure='',
                              id_column='', time_column='', value_column='', relevance_quote='', sheet='', row_offset=0):
        from .data_access import inspect_source
        return inspect_source(self, url, file, section, table, figure,
                              id_column, time_column, value_column, relevance_quote, sheet, row_offset)

    def _t_inspect_figure(self, section, figure, relevance_quote=''):
        """Look at a figure image (vision model). verify_data_access runs the same check."""
        from .data_access import figure_caption
        from .figures import inspect
        if self.ctx is None:
            return {'error': 'figure inspection is not available in this run'}
        caption = figure_caption(self, section, figure)
        if caption is None:
            return {'error': 'named figure caption not found in the validated paper'}
        record = inspect(self.paper, self.ctx, figure, caption, self.tier)
        return {k: record[k] for k in ('status', 'reasons', 'answer', 'image') if k in record}

    # ------------------------------------------------------------ KB tools
    def _t_kb_lookup(self, query):
        if self.backend is not None:
            return self.backend.kb_lookup(query)
        from .kb import lookup
        return lookup(self.fixtures / 'kb_index.csv', query)


def valid_tool_ref(ref_id, tool_log):
    """A tool citation is valid if the call exists and did not error."""
    for e in tool_log:
        if e["id"] == ref_id:
            res = e["result"]
            return e["tool"] != "schema_vocabulary" and not (isinstance(res, dict) and "error" in res)
    return False
