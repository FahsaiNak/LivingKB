"""Supplementary data files a paper names but acquisition never downloaded.

Wagstaffe 2024 ("tabulated data underlying the figures are provided in data file S1") and Waickman 2022
(Supplementary Materials: "Data file S1") are Science journal papers: science.org answers 403 to
automated clients and neither paper is in PMC, so no table arrived and the Locator fell back to
digitizing Figure 1 while the spreadsheet OPKC used existed. Such papers get a request for a person to
download the named file (agents/retrieval/core/human_data.py) instead of only a digitization task.
"""
import re

# 'Data file S1', 'data files S1 and S2', 'Supplementary Data 1', 'Supplementary Data File S2', 'Data S1'.
_NAMED = re.compile(r'(?i)\b(?:supplementary\s+)?data(?:\s+files?)?\s+(S?\d+)\b')
_NEEDS_TERM = re.compile(r'(?i)data\s+files?|supplementary\s+data')
_STATEMENT = re.compile(r'(?i)availab|provided|tabulated|underlying|deposited')
_TABULAR = {'.csv', '.tsv', '.xlsx', '.xls', '.rds', '.json', '.zip'}


def named_data_files(text):
    """[(name, sentence)] for supplementary data files the paper names, in order, without duplicates."""
    found = {}
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', text or ''):
        for match in _NAMED.finditer(sentence):
            if not _NEEDS_TERM.search(match.group(0)):
                continue            # 'data 1' alone is not a file reference
            number = match.group(1).upper()
            name = ('Data file ' if 'file' in match.group(0).lower() else 'Supplementary Data ') + number
            sentence = ' '.join(sentence.split())[:400]
            if name not in found or (_STATEMENT.search(sentence) and not _STATEMENT.search(found[name])):
                found[name] = sentence   # prefer the availability sentence over a bare list entry
    return list(found.items())


def missing_data_files(text, sources):
    """Named data files to request: only when acquisition produced no tabular file at all, so a request is
    never opened for publishers whose supplements arrive under other names (Nature MOESM files)."""
    if any(str(s.get('format') or '').lower() in _TABULAR or
           str(s.get('file') or '').lower().endswith(tuple(_TABULAR)) for s in sources or []):
        return []
    return named_data_files(text)
