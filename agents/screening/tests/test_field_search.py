"""Ranked evidence search for OPKC required fields."""
from core.field_search import search

PAPER = {'meta': {'title': 'Viral kinetics of SARS-CoV-2 in a household cohort', 'doi': '10.1/x'},
         'sections': {
    'Introduction': 'Previous studies of patients often measured viral load once. Influenza is common.',
    'Methods': ('Forty adult participants were enrolled after a positive test. Each participant was assigned a '
                'unique study ID (P01 to P40). Nasal swabs were collected daily from day 0 (symptom onset) to day 14. '
                'Viral RNA was quantified by RT-qPCR and reported as log10 copies/mL.'),
    'Results': 'Peak viral load was 7.2 log10 copies/mL on day 3 after symptom onset.',
    'References': 'Smith J. Viral load in patients. 2020.'}}


def test_each_field_ranks_this_studys_specific_sentence_first():
    top = {f: hits[0]['quote'] for f, hits in search(PAPER).items() if hits}
    assert 'unique study ID' in top['IndivID']
    assert 'RT-qPCR' in top['AssayType']
    assert 'copies/mL' in top['Units']
    assert 'day 0' in top['TimeDays'] or 'after symptom onset' in top['TimeDays']
    assert '7.2 log10 copies' in top['BiomarkerQuantity']
    assert 'SARS-CoV-2' in top['Pathogen']
    assert 'participants were enrolled' in top['IndivSpecies']


def test_background_and_references_rank_low_or_not_at_all():
    hits = search(PAPER)
    assert all(h['section'] != 'References' for field in hits.values() for h in field)
    assert hits['Biomarker'][0]['section'] != 'Introduction'


def test_retry_offset_moves_targeted_fields_on():
    first = search(PAPER, ['Units'], 0)['Units']
    later = search(PAPER, ['Units'], 1)['Units']
    assert later[0] == first[1] and search(PAPER, ['Units'], 1)['AssayType'] == search(PAPER)['AssayType']
