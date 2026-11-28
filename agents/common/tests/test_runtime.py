import json
from pathlib import Path

import pytest
from agents.common import runtime


def test_defaults_and_partial_custom_config_do_not_mutate_each_other(tmp_path,monkeypatch):
    monkeypatch.delenv('LIVINGKB_CONFIG',raising=False)
    path=tmp_path/'custom.json'
    path.write_text(json.dumps({'screening':{'models':{'small':{'reader':'local-reader'}}}}))
    actual=runtime.load(path)
    assert actual['screening']['models']['small']['reader']=='local-reader'
    assert actual['screening']['models']['large']==runtime.load()['screening']['models']['large']
    actual['screening']['models']['large']['reader']='changed'
    assert runtime.load(path)['screening']['models']['large']['reader']!='changed'


@pytest.mark.parametrize('changes',[
    {'screening':{'num_ctx':0}}, {'action':{'num_predict':True}},
    {'screening':{'models':{'small':{'reader':''}}}},
    {'screening':{'models':{'small':{'reder':'typo'}}}},
    {'execution':{'run_name':'../escape'}}, {'execution':{'run_name':' '}},
    {'action':{'api_key':'not-a-config-setting'}}, {'retrieval':{'max_datasets':-1}},
])
def test_invalid_config_is_rejected(tmp_path,changes):
    path=tmp_path/'invalid.json';path.write_text(json.dumps(changes))
    with pytest.raises(ValueError,match='Invalid workflow configuration'):
        runtime.load(path)


def test_config_selection_is_independent_of_working_directory(tmp_path,monkeypatch):
    path=tmp_path/'selected.json';path.write_text(json.dumps({'action':{'model':'custom'}}))
    monkeypatch.setenv('LIVINGKB_CONFIG',str(path))
    monkeypatch.chdir(tmp_path)
    assert runtime.load()['action']['model']=='custom'
    assert runtime.resolve_path('desk/opkc_papers.json')==runtime.REPO/'desk/opkc_papers.json'


def test_config_edits_are_revalidated(tmp_path):
    path=tmp_path/'custom.json';path.write_text('{"action":{"model":"first"}}')
    assert runtime.load(path)['action']['model']=='first'
    path.write_text('{"action":{"model":"second"}}')
    assert runtime.load(path)['action']['model']=='second'


def test_explicit_ollama_host_takes_precedence(monkeypatch):
    monkeypatch.setenv('OLLAMA_HOST','http://test-host:11434')
    assert runtime.ollama_host()=='http://test-host:11434'
