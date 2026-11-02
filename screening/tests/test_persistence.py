"""Records are saved before their shared status becomes visible."""
import json
from pathlib import Path

import pytest

from run_demo import run


def test_shared_index_points_to_saved_records(tmp_path):
    records = run("mock", ["p2", "p4"], quiet=True, out_dir=tmp_path)
    index = json.loads((tmp_path / "paper_status_index.json").read_text())
    for record in records:
        entry = index[record["paper"]["doi"]]
        saved = json.loads((tmp_path / entry["record_path"]).read_text())
        assert saved["record_id"] == entry["record_id"] == record["record_id"]
        assert entry["screening_label"] == record["label"]["status"]
        assert entry["processing_status"] == "screened"
    assert index[records[0]["paper"]["doi"]]["review_status"] == "demo_auto_curator"
    assert index[records[1]["paper"]["doi"]]["review_status"] == "demo_auto_curator"


def test_failed_record_save_does_not_update_index(tmp_path, monkeypatch):
    index_path = tmp_path / "paper_status_index.json"
    index_path.write_text('{"existing": {}}')
    original = Path.write_text

    def fail_record_save(path, *args, **kwargs):
        if path.name == "p2.json":
            raise OSError("record save failed")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_record_save)
    with pytest.raises(OSError, match="record save failed"):
        run("mock", ["p2"], quiet=True, out_dir=tmp_path)
    assert json.loads(index_path.read_text()) == {"existing": {}}
