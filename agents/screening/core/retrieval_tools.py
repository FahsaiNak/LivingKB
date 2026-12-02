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

from .paper import load_paper

TOOL = Path(__file__).resolve().parents[3] / 'agents/retrieval/tool.py'
MAX_PREVIEW_COLUMNS = 200
_STORED_PREFIX = re.compile(r'^[0-9a-f]{64}-')


def resolve_acquired_file(file, files):
    """The acquired path `file` names, as (path, error).

    Models often drop the `<paper_id>/data/` folder or the `<sha256>-` prefix of the stored
    name, so a unique match on the stored or original filename is accepted. An ambiguous name
    is refused with the candidates rather than guessed.
    """
    if file in files:
        return file, None
    files = list(dict.fromkeys(files))   # one artifact may be listed once per source URL
    name = Path(str(file or '')).name
    if not name:
        return None, 'file is not an acquired artifact for this paper'
    matches = [f for f in files if Path(f).name == name]
    if not matches:
        original = _STORED_PREFIX.sub('', name)
        matches = [f for f in files if _STORED_PREFIX.sub('', Path(f).name) == original]
    if len(matches) == 1:
        return matches[0], None
    if matches:
        return None, 'several acquired files match this name; pass one exact file: ' + ', '.join(matches[:10])
    return None, 'file is not an acquired artifact for this paper'


class RetrievalTools:
    def __init__(self, inbox, cache_dir, offline=False, kb_index=None):
        self.inbox, self.cache_dir = map(Path, (inbox, cache_dir))
        self.offline, self.kb_index = offline, kb_index

    def _call(self, action, **identifiers):
        command = [sys.executable, str(TOOL), action, '--inbox', str(self.inbox.resolve()),
                   '--cache-dir', str(self.cache_dir.resolve())]
        for name, value in identifiers.items():
            command += ['--' + name.replace('_', '-'), value]
        if action=='acquire':
            command.append('--no-report-file')  # the desk saves this run's snapshot
        command.append('--offline' if self.offline else '--no-offline')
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
        self.data_inbox = tools.inbox
        self.result = None

    def _call(self, action, **kwargs):
        return self.tools._call(action, **kwargs)

    def acquire(self):
        if self.result is None:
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

    def request_data_files(self, names, statement=''):
        """Open a human request for named supplementary data files (agents/retrieval/core/human_data.py)."""
        return self._call('request-data', paper_id=self.paper_id, doi=self.paper['meta']['doi'],
                          names=json.dumps(names), statement=statement)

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
        requested = file
        file, problem = resolve_acquired_file(file, listing['files'])
        if problem:
            return {'error': problem}
        path = (self.data_inbox / file).resolve()
        if not path.is_relative_to(self.data_inbox.resolve()):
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
                    width = min(MAX_PREVIEW_COLUMNS, selected.max_column or MAX_PREVIEW_COLUMNS)
                    head = list(selected.iter_rows(max_row=1, values_only=True))
                    head += list(selected.iter_rows(min_row=2+row_offset, max_row=min(12+row_offset, selected.max_row or 12),
                        max_col=width, values_only=True)) if (selected.max_row or 0) >= 2+row_offset else []
                finally:
                    workbook.close()
            elif path.suffix.lower() == '.rds':
                from agents.common.tables import read_rds
                rows = read_rds(path)
                head = rows[:1] + rows[1 + row_offset:12 + row_offset]
            elif path.suffix.lower() == '.json':
                from agents.common.tables import read_json
                rows = read_json(path, max_rows=12 + row_offset)
                head = rows[:1] + rows[1 + row_offset:12 + row_offset]
            else:
                return {'error':'preview supports CSV, TSV, XLSX, RDS and JSON; file remains available for review'}
            # Keep every column up to a generous cap: identifiers are often far right (e.g. PersonID at column 35).
            count = len(head[0]) if head else 0
            return {'head':[[None if v is None else str(v)[:300] for v in row[:MAX_PREVIEW_COLUMNS]] for row in head],
                    'column_count':count, **({'columns_truncated':True} if count > MAX_PREVIEW_COLUMNS else {}),
                    'file':file, **({'requested_file':requested} if requested != file else {}), 'preview_only':True, 'sheet':selected_sheet, 'sheets':sheet_names, 'row_offset':row_offset,
                    'local_path':str(path), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        except (OSError, ValueError, csv.Error, zipfile.BadZipFile) as exc:
            return {'error':f'table preview failed: {exc}'}

    def kb_lookup(self, query):
        from .kb import lookup
        return lookup(self.tools.kb_index, query)
