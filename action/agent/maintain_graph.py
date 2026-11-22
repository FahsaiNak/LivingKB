"""Compatibility import for the canonical action graph."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from maintain_graph import *  # noqa: F401,F403
