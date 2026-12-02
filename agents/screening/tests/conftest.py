"""Screening tests run against the synthetic papers in tests/fixtures (no inbox, no network)."""
from pathlib import Path

import core.paper

core.paper.FIXTURES = Path(__file__).resolve().parent / "fixtures"
