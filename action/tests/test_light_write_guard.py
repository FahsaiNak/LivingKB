import json
from pathlib import Path

from agent import light
from test_light import scripted_ask, revise


def test_light_default_cannot_approve_a_real_write(screener_output, opkc_kb, tmp_path):
    target = {'StudyID': 'Doe2025', 'GlobalIndivID': 'Doe2025_FC001', 'TimeDays': '1'}
    path = opkc_kb / 'data/kb/opkc.csv'
    before = path.read_bytes()
    key = json.loads((screener_output / 'fixtures/papers.json').read_text())['p4']['doi']
    result = light.run_light(screener_output, key, ask=scripted_ask([
        revise(screener_output, target, 'BiomarkerQuantity', '7.0', '7.1')]),
        allow_demo=True, proposals_dir=tmp_path / 'proposals', log=lambda *_: None)
    assert result['status'] == 'review_pending'
    assert path.read_bytes() == before
    saved = json.loads(Path(result['proposal_path']).read_text())
    assert saved['application_plan']['operations'][0]['before']['BiomarkerQuantity'] == '7.0'
