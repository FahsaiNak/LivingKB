"""Call the reusable retrieval capability without sharing either stage's core package."""
import csv
import itertools
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from .paper import load_paper, normalize

TOOL = Path(__file__).resolve().parents[2] / 'retrieval/tool.py'


class RetrievalTools:
    def __init__(self, inbox, data_dir, cache_dir, offline=False, kb_index=None):
        self.inbox, self.data_dir, self.cache_dir = map(Path, (inbox, data_dir, cache_dir))
        self.offline, self.kb_index = offline, kb_index

    def _call(self, action, **identifiers):
        command = [sys.executable, str(TOOL), action, '--inbox', str(self.inbox.resolve()),
                   '--cache-dir', str(self.cache_dir.resolve())]
        for name, value in identifiers.items():
            command += ['--' + name.replace('_', '-'), value]
        if self.offline:
            command.append('--offline')
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=600)
            result = json.loads(completed.stdout)
            if not isinstance(result, dict):
                raise ValueError('retrieval tool response is not an object')
            if completed.returncode and not result.get('error'):
                raise ValueError('retrieval tool failed')
            return result
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return {'delivered':False, 'error':type(exc).__name__, 'message':str(exc)}

    def prepare(self, doi=None, url=None):
        inputs = {}
        if doi:
            inputs['doi'] = doi
        if url:
            inputs['url'] = url
        return self._call('prepare', **inputs)

    def for_paper(self, paper_id):
        if not re.fullmatch(r'[a-zA-Z0-9_]+', paper_id):
            raise ValueError('invalid paper ID')
        return PaperDataTools(self, paper_id)


class PaperDataTools:
    def __init__(self, tools, paper_id):
        self.tools, self.paper_id = tools, paper_id
        self.paper = load_paper(paper_id, fixtures=tools.inbox, verify=True)
        self.data_inbox = tools.data_dir / paper_id
        self.result = None

    def _call(self, action, **kwargs):
        scoped = RetrievalTools(self.data_inbox, self.tools.data_dir, self.tools.cache_dir,
                               self.tools.offline, self.tools.kb_index)
        return scoped._call(action, **kwargs)

    def acquire(self):
        if self.result is None:
            # File/byte caps apply per paper, not to all 134 papers sharing the preparation inbox.
            folder = self.data_inbox / self.paper_id
            folder.mkdir(parents=True, exist_ok=True)
            meta = {k:v for k,v in self.paper['meta'].items() if k not in ('file', 'meta')}
            (folder/'paper.md').write_bytes(self.paper['text'].encode('utf-8'))
            (folder/f'{self.paper_id}.meta.json').write_text(json.dumps(meta))
            row = {**meta, 'file':f'{self.paper_id}/paper.md', 'meta':f'{self.paper_id}/{self.paper_id}.meta.json'}
            (self.data_inbox/'papers.json').write_text(json.dumps({self.paper_id:row}))
            self.result = self._call('acquire', paper_id=self.paper_id)
        return self.result

    def data_sources(self):
        result = self.acquire()
        return {'status': result.get('status', 'failed'),
                'source_errors': result.get('source_errors', []),
                'sources': [{'url': a.get('source_url'), 'file': a['file'],
                             'sha256': a.get('sha256'), 'format': Path(a['file']).suffix.lower()}
                            for a in result.get('artifacts', []) if a.get('data_candidate', True)],
                **({'error': result['error']} if result.get('error') else {})}

    def list_repo_files(self, url):
        result = self.acquire()
        if result.get('error'):
            return {'error':result.get('message', result['error'])}
        leads = set(result.get('inspected_sources', []))
        leads.update(a['source_url'] for a in result.get('artifacts', []) if a.get('source_url'))
        leads.update(re.findall(r'https?://[^\s)>\]]+', self.paper['text']))
        leads.update(self.paper['meta'].get('supplement_urls', []))
        if url.rstrip('.,/') not in {u.rstrip('.,/') for u in leads}:
            return {'error':'source is not linked to this paper'}
        artifacts = [a for a in result.get('artifacts', []) if a.get('data_candidate', True)]
        return {'scope':'all acquired sources linked to this paper', 'status':result['status'],
                'files':[a['file'] for a in artifacts], 'source_errors':result.get('source_errors', []),
                'provenance':[{'file':a['file'], 'source_url':a.get('source_url')} for a in artifacts]}

    def peek_table(self, url, file, sheet=None, row_offset=0):
        if not isinstance(row_offset, int) or not 0 <= row_offset <= 500:
            return {"error": "row_offset must be between 0 and 500"}
        listing = self.list_repo_files(url)
        if listing.get('error'):
            return listing
        path = (self.data_inbox / file).resolve()
        if file not in listing['files'] or not path.is_relative_to(self.data_inbox.resolve()):
            return {'error':'file is not an acquired artifact for this paper'}
        provenance = next((a for a in (self.result or {}).get('artifacts', []) if a.get('file') == file), {})
        selected_sheet, sheet_names = None, []
        try:
            if provenance.get('sha256') and hashlib.sha256(path.read_bytes()).hexdigest() != provenance['sha256']:
                return {'error': 'acquired artifact hash mismatch'}
            if path.suffix.lower() in ('.csv', '.tsv'):
                with path.open(encoding='utf-8-sig', newline='') as stream:
                    sample = stream.read(8192)
                    stream.seek(0)
                    try:
                        dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
                    except csv.Error:
                        dialect = csv.excel_tab if path.suffix.lower()=='.tsv' else csv.excel
                    reader = csv.reader(stream, dialect)
                    head = [next(reader, [])] + list(itertools.islice(reader, row_offset, row_offset + 11))
            elif path.suffix.lower() == '.xlsx':
                from openpyxl import load_workbook
                with zipfile.ZipFile(path) as archive:
                    if sum(i.file_size for i in archive.infolist()) > 100_000_000:
                        return {'error':'spreadsheet expansion exceeds preview budget'}
                workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
                try:
                    if sheet and sheet not in workbook.sheetnames:
                        return {'error': 'worksheet not found', 'sheets': workbook.sheetnames}
                    selected = workbook[sheet] if sheet else workbook.worksheets[0]
                    selected_sheet = selected.title
                    sheet_names = workbook.sheetnames
                    head = list(selected.iter_rows(max_row=1, max_col=min(20, selected.max_column or 20), values_only=True))
                    head += list(selected.iter_rows(min_row=2+row_offset, max_row=min(12+row_offset, selected.max_row or 12),
                        max_col=min(20, selected.max_column or 20), values_only=True)) if (selected.max_row or 0) >= 2+row_offset else []
                finally:
                    workbook.close()
            else:
                return {'error':'preview supports CSV, TSV and XLSX; file remains available for review'}
            return {'head':[[None if v is None else str(v)[:300] for v in row[:20]] for row in head],
                    'file':file, 'preview_only':True, 'sheet':selected_sheet, 'sheets':sheet_names, 'row_offset':row_offset,
                    'local_path':str(path), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        except (OSError, ValueError, csv.Error, zipfile.BadZipFile) as exc:
            return {'error':f'table preview failed: {exc}'}

    def kb_lookup(self, query):
        if not self.tools.kb_index:
            return {'matches':[]}
        q, hits = normalize(query), []
        with Path(self.tools.kb_index).open(newline='') as stream:
            for row in csv.DictReader(stream):
                if any(v and (normalize(v) in q or q in normalize(v)) for v in
                       (row.get('doi'), row.get('title'), row.get('cohort'))):
                    hits.append({k:row.get(k, '') for k in ('study_id','doi','title','cohort')})
        return {'matches':hits}
