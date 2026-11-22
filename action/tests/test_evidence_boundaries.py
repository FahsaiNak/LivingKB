from agent import checks


def test_real_prefix_with_invented_suffix_is_not_evidence():
    paper = 'Viral load was measured daily by RT-PCR in 40 participants using a nasal swab.'
    quote = paper[:-1] + ' fake suffix.'
    assert not checks.quote_in_paper(quote, paper)


def test_schema_guidance_is_never_observation_evidence():
    record = {'tool_log': [{'id': 'guide', 'tool': 'schema_vocabulary', 'result': {'Units': 'Ct'}},
                           {'id': 'peek', 'tool': 'peek_table', 'result': {'head': [['id', 'value']]}},
                           {'id': 'error', 'tool': 'peek_table', 'result': {'error': 'missing'}}]}
    assert checks.valid_tool_ids(record) == {'peek'}
