import json
"""Mapper: amend one source's interpretation; candidates are offered, never auto-selected."""
import copy

from agent.mapper import candidate_quotes, map_source

PAPER = ('Ferret infection cohort. Each ferret was inoculated intranasally with influenza virus. Nasal washes were collected daily. '
         'This work was approved as research not involving human subjects. '
         'Viral RNA was quantified by RT-PCR and reported in copies/mL. '
         'Samples were taken in hours since infection for each ferret.')


def context(**changes):
    c = {'cohort': 'Ferret infection cohort', 'cohort_quote': 'Ferret infection cohort. Each ferret was inoculated intranasally',
         'origin': 'primary', 'source_doi': '10.1234/test', 'raw_scale': 'linear', 'raw_units': 'copies/mL',
         'time_unit': 'hours', 'time_anchor': 'infection', 'time_quote': 'Samples were taken in hours since infection for each ferret.',
         'issues': [], 'bindings': {
             'Pathogen': {'value': 'Influenza', 'quote': 'Each ferret was inoculated intranasally with influenza virus.', 'scope': 'current_cohort'},
             'IndivSpecies': {'value': 'Ferret', 'quote': 'Each ferret was inoculated intranasally with influenza virus.', 'scope': 'current_cohort'},
             'AssayType': {'value': 'RT-PCR', 'quote': 'Viral RNA was quantified by RT-PCR and reported in copies/mL.', 'scope': 'current_cohort'},
             'Biomarker': {'value': 'Viral RNA', 'quote': 'Viral RNA was quantified by RT-PCR and reported in copies/mL.', 'scope': 'current_cohort'},
             'Units': {'value': 'copies/mL', 'quote': 'Viral RNA was quantified by RT-PCR and reported in copies/mL.', 'scope': 'current_cohort'},
             'SampleSource': {'value': 'nasal', 'quote': 'Nasal washes were collected daily.', 'scope': 'current_cohort'}}}
    c.update(changes)
    return c


SOURCE = {'columns': {'individual_id': 'ferret', 'time': 'hours', 'measurement': 'load'}}


def test_negated_sentences_are_not_candidates():
    quotes = [c['quote'] for c in candidate_quotes(PAPER).get('IndivSpecies', [])]
    assert not any('not involving human' in q for q in quotes)


def test_without_a_model_nothing_is_changed_or_guessed():
    bad = context(); bad['bindings']['Units'] = {'value': 'PFU/mL', 'quote': 'Nasal washes were collected daily.', 'scope': 'current_cohort'}
    out = map_source(bad, SOURCE, PAPER)
    assert out['status'] == 'needs_mapping' and out['method'] == 'unchanged' and not out['changes']


def test_deterministic_repair_fixes_quotes_without_a_model():
    bad = context(); bad['bindings']['Pathogen']['quote'] = 'Nasal washes were collected daily.'
    out = map_source(bad, SOURCE, PAPER)
    assert out['status'] == 'ready' and out['method'] == 'deterministic'
    assert 'influenza' in out['context']['bindings']['Pathogen']['quote'].lower()


def test_model_amendment_is_kept_only_when_the_shared_check_improves():
    bad = context(); bad['bindings']['Units'] = {'value': 'PFU/mL', 'quote': 'Nasal washes were collected daily.', 'scope': 'current_cohort'}
    fixed = context()
    calls = []
    def complete(system, user, schema):
        if schema.get('title') == 'CandidateChoice':   # the choice step: no candidate fits here
            return {f: -1 for f in schema['required']}
        calls.append(schema['properties']['bindings']['required'])
        return copy.deepcopy(fixed)
    out = map_source(bad, SOURCE, PAPER, complete=complete)
    assert out['status'] == 'ready' and out['method'] == 'model' and len(calls) == 1
    assert out['changes'][-1]['before']['bindings']['Units']['value'] == 'PFU/mL'
    worse = map_source(bad, SOURCE, PAPER, complete=lambda *a: {'bindings': {}})
    assert worse['status'] == 'needs_mapping' and worse['method'] == 'unchanged'


