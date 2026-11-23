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
        import pyreadr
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
