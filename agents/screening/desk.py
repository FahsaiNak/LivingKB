"""Label-free screening inputs: the desk queue folder (one JSON per paper) or a desk file."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from KB.opkc import desk_layout

def load_desk(path):
    path = Path(path)
    if path.is_dir():
        # Shared queue: one JSON object per paper; other and hidden files are not entries.
        rows, names = [], []
        for item in sorted(path.glob('*.json')):
            if item.name.startswith('.') or not item.is_file():
                continue
            try:
                row = json.loads(item.read_text())
            except json.JSONDecodeError as exc:
                raise ValueError(f'queue file {item.name} is not valid JSON: {exc}') from exc
            if not isinstance(row, dict):
                raise ValueError(f'queue file {item.name} must hold one JSON object per paper')
            rows.append(row); names.append(item.name)
    else:
        data = json.loads(path.read_text())
        rows = data['papers'] if isinstance(data, dict) else data
        names = [None] * len(rows)
    entries, seen, seen_ids = [], {}, {}
    for row, name in zip(rows, names):
        doi = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', row.get('doi', '').strip(), flags=re.I).lower()
        if doi and not re.fullmatch(r'10\.\d{4,9}/\S+', doi):
            raise ValueError(f'invalid desk DOI: {doi}')
        url = row.get('url')
        if url:
            parts = urlsplit(url)
            if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
                raise ValueError('desk URL must be a public HTTPS article URL')
        if not doi and not url:
            raise ValueError('desk entry requires a DOI or publisher URL')
        key = doi or url
        if key in seen:
            where = f' (queue files {seen[key]} and {name})' if name else ''
            raise ValueError(f'duplicate desk DOI: {doi}{where}')
        seen[key] = name
        entry = {'doi':doi or None, 'title':row.get('title', ''), **({'url':url} if url else {})}
        paper_id = desk_layout.entry_id(entry, name)
        if paper_id in seen_ids:
            first_key, first_name = seen_ids[paper_id]
            where = f' (queue files {first_name} and {name})' if name else ''
            raise ValueError(f'duplicate desk paper_id: {paper_id} ({first_key} and {key}){where}')
        seen_ids[paper_id] = (key, name)
        entries.append({**entry, 'paper_id':paper_id})
    return entries


