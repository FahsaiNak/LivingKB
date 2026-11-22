"""The shared desk/ folder: every stage defaults to it, and Git shares only metadata."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DESK = ROOT / 'desk'


def help_text(script, *args):
    # Run from an unrelated directory: defaults must not depend on the caller's cwd.
    result = subprocess.run([sys.executable, str(ROOT / script), *args, '--help'],
                            cwd='/', capture_output=True, text=True, timeout=120,
                            env={**os.environ, 'COLUMNS': '1000'})  # no wrapping inside long paths
    assert result.returncode == 0, result.stderr
    return ' '.join(result.stdout.split())


def test_screening_desk_defaults_to_shared_folders():
    text = help_text('agents/screening/run_desk.py')
    assert str(DESK / 'queue') in text and str(DESK / 'inbox') in text and str(DESK / 'runs') in text


@pytest.mark.parametrize('script, args', [('agents/retrieval/tool.py', ['prepare'])])
def test_retrieval_inbox_defaults_to_shared_inbox(script, args):
    assert str(DESK / 'inbox') in help_text(script, *args)


def test_curator_uploads_default_to_shared_upload_folder():
    assert str(DESK / 'uploads') in help_text('agents/retrieval/tool.py', 'submit-dir')


IGNORED = ['desk/inbox/p/paper.md', 'desk/inbox/p/source.pdf', 'desk/inbox/p/source.xml', 'desk/inbox/p/source.html',
           'desk/inbox/p/data/x.csv', 'desk/inbox/p/human/0123456789abcdef.pdf', 'desk/uploads/new.pdf',
           'desk/uploads/done/x.pdf', 'desk/uploads/rejected/x.pdf', 'desk/uploads/.staging/x.pdf',
           'desk/runs/r/10_1000_a.json', 'desk/queue/stray.pdf', 'desk/status.csv', 'desk/status.md']
SHARED = ['desk/README.md', 'desk/queue/p.json', 'desk/inbox/papers.json', 'desk/inbox/p/p.meta.json',
          'desk/uploads/open/p.json', 'desk/uploads/done/p.json', 'desk/uploads/README.md', 'desk/queue/.gitkeep']


def ignored(path):
    return subprocess.run(['git', 'check-ignore', '-q', '--no-index', path], cwd=ROOT).returncode == 0


@pytest.mark.parametrize('path', IGNORED)
def test_git_ignores_paper_content_and_runs(path):
    assert ignored(path)


@pytest.mark.parametrize('path', SHARED)
def test_git_shares_queue_and_metadata(path):
    assert not ignored(path)


def test_no_tracked_script_uses_the_old_inbox_or_run_folders():
    """Scripts left on screening/outputs would recreate a second inbox or run folder."""
    found = subprocess.run(['git', 'grep', '-n', '-E', r'screening/outputs|outputs/(inbox|desk)|(^|[^/])\b(screening|retrieval|action)/(scripts|run_desk|tool)\b', '--',
                            'scripts/*.py', 'scripts/**/*.sh', 'scripts/**/*.sbatch', 'agents/*.py', 'agents/**/*.py',
                            ':!agents/**/tests/fixtures/**', ':!agents/screening/tests/test_desk_layout.py'],
                           cwd=ROOT, capture_output=True, text=True).stdout
    assert found == '', found