def test_planning_amends_a_needs_mapping_source_and_keeps_the_change_for_review():
    from agent.planning import _amend_mapping
    bad = context(); bad['bindings']['Units'] = {'value': 'PFU/mL', 'quote': 'Nasal washes were collected daily.', 'scope': 'current_cohort'}
    candidate = {'extraction_context': bad, 'extraction_readiness': {'status': 'needs_mapping', 'issues': ['x']}}
    state = {'paper_text': PAPER, 'mapper_complete': lambda *a: copy.deepcopy(context())}
    _amend_mapping(candidate, SOURCE, state)
    assert candidate['extraction_readiness'] == {'status': 'ready', 'issues': [], 'amended_by': 'mapper'}
    assert candidate['mapping_amendment']['status'] == 'ready' and candidate['mapping_amendment']['changes']
    assert candidate['extraction_context']['bindings']['Units']['quote'].startswith('Viral RNA')


def test_failed_or_disabled_mapper_leaves_the_source_needs_mapping():
    from agent.planning import _amend_mapping
    bad = context(); bad['bindings']['Units'] = {'value': 'PFU/mL', 'quote': 'Nasal washes were collected daily.', 'scope': 'current_cohort'}
    candidate = {'extraction_context': bad, 'extraction_readiness': {'status': 'needs_mapping', 'issues': ['x']}}
    _amend_mapping(candidate, SOURCE, {'paper_text': PAPER})            # KB_MAPPER=off in tests
    assert 'mapping_amendment' not in candidate and candidate['extraction_readiness']['status'] == 'needs_mapping'
    def boom(*a):
        raise RuntimeError('model down')
    _amend_mapping(candidate, SOURCE, {'paper_text': PAPER, 'mapper_complete': boom})
    assert candidate['mapping_amendment']['status'] == 'failed' and candidate['extraction_readiness']['status'] == 'needs_mapping'


def test_time_candidates_drop_dosing_sentences_and_offer_the_unstated_fallback():
    from agent.mapper import time_candidates
    paper = ('Participants were tested 7 days after an additional Pfizer dose. '
             'Swabs were collected 3 days after symptom onset and daily thereafter.')
    found = time_candidates(paper, {'time': 'TestDateIndex'})
    anchors = [c['time_anchor'] for c in found]
    assert not any('Pfizer' in a for a in anchors)
    assert any('symptom onset' in a for a in anchors)
    assert found[-1]['time_anchor'] == 'unstated' and found[-1]['time_quote'] == 'TestDateIndex'


def test_unstated_anchor_is_ready_only_when_it_cites_the_raw_time_header():
    from agents.common.interpretation import assess
    ok = context(time_anchor='unstated', time_quote='hours', time_quote_source='table_header')
    assert assess(ok, SOURCE, PAPER)['status'] == 'ready'
    bad = context(time_anchor='unstated')        # cites a paper sentence, not the header
    assert 'time_anchor: an unstated reference event must cite the raw time column header' in assess(bad, SOURCE, PAPER)['issues']


def test_mapping_amendment_is_part_of_review_and_printout(capsys):
    import maintain_graph
    import run_maintenance
    amendment = {'status': 'ready', 'method': 'model', 'issues_before': ['time_anchor: reference event is not stated in the time quote'],
                 'issues_after': [], 'changes': [{'field': '*', 'before': {'time_anchor': 'Day of infection peak', 'bindings': {}},
                                                    'after': {'time_anchor': 'unstated', 'bindings': {}}}]}
    state = {'planning_context': {'active_source_index': 0, 'sources': [{'mapping_amendment': amendment}]}}
    assert maintain_graph.mapping_amendment(state) == amendment
    assert maintain_graph.mapping_amendment({}) is None
    run_maintenance.print_mapping_amendment(amendment)
    out = capsys.readouterr().out
    assert 'MAPPER AMENDMENT' in out and "time_anchor: Day of infection peak -> unstated" in out


def test_raw_load_tables_are_extracted_before_derived_ones():
    from agent.planning import source_rank
    def src(measurement, file, ready=True, n=10):
        return {'fixed_fields': {'BiomarkerQuantity': {'column': measurement}}, 'file': file,
                'extraction_readiness': {'status': 'ready' if ready else 'needs_mapping'},
                'table_profile': {'measurement_summary': {'numeric_count': n}}}
    jones = [src('log10_viral_load', 'Culture_probability_data_wild_type.csv', n=900),
             src('log10Load', 'viral-load-with-negatives.tsv', n=50)]
    assert max(jones, key=source_rank)['file'] == 'viral-load-with-negatives.tsv'      # derived file loses
    baker = [src('IAV RT-qPCR Ct', 'x.xlsx', n=40), src('IAV RT-qPCR Ct', 'y.xlsx', n=400)]
    assert max(baker, key=source_rank) is baker[1]                                     # more observations first
    assert max([src('Ct', 'a.csv', ready=False, n=999), src('Ct', 'b.csv', n=5)], key=source_rank)['file'] == 'b.csv'


