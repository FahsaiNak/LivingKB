"""compare_opkc on a tiny run and answer key; no network, no models."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_opkc  # noqa: E402


def _row(indiv, day, value, **extra):
    return {'IndivID': indiv, 'TimeDays': day, 'BiomarkerQuantity': value, 'Pathogen': 'SARS-CoV-2',
            'IndivSpecies': 'Human', 'AssayType': 'RT-qPCR', 'Biomarker': 'pathogen load', 'Units': 'Ct',
            'SampleSource': 'saliva', **extra}


def test_compare_counts_fields_and_values():
    ours = [_row('a', 0, 30), _row('a', 1, 25), _row('b', 0, 31)]
    theirs = [_row('a', 0, 30), _row('a', 1, 24), _row('c', 5, 20, SampleSource='nasal')]
    out = compare_opkc.compare(ours, theirs)
    assert out['rows'] == (3, 3) and out['individuals'] == (2, 2)
    assert out['matched_rows'] == 2 and out['value_agreement'] == 0.5 and out['key_coverage'] == round(2 / 3, 3)
    assert out['fields']['Units']['agree'] and out['fields']['SampleSource']['agree']


def test_units_are_compared_through_the_vocabulary():
    out = compare_opkc.compare([_row('a', 0, 3, Units='log10 GE/mL')], [_row('a', 0, 3, Units='log10(copies/mL)')])
    assert out['fields']['Units']['agree']


def test_doi_normalization_drops_version_suffix():
    assert compare_opkc._norm_doi('https://doi.org/10.1101/2025.02.01.636082v1') == '10.1101/2025.02.01.636082'
    assert compare_opkc._norm_doi('10.1128/JCM.01785-21') == '10.1128/jcm.01785-21'


def test_main_writes_to_eval_runs(tmp_path, monkeypatch):
    run = tmp_path / 'desk/runs/myrun'
    (run / 'reports').mkdir(parents=True)
    proposal = tmp_path / 'scr-p1-a-app1-review_pending.json'
    proposal.write_text(json.dumps({'decision': 'review_pending', 'application_plan': {
        'operations': [{'after': _row('a', 0, 30)}]}}))
    (run / 'reports/paper_status_index.json').write_text(json.dumps({'10.1/x': {
        'processing_status': 'kb_review_pending', 'kb_proposal_path': str(proposal)}}))
    key = tmp_path / 'opkc.csv'
    import pandas as pd
    pd.DataFrame([{**_row('a', 0, 30), 'StudyID': 'X2020', 'DOI': '10.1/X'}]).to_csv(key, index=False)
    out = tmp_path / 'eval/runs/myrun'
    monkeypatch.setattr(sys, 'argv', ['compare_opkc.py', str(run), '--opkc', str(key), '--out', str(out)])
    compare_opkc.main()
    report = json.loads((out / 'opkc_comparison.json').read_text())
    assert report['10.1/x']['value_agreement'] == 1.0 and (out / 'opkc_comparison.md').exists()
    assert not (run / 'reports/opkc_comparison.md').exists()   # the run itself is only read
