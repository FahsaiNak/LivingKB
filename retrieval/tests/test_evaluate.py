"""Resuming acquisition reuses downloads, never stale benchmark judgments."""
import json
from types import SimpleNamespace

from evaluate import datasets


def test_resume_rescores_current_references_without_network(tmp_path, monkeypatch):
    import evaluate
    previous=tmp_path/'previous'
    (previous/'0').mkdir(parents=True)
    (previous/'0/case.json').write_text(json.dumps({'doi':'10.1000/test','eligibility':'unresolved',
      'artifacts':[], 'acquisition':{'status':'acquired','artifacts':[{'filename':'raw.csv','sha256':'abc','file':'p/data/raw.csv'}]},
      'error':None,'seconds':2}))
    manifest=tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'cases':[{'doi':'10.1000/test','reference_status':'verified',
      'artifacts':[{'filename':'raw.csv','match':'sha256','sha256':'abc'}]}]}))
    monkeypatch.setattr(evaluate,'dependencies',lambda *a,**k: (_ for _ in ()).throw(AssertionError('network dependencies must not be created')))
    args=SimpleNamespace(manifest=manifest,corpus=False,limit=None,opkc_root=None,resume_from=previous)
    result=datasets(args,tmp_path/'rescored')
    assert result['metrics']['eligible_papers']==1
    assert result['metrics']['matched_artifacts']==1
    assert result['cases'][0]['artifacts'][0]['matched'] is True
    assert result['cases'][0]['artifact_root']==str(previous/'0/inbox')
