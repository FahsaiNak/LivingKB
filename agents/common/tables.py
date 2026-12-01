"""Readers for source-table formats shared by screening previews and action extraction."""
import math
from pathlib import Path

MAX_RDS_BYTES = 200_000_000


def _cell(value):
    """Text of one data-frame cell; R NA / NaN / None become None."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        import pandas
        if pandas.isna(value):
            return None
    except (TypeError, ValueError, ImportError):
        pass
    return str(value)


def read_rds(path, max_rows=None):
    """Rows of an R data frame saved with saveRDS(): [header, *rows], every cell text or None.

    Only a single data frame is accepted; model fits, lists and multi-object .RData files are
    rejected rather than guessed at.
    """
    path = Path(path)
    if path.stat().st_size > MAX_RDS_BYTES:
        raise ValueError('RDS file exceeds the table budget')
    try:
        import warnings
        import pyreadr
        with warnings.catch_warnings():
            # Non-table objects (model fits, lists) are reported below as an unreadable data frame.
            warnings.simplefilter('ignore', UserWarning)
            objects = pyreadr.read_r(str(path))
    except ImportError as exc:
        raise ValueError('reading .rds tables needs the pyreadr package') from exc
    except Exception as exc:   # pyreadr raises its own error types for unsupported R objects
        raise ValueError(f'RDS file is not a readable data frame: {exc}') from exc
    if len(objects) != 1:
        raise ValueError('RDS file does not hold exactly one data frame')
    frame = next(iter(objects.values()))
    if max_rows is not None:
        frame = frame.head(max_rows)
    return [[str(c) for c in frame.columns]] + [[_cell(v) for v in row] for row in frame.itertuples(index=False, name=None)]


MAX_TABLE_ROWS = 200_000
MAX_JSON_BYTES = 200_000_000


def _records(data):
    """The list of records in a JSON document: the document itself, or its largest list of objects
    one level down ({"people": [...]})."""
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        return data
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
        if lists:
            return max(lists, key=len)
    raise ValueError('JSON file holds no list of records')


def read_json(source, max_rows=None):
    """Rows of a JSON table: [header, *rows], every cell text or None.

    Each record is one individual or one sample. Scalar fields repeat on every row; list fields of the
    record's common length are parallel per-sample series and are spread one element per row (Jones 2021
    min-3-timeseries.json: per person, viralLoad[] and date[]). Other lists and objects stay as JSON text.
    """
    import json
    from collections import Counter
    raw = source if isinstance(source, bytes) else Path(source).read_bytes()   # bytes or a path
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('JSON file exceeds the table budget')
    try:
        records = _records(json.loads(raw))
    except json.JSONDecodeError as exc:
        raise ValueError(f'JSON file is not valid JSON: {exc}') from exc
    header, rows = [], []

    def text(value):
        if isinstance(value, (list, dict)):
            return json.dumps(value)
        return 'TRUE' if value is True else 'FALSE' if value is False else _cell(value)

    for record in records:
        series_lengths = Counter(len(v) for v in record.values()
                                 if isinstance(v, list) and len(v) > 1 and not any(isinstance(x, (list, dict)) for x in v))
        n = series_lengths.most_common(1)[0][0] if series_lengths else 1
        for key in record:
            if key not in header:
                header.append(key)
        series = {k for k, v in record.items() if n > 1 and isinstance(v, list) and len(v) == n
                  and not any(isinstance(x, (list, dict)) for x in v)}
        for i in range(n):
            rows.append({k: text(v[i] if k in series else v) for k, v in record.items()})
            if max_rows is not None and len(rows) >= max_rows:
                break
        if max_rows is not None and len(rows) >= max_rows:
            break
    return [header] + [[row.get(k) for k in header] for row in rows]


def read_table_rows(path, sheet=None, max_rows=MAX_TABLE_ROWS):
    """All rows of a CSV/TSV/XLSX/RDS/JSON table as lists (cells text or None), header included."""
    import csv
    import io
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == '.rds':
        return read_rds(path)[:max_rows]
    if suffix == '.json':
        return read_json(path, max_rows=max_rows)
    if suffix in ('.csv', '.tsv'):
        text = path.read_text(encoding='utf-8-sig', errors='replace')
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t')
        except csv.Error:
            dialect = csv.excel_tab if suffix == '.tsv' else csv.excel
        return [row for _, row in zip(range(max_rows), csv.reader(io.StringIO(text), dialect))]
    if suffix == '.xlsx':
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            ws = book[sheet] if sheet and sheet in book.sheetnames else book.worksheets[0]
            return [[None if v is None else str(v) for v in row]
                    for _, row in zip(range(max_rows), ws.iter_rows(values_only=True))]
        finally:
            book.close()
    raise ValueError(f'unsupported table format: {suffix}')