def test_unmapped_sources_are_reported_and_removed_once_mapped(tmp_path):
    import json
    import run_maintenance
    (tmp_path / 'reports').mkdir()
    source = {'source_mapping_id': 'm1', 'file': 'p/data/x-raw.csv', 'sheet': None,
              'extraction_readiness': {'status': 'needs_mapping', 'issues': ['fields.AssayType: quote does not state the value']},
              'mapping_amendment': {'status': 'needs_mapping', 'method': 'unchanged',
                                    'issues_after': ['fields.AssayType: quote does not state the value']}}
    result = {'screening_dir': str(tmp_path), 'screening_key': '10.1/x', 'status': 'failed',
              'planning_context': {'active_source_index': 0, 'sources': [source]}}
    assert run_maintenance.record_mapping_task(result) == '10.1/x|m1'
    text = (tmp_path / 'reports/source_mapping_tasks.md').read_text()
    assert '1 selected data sources could not be mapped' in text and 'quote does not state the value' in text
    assert '--source-mapping-id' in text
    source['extraction_readiness'] = {'status': 'ready', 'issues': []}
    run_maintenance.record_mapping_task(result)
    assert json.loads((tmp_path / 'reports/source_mapping_tasks.json').read_text()) == {}


def test_review_markdown_is_readable_and_deduplicated(tmp_path):
    import json
    import run_maintenance
    proposal = {'decision': 'review_pending', 'screening_record_id': 'scr-x',
                'proposal': {'action': 'recruit', 'extraction_plan': {
                    'fields': {'IndivID': {'column': 'PersonID'}, 'Units': {'value': 'Ct', 'quote': 'Cycle threshold values were recorded.'}},
                    'time_unit': 'days', 'time_anchor': 'unstated', 'time_quote': 'TestDateIndex'}},
                'warnings': ["time unit 'days' inferred -- confirm before approving"],
                'verification': {'approved': True, 'errors': [], 'warnings': ["time unit 'days' inferred – confirm before approving"]},
                'application_plan': {'before_sha256': 'ab' * 32, 'operations': [
                    {'after': {'GlobalIndivID': 's_1', 'TimeDays': '0', 'BiomarkerQuantity': '40', 'BelowLOD': 'true', 'SampleID': ''}},
                    {'after': {'GlobalIndivID': 's_1', 'TimeDays': '1', 'BiomarkerQuantity': '25', 'SampleID': 's_1_1_1'}}]},
                'mapping_amendment': {'status': 'ready', 'method': 'deterministic', 'changes': [], 'issues_after': []}}
    path = tmp_path / 'p-review_pending.json'
    path.write_text(json.dumps(proposal))
    text = run_maintenance.write_review(path, 'kb-thread-1').read_text()
    assert '**2 rows** to add' in text and 'approve kb-thread-1' in text
    assert text.count("inferred") == 1                                   # dash variants deduplicated
    assert '| Units | value **Ct** | Cycle threshold values were recorded. |' in text
    assert '## Sample rows (2 of 2)' in text and 'via deterministic' in text



def test_review_goes_to_the_screening_runs_reports(tmp_path):
    import json
    import run_maintenance
    path = tmp_path / 'scr-x-1-failed.json'
    path.write_text(json.dumps({'decision': 'failed', 'proposal': {'action': 'recruit'}, 'verification': {}}))
    target = run_maintenance.write_review(path, screening_dir=tmp_path / 'run', paper_key='10.1038/s41564-022-01105-z')
    assert target == tmp_path / 'run/reports/action_reviews/10_1038_s41564_022_01105_z.md'
    assert 'Full proposal and exact diff' in target.read_text()


