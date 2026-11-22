"""Where the peer's screening project lives. Nothing from it is copied into this repo.

Default: ../screening (agents/screening in the LivingKB repo).
Override with SCREENING_PROJECT=/path/to/screening.

  screening/tests/fixtures/   papers.json, papers/*.md, repos.json, kb_index.csv, ...
  ../schemas/                 screening_record.schema.json (agents/schemas, shared by the agents)
"""
import os
from pathlib import Path

import pytest

MAINTENANCE = Path(__file__).resolve().parents[1]


def root() -> Path:
    return Path(os.environ.get("SCREENING_PROJECT", MAINTENANCE.parent / "screening"))


def fixtures_dir() -> Path:
    """The screener's fixtures folder; skips the calling test if it is not there."""
    path = root() / "tests" / "fixtures"
    if not (path / "papers.json").exists():
        pytest.skip(f"screening fixtures not found at {path} (set SCREENING_PROJECT)")
    return path


def schema_path() -> Path:
    """The published Screening Record schema, wherever the screener keeps it."""
    hits = sorted((root().parent / "schemas").glob("screening_record*.json"))
    if hits:
        return hits[0]
    pytest.skip(f"no screening_record schema under {root().parent}/schemas")
