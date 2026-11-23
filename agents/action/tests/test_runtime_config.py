import json
import pytest
from agent import settings


@pytest.fixture
def configured(tmp_path,monkeypatch):
    for key in ['KB_PROVIDER','KB_MODEL','KB_VERIFIER_PROVIDER','KB_VERIFIER_MODEL','KB_BASE_URL',
                'KB_VERIFIER_BASE_URL','KB_NUM_CTX','KB_NUM_PREDICT','KB_REASONING','OLLAMA_HOST']:
        monkeypatch.delenv(key,raising=False)
    path=tmp_path/'config.json'
    path.write_text(json.dumps({'ollama':{'host':'http://config-host:11434'},
        'action':{'model':'my-planner','verifier_model':'my-verifier','num_ctx':8192,'num_predict':512}}))
    monkeypatch.setenv('LIVINGKB_CONFIG',str(path))
    return path


def test_action_uses_shared_models_host_and_limits(configured):
    assert settings.model_name()=='my-planner'
    assert settings.model_name('verifier')=='my-verifier'
    assert settings.base_url()=='http://config-host:11434'
    assert settings.num_ctx()==8192 and settings.num_predict()==512


def test_explicit_environment_overrides_and_snapshot_excludes_credentials(configured,monkeypatch):
    monkeypatch.setenv('KB_MODEL','override-main')
    monkeypatch.setenv('KB_VERIFIER_MODEL','override-reviewer')
    monkeypatch.setenv('KB_NUM_CTX','4096')
    monkeypatch.setenv('KB_API_KEY','private-test-value')
    monkeypatch.setenv('OLLAMA_HOST','http://env-host:11434')
    config=settings.effective_config()
    assert config['model']=='override-main' and config['verifier_model']=='override-reviewer'
    assert config['num_ctx']==4096 and config['base_url']=='http://env-host:11434'
    assert 'private-test-value' not in json.dumps(config)


def test_unspecified_verifier_inherits_main_model(configured):
    configured.write_text('{"action":{"model":"shared-model","verifier_provider":null,"verifier_model":null}}')
    assert settings.model_name('verifier')=='shared-model'


def test_main_override_keeps_explicit_verifier_selection(configured,monkeypatch):
    monkeypatch.setenv('KB_MODEL','override-main')
    assert settings.model_name()=='override-main'
    assert settings.model_name('verifier')=='my-verifier'
    configured.write_text('{"action":{"verifier_provider":"anthropic","verifier_model":"reviewer"}}')
    monkeypatch.setenv('KB_PROVIDER','ollama')
    assert settings.provider()=='ollama'
    assert settings.provider('verifier')=='anthropic'
    assert settings.model_name('verifier')=='reviewer'
