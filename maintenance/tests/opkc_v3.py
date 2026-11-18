"""Where the real screener's opkc_v3 desk output lives.

These are the envelopes the screening agent wrote for the OPKC desk run
(doi, status, preparation, record, data_acquisition, error). The maintenance
agent consumes them exactly as it would any screener output folder: nothing
here is copied into this repo.

Default: ../screening/outputs/desk/opkc_v3 (relative to maintenance/).
Override with OPKC_V3_DIR=/path/to/opkc_v3.
"""
import os
from pathlib import Path

import pytest

MAINTENANCE = Path(__file__).resolve().parents[1]


def root() -> Path:
    env = os.environ.get("OPKC_V3_DIR")
    path = Path(env) if env else MAINTENANCE.parent / "screening" / "outputs" / "desk" / "opkc_v3"
    return path if path.is_absolute() else MAINTENANCE / path


def dir_or_skip() -> Path:
    """The opkc_v3 output folder; skips the calling test when it is not there."""
    path = root()
    if not path.is_dir() or not any(path.glob("*.json")):
        pytest.skip(f"opkc_v3 screener output not found at {path} (set OPKC_V3_DIR)")
    return path
