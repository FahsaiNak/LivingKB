"""Run naming without retrieval or model calls."""
import re
from types import SimpleNamespace

import pytest
import run_desk as cli


@pytest.fixture
def invoke(monkeypatch,tmp_path):
    monkeypatch.setattr(cli,'DESK',tmp_path/'desk')
    monkeypatch.setenv('LIVINGKB_CONFIG',str(cli.runtime.DEFAULT))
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


def test_resume_allows_a_different_ollama_host(invoke,monkeypatch):
    import json
    monkeypatch.delenv('OLLAMA_HOST',raising=False)
    runs=invoke('--run-name','moved-host')
    monkeypatch.setenv('OLLAMA_HOST','http://127.0.0.1:22205')
    invoke('--run-name','moved-host','--resume')
    saved=json.loads((runs/'moved-host/reports/run_configuration.json').read_text())
    assert saved['ollama_host']=='http://127.0.0.1:22205'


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
    # Python 3.12.8+ argparse prints choices without quotes: accept either form.
    assert re.search(r"choose from '?ollama'?, '?openai'?\)", capsys.readouterr().err)


def test_custom_config_models_and_cli_execution_overrides(invoke,tmp_path):
    import json
    custom=tmp_path/'custom.json'
    custom.write_text(json.dumps({'screening':{'models':{'small':{'reader':'my-reader'}},'num_ctx':8192},
        'retrieval':{'max_datasets':7},'execution':{'run_name':'from-config','interactive':True}}))
    runs=invoke('--config',str(custom),'--run-name','from-cli','--no-interactive')
    saved=json.loads((runs/'from-cli/reports/run_configuration.json').read_text())
    assert saved['screening']['models']['small']['reader']=='my-reader'
    assert saved['screening']['num_ctx']==8192
    assert saved['retrieval']['max_datasets']==7
    assert saved['execution']['interactive'] is False
    invoke('--config',str(custom),'--run-name','from-cli','--resume','--interactive')
    custom.write_text(json.dumps({'screening':{'num_ctx':4096}}))
    with pytest.raises(SystemExit):
        invoke('--config',str(custom),'--run-name','from-cli','--resume')


def test_invalid_config_fails_before_creating_run(invoke,tmp_path):
    custom=tmp_path/'invalid.json';custom.write_text('{"action":{"num_ctx":0}}')
    with pytest.raises(SystemExit):
        invoke('--config',str(custom))
    assert not (tmp_path/'desk').exists()