def test_action_tasks_lists_open_papers_and_keeps_ticks(tmp_path, monkeypatch):
    import json
    import review_report
    run = tmp_path / 'myrun'
    (run / 'reports').mkdir(parents=True)
    (run / 'p1').mkdir()
    (run / 'p1/screening.json').write_text(json.dumps({'record': {'paper': {'title': 'A study'}, 'data_access': {
        'sources': [{'location': {'sha256': 'a' * 64, 'file': 'p1/data/' + 'a' * 64 + '-raw.csv'}}]}}}))
    proposal = tmp_path / 'scr-p1-1-failed.json'
    proposal.write_text(json.dumps({'decision': 'failed', 'verification': None,
        'proposal': {'extraction_plan': {'artifact_sha256': 'a' * 64, 'fields': {'BiomarkerQuantity': {'column': 'ct'}}}},
        'failure': ['source_context: fields.AssayType: quote does not state the value',
                    '(restated by the verifier) unstated anchor'],
        'warnings': ['time reference event not stated in the paper']}))
    (run / 'reports/paper_status_index.json').write_text(json.dumps({'10.1/x': {
        'paper_id': 'p1', 'doi': '10.1/x', 'kb_thread_id': 't1', 'kb_proposal_path': str(proposal)}}))
    path = review_report.write_action_tasks(run)
    text = path.read_text()
    assert '1 papers need a decision from you (1 fix and re-run)' in text
    assert 'Assay: the quoted sentence does not state the value' in text and 'restated' not in text
    assert 'Source: `raw.csv`, measurement column `ct`' in text
    path.write_text(text.replace('- [ ] time reference event', '- [x] time reference event'))
    assert '- [x] time reference event not stated in the paper' in review_report.write_action_tasks(run).read_text()


def test_action_tasks_uses_the_attempts_latest_proposal(tmp_path):
    import json, os
    import review_report
    run = tmp_path / 'run'
    (run / 'reports').mkdir(parents=True)
    draft = tmp_path / 'scr-p1-ab-app1-candidate.json'
    draft.write_text(json.dumps({'decision': 'candidate'}))
    final = tmp_path / 'scr-p1-ab-app1-review_pending.json'
    final.write_text(json.dumps({'decision': 'review_pending', 'verification': {'approved': True}}))
    os.utime(draft, (1, 1))
    (run / 'reports/paper_status_index.json').write_text(json.dumps({'10.1/x': {
        'paper_id': 'p1', 'doi': '10.1/x', 'kb_thread_id': 't1', 'kb_proposal_path': str(draft)}}))
    text = review_report.write_action_tasks(run).read_text()
    assert '1 approve or reject' in text and 'approve t1' in text


def test_mapper_choice_copies_the_chosen_candidates_value_and_quote():
    from agent.mapper import pick_candidates
    paper = ('Daily nose and throat swabs were placed in viral transport medium for RT-PCR. '
             'Participants gave saliva samples on day one only.\n\n## References\nSavela ES saliva viral-load curves.')
    ctx = {'bindings': {'SampleSource': {'value': 'Upper respiratory tract swabs', 'quote': 'combined swab'}}}
    seen = {}
    def complete(system, user, schema):
        seen['options'] = json.loads(user)['fields']['SampleSource']
        return {'SampleSource': next(i for i, o in enumerate(seen['options']) if 'nose and throat' in o)}
    out, picked = pick_candidates(ctx, ['fields.SampleSource: quote does not state the value'], paper, complete)
    assert out['bindings']['SampleSource']['value'] == 'nose+throat'
    assert out['bindings']['SampleSource']['quote'].startswith('Daily nose and throat swabs')
    assert not any('Savela' in o for o in seen['options'])   # never the reference list


def test_action_tasks_lists_each_stream_of_a_paper(tmp_path):
    import json
    import review_report
    run = tmp_path / 'run'
    (run / 'reports/action_reviews').mkdir(parents=True)
    p1 = tmp_path / 'scr-p1-ab-a1-review_pending.json'
    p2 = tmp_path / 'scr-p1-ab-a2-failed.json'
    p1.write_text(json.dumps({'decision': 'review_pending', 'verification': {'approved': True}}))
    p2.write_text(json.dumps({'decision': 'failed', 'failure': ['x']}))
    for sid in ('s1aaaaaaa', 's2bbbbbbb'):
        (run / f'reports/action_reviews/10_1_x__{sid[:8]}.md').write_text('review')
    (run / 'reports/paper_status_index.json').write_text(json.dumps({'10.1/x': {
        'paper_id': 'p1', 'doi': '10.1/x', 'kb_thread_id': 't2', 'kb_proposal_path': str(p2),
        'processing_status': 'kb_agent_failed',
        'streams': {'s1aaaaaaa': {'processing_status': 'kb_review_pending', 'kb_thread_id': 't1', 'kb_proposal_path': str(p1)},
                    's2bbbbbbb': {'processing_status': 'kb_agent_failed', 'kb_thread_id': 't2', 'kb_proposal_path': str(p2)}}}}))
    text = review_report.write_action_tasks(run).read_text()
    assert '2 papers need a decision' in text and 'p1__s1aaaaaa' in text and 'p1__s2bbbbbb' in text
    assert 'approve t1' in text and '10_1_x__s1aaaaaa.md' in text
