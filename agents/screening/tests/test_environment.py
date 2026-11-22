"""Screening reads only its repository's environment file, without overriding exported settings."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.mark.parametrize('exported', [False, True])
def test_repository_env_is_loaded_from_another_working_directory(tmp_path, exported):
    screening = tmp_path/'repo/agents/screening'
    screening.mkdir(parents=True)
    shutil.copy(Path(__file__).resolve().parents[1]/'config.py', screening/'config.py')
    (screening.parents[1]/'.env').write_text('OLLAMA_HOST=http://localhost:11435\n')
    outside = tmp_path/'outside'
    outside.mkdir()
    (outside/'.env').write_text('OLLAMA_HOST=http://wrong-host:11434\n')
    env = {k:v for k,v in os.environ.items() if k not in {'OLLAMA_HOST'}}
    env['PYTHONPATH'] = str(screening)
    if exported:
        env['OLLAMA_HOST'] = 'http://exported-host:11434'
    script = '''
import json, os
from dataclasses import asdict
from config import Config
print(json.dumps([os.getenv('OLLAMA_HOST'), asdict(Config())]))
'''
    result = subprocess.run([sys.executable, '-c', script], cwd=outside, env=env,
                            capture_output=True, text=True, check=True)
    host, saved_config = json.loads(result.stdout)
    assert host == ('http://exported-host:11434' if exported else 'http://localhost:11435')
    assert 'key' not in json.dumps(saved_config).lower()


def test_config_without_env_file_still_works(tmp_path):
    shutil.copy(Path(__file__).resolve().parents[1]/'config.py', tmp_path/'config.py')
    env = dict(os.environ, PYTHONPATH=str(tmp_path))
    subprocess.run([sys.executable, '-c', 'from config import Config; Config()'],
                   cwd=tmp_path, env=env, check=True)
