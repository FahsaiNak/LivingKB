"""Where the peer's screening project lives. Nothing from it is copied into this repo.

Default: ../screening (a sibling of maintenance/ in the LivingKB repo).
Override with SCREENING_PROJECT=/path/to/screening.

  screening/fixtures/   papers.json, papers/*.md, repos.json, kb_index.csv, ...
  screening/schemas/    screening_record.schema.json   (a folder named "schema" also works)
"""
import os
from pathlib import Path

import pytest

MAINTENANCE = Path(__file__).resolve().parents[1]


def root() -> Path:
    return Path(os.environ.get("SCREENING_PROJECT", MAINTENANCE.parent / "screening"))


def fixtures_dir() -> Path:
    """The screener's fixtures folder; skips the calling test if it is not there."""
    path = root() / "fixtures"
    if not (path / "papers.json").exists():
        pytest.skip(f"screening fixtures not found at {path} (set SCREENING_PROJECT)")
    return path


def schema_path() -> Path:
    """The published Screening Record schema, wherever the screener keeps it."""
    for folder in ("schemas", "schema"):
        hits = sorted((root() / folder).glob("screening_record*.json"))
        if hits:
            return hits[0]
    pytest.skip(f"no screening_record schema under {root()}/schemas or {root()}/schema")
