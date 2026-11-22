"""Compatibility entry point; all commands use the canonical action CLI."""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if __name__ == '__main__':
    runpy.run_path(str(ROOT / 'run_maintenance.py'), run_name='__main__')
else:
    from run_maintenance import *  # noqa: F401,F403
