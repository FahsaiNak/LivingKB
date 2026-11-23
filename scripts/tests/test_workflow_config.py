"""User settings are shared by entry points and launchers before execution starts."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('entry,args',[
    ('agents/screening/run_desk.py',[]),
    ('agents/retrieval/tool.py',['prepare','--doi','10.1234/test']),
    ('agents/action/run_maintenance.py',['queue']),
])
def test_invalid_config_stops_each_entry_point_before_work(tmp_path,entry,args):
    config=tmp_path/'invalid.json';config.write_text('{"screening":{"num_ctx":0}}')
    checkpoint=tmp_path/'not-created.sqlite'
    env=dict(os.environ,KB_CHECKPOINT_DB=str(checkpoint))
    result=subprocess.run([sys.executable,str(ROOT/entry),'--config',str(config),*args],
        cwd=tmp_path,env=env,capture_output=True,text=True)
    assert result.returncode==2
    assert 'Invalid workflow configuration' in result.stderr
    assert not checkpoint.exists()


def test_launcher_loads_the_same_user_settings_without_shell_evaluation(tmp_path):
    config=tmp_path/'settings.json'
    config.write_text(json.dumps({'execution':{'run_name':'my study','interactive':True,'papers':'desk/opkc_papers.json'}}))
    env=dict(os.environ,REPO=str(ROOT),PY=sys.executable,LIVINGKB_CONFIG=str(config))
    result=subprocess.run(['bash','-eu','-c',
        'source "$REPO/scripts/workflow_defaults.sh"; printf "%s\\n" "$LIVINGKB_CONFIG" "$WORKFLOW_RUN_NAME" "$WORKFLOW_PAPERS" "$WORKFLOW_INTERACTIVE"'],
        cwd=tmp_path,env=env,capture_output=True,text=True,check=True)
    assert result.stdout.splitlines()==[str(config),'my study',str(ROOT/'desk/opkc_papers.json'),'1']
