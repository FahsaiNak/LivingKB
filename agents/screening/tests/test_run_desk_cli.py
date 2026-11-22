"""Run naming without retrieval or model calls."""
import re
from types import SimpleNamespace

import pytest
import run_desk as cli


@pytest.fixture
def invoke(monkeypatch,tmp_path):
    monkeypatch.setattr(cli,'DESK',tmp_path/'desk')
    monkeypatch.setattr(cli,'RetrievalTools',lambda *args:SimpleNamespace(prepare=None))
    monkeypatch.setattr(cli,'run_desk',lambda *args,**kwargs:[])
    monkeypatch.setattr('scripts.desk_status.write_status',lambda *args:None)
    def run(*args):
        monkeypatch.setattr('sys.argv',['run_desk.py','--creation','--prepare-only',*args])
        cli.main()
        return tmp_path/'desk/runs'
    return run


def test_default_run_name_is_utc_datetime(invoke):
    runs=invoke()
    names=[p.name for p in runs.iterdir()]
    assert len(names)==1
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_UTC',names[0])


def test_custom_run_name_and_resume(invoke):
    runs=invoke('--run-name','curator-review')
    config=runs/'curator-review/reports/run_configuration.json'
    assert config.is_file()
    before=config.read_bytes()
    invoke('--run-name','curator-review','--resume')
    assert config.read_bytes()==before


@pytest.mark.parametrize('name',['','..','.','../outside','a/b','a\\b','/outside'])
def test_run_name_must_be_one_folder(invoke,name,capsys):
    with pytest.raises(SystemExit) as error:
        invoke('--run-name',name)
    assert error.value.code==2
    assert 'single nonempty folder name' in capsys.readouterr().err


def test_output_and_run_name_are_mutually_exclusive(invoke,tmp_path):
    with pytest.raises(SystemExit) as error:
        invoke('--run-name','review','--output',str(tmp_path/'output'))
    assert error.value.code==2


def test_custom_output_path_still_works(invoke,tmp_path):
    output=tmp_path/'custom/location'
    invoke('--output',str(output))
    assert (output/'reports/run_configuration.json').is_file()


def test_screening_rejects_removed_hosted_mode(invoke,capsys):
    with pytest.raises(SystemExit) as error:
        invoke('--mode','hybrid')
    assert error.value.code==2
    assert "choose from 'ollama'" in capsys.readouterr().err
