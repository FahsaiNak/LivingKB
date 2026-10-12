"""Paths and knobs, read from the environment at call time (so tests and the demo can redirect them).

  OPKC_KB_PATH             the KB CSV                 (default data/kb/opkc.csv)
  OPKC_SCHEMA_PATH         the OPKC schema JSON       (default schemas/opkc_schema.json)
  KB_MODEL                 Ollama model               (default qwen3:4b)
  KB_NUM_CTX               context window in tokens   (default 16384)
  KB_MAX_ROWS_PER_TARGET   widest row match allowed   (default 1000)

Relative defaults resolve against the working directory (run from maintenance/).
"""
import os
from pathlib import Path


def kb_path() -> Path:
    return Path(os.environ.get("OPKC_KB_PATH", "data/kb/opkc.csv"))


def schema_path() -> Path:
    return Path(os.environ.get("OPKC_SCHEMA_PATH", "schemas/opkc_schema.json"))


def model_name() -> str:
    return os.environ.get("KB_MODEL", "qwen3:4b")


def num_ctx() -> int:
    return int(os.environ.get("KB_NUM_CTX", "16384"))


def max_rows_per_target() -> int:
    return int(os.environ.get("KB_MAX_ROWS_PER_TARGET", "1000"))
