"""Field evidence must be an exact quote of the paper or of the tool result it cites."""
from core.inspection import field_evidence_ok

PAPER = {'text': 'Participants had serial RT-PCR swabs from the last negative test through the first positive test.'}
TABLE = {'id': 'locator-1', 'tool': 'verify_data_access', 'result': {
    'status': 'verified', 'columns': {'individual_id': 'id', 'time': 't', 'measurement': 'ct_value'},
    'location': {'file': 'p/data/' + 'ab' * 32 + '-processed-data.rds'},
    'preview': [['id', 't', 'ct_value', 'swab_type'], ['1', '-7', '40', 'Dry'], ['1', '0', '25.0', 'Dry']]}}
LOG = [TABLE]


def ok(quote, ref='locator-1'):
    return field_evidence_ok([{'quote': quote, 'tool_call_id': ref}], PAPER, LOG)


def test_single_letter_header_of_the_cited_table_is_evidence():
    assert ok('t') and ok('id') and ok('ct_value')


def test_short_quote_inside_other_text_is_not_evidence():
    assert not ok('rds')        # only inside the file path
    assert not ok('swab')       # only inside the header 'swab_type'
    assert not ok('x')


def test_long_quotes_may_be_part_of_the_tool_text_and_paper_quotes_are_unchanged():
    long_log = [{'id': 'reader-1', 'tool': 'read_required_context',
                 'result': {'snippets': {'TimeDays': [{'quote': 'Swabs were taken through the first positive test and after.'}]}}}]
    assert field_evidence_ok([{'quote': 'through the first positive test', 'tool_call_id': 'reader-1'}], PAPER, long_log)
    assert field_evidence_ok([{'quote': 'from the last negative test through the first positive test'}], PAPER, LOG)
    assert not field_evidence_ok([{'quote': 'RT-PCR'}], PAPER, LOG)   # paper quotes still need 12+ characters


def test_one_bad_item_or_unknown_tool_reference_rejects_the_field():
    assert not field_evidence_ok([{'quote': 't', 'tool_call_id': 'locator-1'},
                                  {'quote': 'rds', 'tool_call_id': 'locator-1'}], PAPER, LOG)
    assert not ok('t', ref='locator-9')
    assert not ok('   ')


def test_screening_prefers_the_offset_column_over_dates():
    from core.data_access import _prefer_offset_time
    head = [['id', 'swab_date', 'ct_value', 't_since_first_pos'], ['1', '2022-02-10', '40', '-7'],
            ['1', '2022-02-17', '25', '0'], ['2', '2022-03-01', '30', '0'], ['2', '2022-03-04', '20', '3']]
    columns, change = _prefer_offset_time(head, {'individual_id': 'id', 'time': 'swab_date', 'measurement': 'ct_value'})
    assert columns['time'] == 't_since_first_pos' and change['anchor'] == 'first positive test'
