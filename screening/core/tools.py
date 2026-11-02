"""Read-only tools for the evidence agents (spec: "Tools").

Every call is logged with an id like "locator-0-2" (agent, attempt, n) so a
fact can cite a tool result as evidence and the Verifier can check that the
call really happened. Ids are per agent, so parallel runs stay deterministic.

The demo reads fixtures/repos.json offline. Production uses the scoped retrieval
backend to acquire and preview real files. verify_data_access checks those
previews or a named source in the validated paper.
"""
import csv
import io
import json
import re

from .paper import FIXTURES, normalize

URL_RE = re.compile(r"https?://[^\s)>\]]+")

# Which tools each role may call (AutoCodeRover-style section-aware search for the Reader).
ROLE_TOOLS = {
    "reader": ["list_sections", "read_section", "search_paper", "read_required_context"],
    "locator": ["read_section", "find_data_links", "list_repo_files", "peek_table", "verify_data_access", "list_data_sources"],
    "librarian": ["kb_lookup"],
}


class ToolBox:
    def __init__(self, paper, agent, attempt, fixtures=FIXTURES, backend=None):
        self.paper, self.agent, self.attempt = paper, agent, attempt
        self.fixtures = fixtures
        self.backend = backend
        self.calls = []  # new tool_log entries made through this box

    # ------------------------------------------------------------ dispatch
    def call(self, name, args):
        args = args or {}
        fn = getattr(self, f"_t_{name}", None)
        if fn is None or name not in ROLE_TOOLS.get(self.agent, []):
            result = {"error": f"tool '{name}' not available to {self.agent}"}
        else:
            try:
                result = fn(**args)
            except TypeError as e:
                result = {"error": f"bad arguments: {e}"}
        entry = {
            "id": f"{self.agent}-{self.attempt}-{len(self.calls) + 1}",
            "agent": self.agent, "tool": name, "args": args, "result": result,
        }
        self.calls.append(entry)
        return entry

    # ------------------------------------------------------------ paper tools
    def _t_list_sections(self):
        return list(self.paper["sections"].keys())

    def _t_read_section(self, name):
        for k, v in self.paper["sections"].items():
            if normalize(k) == normalize(name):
                return v[:3000]
        return {"error": f"no section '{name}'", "sections": list(self.paper["sections"])}

    def _t_read_required_context(self, fields=None, offset=0):
        patterns = {
            'Pathogen': r'(?i)SARS.CoV.2|influenza|dengue|RSV|virus',
            'TimeDays': r'(?i)onset|inoculat|exposure|enrol|enroll|first positive|day 0',
            'Biomarker': r'(?i)viral load|viral RNA|pathogen load|IgG|IFN|biomarker',
            'BiomarkerQuantity': r'(?i)viral load|viral RNA|copies|Ct values|titer|titre',
            'Units': r'(?i)copies.{0,15}m[lL]|log10|Ct values|PFU|TCID',
            'AssayType': r'(?i)RT.{0,3}q?PCR|culture|plaque assay',
            'IndivID': r'(?i)participant|patient|individual|ear tag|study ID|animal',
            'IndivSpecies': r'(?i)human|patient|participant|ferret|cows?|cattle|macaque|mosquito|animal',
        }
        snippets = {}
        offset = max(0, min(int(offset), 16))
        for field, pattern in patterns.items():
            hits = []
            for section, body in self.paper['sections'].items():
                if section.lower() in {'references', 'title'}:
                    continue
                for match in re.finditer(pattern, body):
                    hits.append({'section': section, 'quote': body[max(0, match.start()-80):match.end()+140]})
                    if len(hits) >= offset + 12:
                        break
            if fields and field in fields:
                focused = sorted(hits, key=lambda h: not re.search(r'(?i)method|assay|supplement|data|measurement', h['section']))[:2]
                hits = focused + [h for h in hits[offset:offset+4] if h not in focused]
            snippets[field] = hits[:4]
        return {'paper': {k: self.paper['meta'][k] for k in ('doi', 'title')}, 'snippets': snippets}

    def _t_search_paper(self, query):
        words = [w for w in normalize(query).split() if len(w) > 2]
        hits = []
        for sec, body in self.paper["sections"].items():
            for sent in re.split(r"(?<=[.!?])\s+", body):
                if words and all(w in normalize(sent) for w in words):
                    hits.append({"section": sec, "sentence": sent.strip()})
        return hits[:8] or {"error": "no match; try fewer or different words"}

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
                    if file.lower().endswith(('.csv', '.tsv', '.xlsx', '.pdf', '.docx')):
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

    # ------------------------------------------------------------ KB tools
    def _t_kb_lookup(self, query):
        if self.backend is not None:
            return self.backend.kb_lookup(query)
        q = normalize(query)
        rows = list(csv.DictReader((self.fixtures / "kb_index.csv").open()))
        hits = []
        for r in rows:
            fields = [r["doi"], r["title"], r["cohort"]]
            if any(f and (normalize(f) in q or q in normalize(f)) for f in fields):
                hits.append(r)
        return {"matches": hits}


def valid_tool_ref(ref_id, tool_log):
    """A tool citation is valid if the call exists and did not error."""
    for e in tool_log:
        if e["id"] == ref_id:
            res = e["result"]
            return not (isinstance(res, dict) and "error" in res)
    return False
