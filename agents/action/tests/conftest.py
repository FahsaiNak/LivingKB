"""Shared fixtures: a fake screener output tree and a tiny OPKC CSV."""
import atexit
import hashlib
import os
import shutil
import tempfile

# Tests write SQLite checkpoints and temp trees. On a network filesystem (HPC scratch, or a TMPDIR
# pointing there) every SQLite commit waits for a flush, which made this suite take minutes. Keep
# test files on node-local disk, and never write into the real data/checkpoints.sqlite.
_LOCAL = None
if os.path.isdir('/tmp') and os.access('/tmp', os.W_OK):
    _LOCAL = tempfile.mkdtemp(prefix='kb-action-tests-', dir='/tmp')
    atexit.register(shutil.rmtree, _LOCAL, ignore_errors=True)
os.environ['KB_CHECKPOINT_DB'] = os.path.join(_LOCAL or tempfile.mkdtemp(), 'checkpoints.sqlite')


def pytest_configure(config):
    if _LOCAL and not config.option.basetemp:
        config.option.basetemp = os.path.join(_LOCAL, 'basetemp')

# Tests never reach a model server: the Mapper is injected via state['mapper_complete'] where tested.
os.environ.setdefault('KB_MAPPER', 'off')
import json

import pytest

PAPER = (
    "## Methods\nViral load was measured daily by RT-PCR in 40 participants.\n"
    "## Data availability\nData are available at https://zenodo.org/x.\n"
)
HASH = "sha256:" + hashlib.sha256(PAPER.encode()).hexdigest()


def make_record(pid, label, content_hash=HASH):
    return {
        "schema_version": "1.0", "record_id": f"scr-{pid}-1", "paper_id": pid,
        "created_at": "2026-01-01T00:00:00Z",
        "tags": [], "leads": [], "trace": [], "path": {}, "routing": {},
        "confidence": {"score": 1.0, "signals": {}},
        "agent_versions": {"prompts": "test", "rules": "test", "models": {}},
        "review": {"required": False, "reasons": [], "question": None, "curator": None},
        "paper": {"doi": f"10.0000/{pid}", "title": "Test paper", "is_preprint": False, "version": "v1",
                  "content_hash": content_hash},
        "label": {"status": label, "derived": label, "rule": "R4"},
        "kb_match": None, "study_type": "cohort",
        "facts": {
            "data_exists": {"value": "yes", "owner": "locator", "evidence": [{"tool_call_id": "locator-0-1"}]},
            "empirical": {"value": "new_data", "owner": "reader", "evidence": [
                {"quote": "Viral load was measured daily by RT-PCR", "section": "Methods"}]},
        },
        "necessary_fields": {}, "open_questions": [],
        "tool_log": [
            {"id": "locator-0-1", "agent": "locator", "tool": "find_data_links",
             "args": {}, "result": {"links": []}},
            {"id": "locator-0-2", "agent": "locator", "tool": "list_repo_files",
             "args": {"url": "u"}, "result": {"error": "not found"}},
        ],
    }


@pytest.fixture
def screening_dir(tmp_path):
    root = tmp_path / "screening"
    (root / "outputs").mkdir(parents=True)
    (root / "fixtures" / "papers").mkdir(parents=True)
    # write_bytes, not write_text: the content_hash is over PAPER.encode() (LF), but
    # write_text on Windows rewrites LF to CRLF, so the on-disk bytes would mismatch.
    (root / "fixtures" / "papers" / "p.md").write_bytes(PAPER.encode())
    (root / "fixtures" / "papers.json").write_text(json.dumps({
        "p1": {"file": "papers/p.md"}, "p2": {"paper_md": "papers/p.md"},
        "p7": {"file": "papers/p.md"}}))

    cases = [  # pid, label, review_status, processing_status, hash
        ("p1", "DE", "auto_accepted", "screened", HASH),
        ("p2", "DAI", "curator_reviewed", "screened", HASH),
        ("p3", "NA", "auto_accepted", "screened", HASH),
        ("p4", "DE", "demo_auto_curator", "screened", HASH),
        ("p5", "DE", "pending_review", "screened", HASH),
        ("p6", "DE", "auto_accepted", "kb_updated", HASH),
        ("p7", "DE", "auto_accepted", "screened", "sha256:bad"),
    ]
    index = {}
    for pid, label, review, proc, h in cases:
        rec = make_record(pid, label, h)
        (root / "outputs" / f"{pid}.json").write_text(json.dumps(rec))
        index[f"10.0000/{pid}"] = {
            "paper_id": pid, "record_id": rec["record_id"], "screening_label": label,
            "review_status": review, "processing_status": proc,
            "record_path": f"{pid}.json", "updated_at": "x"}
    (root / "outputs" / "paper_status_index.json").write_text(json.dumps(index))
    return root


