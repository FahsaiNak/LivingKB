"""Label-free screening inputs and separate post-hoc human-reference evaluation."""
import json
import re
from pathlib import Path

LABELS = {'DE', 'DE-NEA', 'DME', 'NA', 'MO', 'DAI'}


def load_desk(path):
    data = json.loads(Path(path).read_text())
    rows = data['papers'] if isinstance(data, dict) else data
    entries, seen = [], set()
    for row in rows:
        doi = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', row['doi'].strip(), flags=re.I).lower()
        if not re.fullmatch(r'10\.\d{4,9}/\S+', doi):
            raise ValueError(f'invalid desk DOI: {doi}')
        if doi in seen:
            raise ValueError(f'duplicate desk DOI: {doi}')
        seen.add(doi)
        entries.append({'doi':doi, 'title':row.get('title', '')})
    return entries


def evaluate_predictions(rows, labels):
    eligible = matched = predicted = unmapped = 0
    for row in rows:
        gold = labels.get(row['doi'])
        gold = 'DE' if gold == 'DIGESTED' else gold
        if gold not in LABELS:
            unmapped += 1
            continue
        eligible += 1
        record = row.get('record')
        if record:
            predicted += 1
            matched += record['label']['derived'] == gold
    return {'eligible':eligible, 'predicted':predicted, 'matched':matched, 'unmapped':unmapped,
            'prediction_accuracy':matched / predicted if predicted else None,
            'end_to_end_accuracy':matched / eligible if eligible else None}