@pytest.fixture
def kb(tmp_path, monkeypatch):
    """Run inside a temp dir holding data/kb/opkc.csv (the KB path is relative)."""
    work = tmp_path / "work"
    monkeypatch.setenv("OPKC_KB_PATH", str(work / "data/kb/opkc.csv"))
    monkeypatch.delenv("OPKC_SCHEMA_PATH", raising=False)
    (work / "data" / "kb").mkdir(parents=True)
    (work / "data" / "kb" / "opkc.csv").write_text(
        "StudyID,DOI,Patient Identifier,Time,Load\n"
        "A1,10.0000/p1,P1,0,3.2\nA1,10.0000/p1,P2,0,4.0\n")
    monkeypatch.chdir(work)
    return work


# ====================================================================
# Screener output: a snapshot built from the peer's real fixtures, and
# (when the screener project is present) its REAL mock-mode output.
# ====================================================================
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path as _Path

import screening_project


@pytest.fixture(scope="session")
def snapshot_dir(tmp_path_factory):
    from screener_snapshot import build_snapshot
    return build_snapshot(tmp_path_factory.mktemp("snapshot") / "screening")


@pytest.fixture(scope="session")
def live_output(tmp_path_factory):
    """Run the peer's own mock demo (no GPU) in a throwaway copy of its project."""
    project = screening_project.root()
    if not (project / "tests" / "harness.py").exists():
        pytest.skip(f"screener project not found at {project} (set SCREENING_PROJECT)")
    if importlib.util.find_spec("langgraph") is None:
        pytest.skip("langgraph is not installed, so the screener cannot run")
    # Mirror the repository layout: <root>/agents/screening, <root>/agents/common and <root>/KB/opkc.
    work = tmp_path_factory.mktemp("live") / "agents" / "screening"
    central = work.parents[1] / "KB/opkc"
    central.mkdir(parents=True)
    shutil.copy(project.parents[1]/'config.json',work.parents[1]/'config.json')
    shutil.copy(project.parents[1] / "KB/opkc/schema.json", central / "schema.json")
    for helper in (project.parents[1]/'KB/opkc').glob('*.py'):
        shutil.copy(helper,central/helper.name)
    shutil.copytree(project.parent / "schemas", work.parent / "schemas")  # shared handoff contracts
    shutil.copytree(project.parent / "common", work.parent / "common",  # code shared by the agents
                    ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copytree(project, work, ignore=shutil.ignore_patterns(
        ".venv", "venv", "outputs", "docs", "__pycache__", ".pytest_cache"))
    code = ("import sys; sys.path[:0]=['tests','.']; import conftest; from harness import run; from core.paper import list_paper_ids; "
            "run('mock', list_paper_ids(), out_dir='outputs', quiet=True)")
    proc = subprocess.run([sys.executable, "-c", code],
                          cwd=work, capture_output=True, text=True, timeout=600)
    # Consumers read the screener layout: fixtures/ (papers) next to outputs/.
    if proc.returncode == 0:
        shutil.copytree(work / "tests" / "fixtures", work / "fixtures")
    # The live run is a drift check against the peer's own output. When the screener
    # project cannot run here (e.g. a data file it expects is not in this checkout),
    # skip the live variant rather than failing the whole maintenance suite: the
    # snapshot variant still exercises the same tests.
    if proc.returncode != 0:
        pytest.skip("the screener's own mock demo could not run in this environment:\n"
                    + (proc.stdout[-800:] + proc.stderr[-800:]).strip())
    return work


@pytest.fixture(params=["snapshot", "live"])
def screener_output(request, tmp_path, snapshot_dir):
    """A private copy of a screener output folder; every test runs on both variants."""
    src = snapshot_dir if request.param == "snapshot" else request.getfixturevalue("live_output")
    dst = tmp_path / "screener"
    dst.mkdir()
    # Consumers need the handoff, not a second copy of the screener implementation/reports.
    for name in ("fixtures", "outputs"):
        shutil.copytree(src / name, dst / name)
    return dst


# ====================================================================
# The real screener's opkc_v3 desk output (134 envelopes). Used as real
# maintenance-agent input. Tests get a private COPY so the status write-back
# (paper_status_index.json) never touches the real output folder. Skipped
# when the folder is absent (see OPKC_V3_DIR).
# ====================================================================
import opkc_v3 as _opkc_v3


@pytest.fixture
def opkc_v3_output(tmp_path):
    """A private, writable copy of the real opkc_v3 screener output folder.

    Seed a complete paper_status_index.json to exercise existing-index handoffs.
    The no-index and partial-index cases have separate regression tests."""
    from agent import intake
    src = _opkc_v3.dir_or_skip()
    dst = tmp_path / "opkc_v3"
    shutil.copytree(src, dst)
    index = intake.load_index(str(dst))
    index_dir = dst / "reports" if (dst / "reports").is_dir() else dst
    (index_dir / "paper_status_index.json").write_text(json.dumps(index, indent=2))
    return dst


@pytest.fixture
def opkc_v3_ready(opkc_v3_output):
    """The keys the maintenance agent considers ready to act on, from the copy."""
    from agent import intake
    ready, _ = intake.list_ready(str(opkc_v3_output))
    if not ready:
        pytest.skip(f"no READY papers in {opkc_v3_output}")
    return ready


@pytest.fixture
def opkc_kb(tmp_path, monkeypatch):
    """cwd = a temp dir holding data/kb/opkc.csv (rows for the peer's p4 cohort)."""
    work = tmp_path / "maintenance_work"
    monkeypatch.setenv("OPKC_KB_PATH", str(work / "data/kb/opkc.csv"))
    monkeypatch.delenv("OPKC_SCHEMA_PATH", raising=False)
    (work / "data" / "kb").mkdir(parents=True)
    shutil.copy(_Path(__file__).parent / "fixtures" / "opkc_sample.csv", work / "data" / "kb" / "opkc.csv")
    monkeypatch.chdir(work)
    return work


# ====================================================================
# The REAL OPKC KB and schema (placed by you at data/kb/opkc.csv and
# ../KB/opkc/schema.json, or pointed to with OPKC_KB_PATH / OPKC_SCHEMA_PATH).
# Tests that need them skip when they are missing. They never modify them:
# editing tests work on a copy.
# ====================================================================
import hashlib
import os
from types import SimpleNamespace as _NS

import pandas as pd
from pathlib import Path as _P

_MAINT = _P(__file__).resolve().parents[1]


def _real(env, default):
    path = _P(os.environ.get(env, default))
    path = path if path.is_absolute() else _MAINT / path
    if not path.exists():
        pytest.skip(f"real file not found: {path} (see OPKC_KB_PATH / OPKC_SCHEMA_PATH)")
    return path.resolve()


@pytest.fixture(scope="session")
def real_kb_path():
    path = _real("OPKC_KB_PATH", "../../KB/opkc/opkc-kb.csv")
    import csv
    with path.open(newline='') as stream:
        reader = csv.reader(stream)
        next(reader, None)
        if next(reader, None) is None:
            pytest.skip('Populated-KB regression requires an explicit OPKC_KB_PATH fixture; active KB is intentionally empty')
    return path


@pytest.fixture(scope="session")
def real_schema_path():
    return _real("OPKC_SCHEMA_PATH", "../../KB/opkc/schema.json")


@pytest.fixture(scope="session")
def real_df(real_kb_path):
    """The real KB, read independently of the code under test (used to derive expectations)."""
    return pd.read_csv(real_kb_path, dtype=str, keep_default_na=False)


@pytest.fixture
def real_env(monkeypatch, real_kb_path, real_schema_path):
    """Point the code at the real files (read-only tests)."""
    monkeypatch.setenv("OPKC_KB_PATH", str(real_kb_path))
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(real_schema_path))


@pytest.fixture
def kb_copy(tmp_path, monkeypatch, real_kb_path, real_schema_path):
    """A private, writable copy of the real KB; the code is pointed at the copy."""
    copy = tmp_path / "kb" / "opkc.csv"
    copy.parent.mkdir()
    shutil.copy(real_kb_path, copy)
    monkeypatch.setenv("OPKC_KB_PATH", str(copy))
    monkeypatch.setenv("OPKC_SCHEMA_PATH", str(real_schema_path))
    return _NS(path=copy, original=real_kb_path,
               sha=lambda: hashlib.sha256(copy.read_bytes()).hexdigest())
