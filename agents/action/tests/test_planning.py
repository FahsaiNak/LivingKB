import copy
import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agent import planning
from agent.ingestion_models import ExtractionPlan
from agent.models import KBChangeProposal
from test_extraction import extraction_case, PAPER
from test_ingestion_flow import ingestion_flow


def state(case):
    root, bundle, plan, record = case
    return {'handoff': bundle, 'screening': record, 'paper_text': PAPER,
            'source_verified': True, 'paper_path': str(root / 'record.json')}


def test_context_preserves_known_columns_and_separates_metadata(extraction_case):
    context = planning.build_context(state(extraction_case))
    source = context['sources'][0]
    assert source['fixed_fields']['IndivID'] == {'column': 'id'}
    assert source['fixed_fields']['TimeDays'] == {'column': 'hours'}
    assert source['fixed_fields']['BiomarkerQuantity'] == {'column': 'load'}
    assert source['individual_columns'] == {}
    assert context['metadata']['DOI'] == '10.1234/test'
    assert 'DOI' not in source['fixed_fields']
    assert context['schema']['field_definitions']['Units']


def test_prefill_supplies_missing_known_fields_without_replacing_model_claims(extraction_case):
    context = planning.build_context(state(extraction_case))
    values = copy.deepcopy(extraction_case[2])
    for name in ['IndivID', 'TimeDays', 'BiomarkerQuantity']:
        del values['fields'][name]
    values['artifact_sha256'] = ''
    proposal = KBChangeProposal(action='recruit', extraction_plan=values, confidence=.9, reasoning_summary='New data')
    fixed, errors = planning.prefill(proposal, context)
    assert not errors
    assert fixed.extraction_plan.artifact_sha256 == extraction_case[2]['artifact_sha256']
    assert fixed.extraction_plan.fields['TimeDays'].column == 'hours'
    proposal.extraction_plan.fields['Units'].value = 'unsupported units'
    fixed, _ = planning.prefill(proposal, context)
    assert fixed.extraction_plan.fields['Units'].value == 'unsupported units'


def test_prefill_does_not_pick_an_ambiguous_source(extraction_case):
    context = planning.build_context(state(extraction_case))
    source = copy.deepcopy(context['sources'][0])
    source['artifact_sha256'] = 'b' * 64
    context['sources'].append(source)
    proposal = KBChangeProposal(action='recruit', extraction_plan={**extraction_case[2], 'artifact_sha256':''},
                               confidence=.9, reasoning_summary='Choose source')
    _, errors = planning.prefill(proposal, context)
    assert errors and 'artifact_sha256' in errors[0]


def test_planning_prompt_includes_prior_plan_and_explorer_as_unverified_notes(ingestion_flow):
    flow = ingestion_flow
    proposer = flow.install([KBChangeProposal(action='recruit', extraction_plan=flow.plan,
                                             reasoning_summary='New data', confidence=.9)])[1]
    previous = KBChangeProposal(action='no_action', reasoning_summary='previous unique draft', confidence=.2)
    flow.mg.proposal_node({'paper_text': PAPER, 'screening': json.loads((flow.root/'record.json').read_text())['record'],
        'handoff': flow.bundle, 'source_verified':True, 'proposal': previous, 'attempt':1,
        'agent_feedback':['fields.Units: use the observed scale'],
        'messages':[AIMessage(content='explorer unique working note')]})
    prompt = proposer.prompts[0]
    assert 'previous unique draft' in prompt and 'explorer unique working note' in prompt
    assert 'unverified' in prompt.lower()
    assert 'OUTPUT JSON SCHEMA' in prompt and 'fixed_fields' in prompt
    assert 'fields.Units' in prompt


def test_complete_empty_target_context_skips_unnecessary_exploration(ingestion_flow):
    flow = ingestion_flow
    agent, _ = flow.install([KBChangeProposal(action='recruit', extraction_plan=flow.plan,
                                            reasoning_summary='New data', confidence=.9)])
    result = flow.rm.run_screened(flow.root, 'record.json')
    assert result.get('__interrupt__')
    assert not agent.seen
    assert len(result['application_plan']['operations']) == 4


def test_repeated_invalid_plan_stops_and_repairs_without_reexploration(ingestion_flow):
    flow = ingestion_flow
    flow.plan['fields']['Pathogen']['value'] = 'Invented'
    agent, proposer = flow.install([KBChangeProposal(action='recruit', extraction_plan=flow.plan,
                                                   reasoning_summary='Wrong', confidence=.9)])
    result = flow.rm.run_screened(flow.root, 'record.json')
    assert result['status'] == 'failed'
    assert len(proposer.prompts) == 2 and not agent.seen
    assert 'fields.Pathogen' in proposer.prompts[1]
    assert 'PREVIOUS PROPOSAL' in proposer.prompts[1]
    assert any('repeated' in e.lower() for e in result['failure'])


def test_verifier_receives_action_specific_obligations_and_schema(ingestion_flow, monkeypatch):
    from agent import verifier
    from agent.models import VerificationResult
    class Capture:
        prompt = None
        def invoke(self, prompt):
            self.prompt = prompt
            return VerificationResult(approved=True)
    capture = Capture()
    monkeypatch.setattr(verifier, 'verifier_structured', capture)
    proposal = KBChangeProposal(action='recruit', extraction_plan=ingestion_flow.plan,
                               reasoning_summary='New rows', confidence=.9)
    verifier.verify_proposal(PAPER, proposal, '{"row_count":0}', 'four candidate insert operations')
    assert 'RECRUIT' in capture.prompt and 'no existing target or old value is required' in capture.prompt
    assert 'Units' in capture.prompt and 'canonical' in capture.prompt.lower()
    assert 'four candidate insert operations' in capture.prompt
    assert "IndivID <- raw table column 'id'" in capture.prompt
    assert "BiomarkerQuantity <- raw table column 'load'" in capture.prompt
    assert 'Assess four scientific questions' in capture.prompt
    # Curator-approved and code-made decisions are warnings, not errors (Kissler2023 verifier rejection).
    assert 'CURATOR-APPROVED DECISIONS (report as warnings, never as errors)' in capture.prompt
    assert "'unstated'" in capture.prompt and 'describe the plot, not the data column' in capture.prompt
    assert 'Units <- paper constant' in capture.prompt


def test_all_independent_mapping_failures_are_reported_at_once(extraction_case):
    from agent.extraction import extract
    root, bundle, values, record = extraction_case
    values = copy.deepcopy(values)
    values['fields']['DOI'] = {'column':'doi'}
    values['fields']['Pathogen'] = {'column':'pathogen'}
    values['fields']['IndivID']['value_map'] = {'a':'a'}
    values['individual_columns'] = {'id':'id'}
    values['time_unit'] = 'days'
    values['time_quote'] = 'Viral load in copies/mL was sampled in hours since infection.'
    with pytest.raises(ValueError) as caught:
        extract(ExtractionPlan.model_validate(values), bundle, root, PAPER, record, [])
    message = str(caught.value)
    for path in ['fields.DOI', 'fields.Pathogen.column', 'fields.IndivID.value_map', 'individual_columns', 'time_unit']:
        assert path in message
    assert "['id', 'hours', 'load']" in message


def test_one_model_round_with_parallel_tools_is_counted_once(ingestion_flow):
    flow = ingestion_flow
    tool_calls = [{'name':'search_paper', 'args':{'query':'units'}, 'id':str(i), 'type':'tool_call'} for i in range(3)]
    assert flow.mg._tool_steps([HumanMessage(content='inspect'), AIMessage(content='',tool_calls=tool_calls)]) == 1


def test_prefill_preserves_conflicting_raw_mapping_for_rejection(extraction_case):
    from agent.extraction import extract
    root, bundle, values, record = extraction_case
    values = copy.deepcopy(values)
    values['fields']['TimeDays'] = {'column':'load'}
    proposal = KBChangeProposal(action='recruit', extraction_plan=values, confidence=.9, reasoning_summary='Wrong mapping')
    fixed, errors = planning.prefill(proposal, planning.build_context(state(extraction_case)))
    assert not errors and fixed.extraction_plan.fields['TimeDays'].column == 'load'
    with pytest.raises(ValueError, match='fields.TimeDays'):
        extract(fixed.extraction_plan, bundle, root, PAPER, record, [])


def test_narrow_table_decision_builds_the_existing_validated_plan(extraction_case):
    from agent.ingestion_models import TableDecision
    from agent.extraction import extract
    root, bundle, values, record = extraction_case
    semantics = {name: {'kind':'constant', **binding} for name, binding in values['fields'].items()
                 if name in {'Pathogen','IndivSpecies','AssayType','Biomarker','Units'}}
    decision = TableDecision.model_validate({'decision': {
        'action':'recruit','source_index':0,'study_id':'Test2026','semantic_fields':semantics,
        'time_unit':'hours','time_anchor':'infection','time_quote':PAPER,
        'reasoning_summary':'New source observations','confidence':.9}})
    context = planning.build_context(state(extraction_case))
    proposal = planning.assemble(decision, context)
    proposal, errors = planning.prefill(proposal, context)
    assert not errors and not proposal.changes and not proposal.target_rows
    assert 'DOI' not in proposal.extraction_plan.fields
    result = extract(proposal.extraction_plan,bundle,root,PAPER,record,[])
    assert len(result['rows']) == 4 and result['rows'][1]['TimeDays'] == '1'


def test_narrow_recruitment_cannot_omit_its_semantic_plan():
    from agent.ingestion_models import TableDecision
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        TableDecision.model_validate({'decision': {'action':'recruit', 'reasoning_summary':'New rows',
                                                   'confidence':1,'extraction_plan':None}})


def test_semantic_contract_tracks_the_shared_essential_fields():
    from agent.ingestion_models import SemanticFields
    from agent.columns import load_schema
    essential = {k for k,v in load_schema()['fields'].items() if v['tier'] == 'essential'}
    assert set(SemanticFields.model_fields) == essential - {'IndivID','TimeDays','BiomarkerQuantity','DOI'}


def test_narrow_manual_retirement_preserves_required_evidence_and_targets():
    from agent.ingestion_models import TableDecision
    decision = TableDecision.model_validate({'decision': {'action':'retire',
        'reasoning_summary':'Manual retirement review', 'confidence':.8,
        'source_quotes':['The source observations were withdrawn by their authors.'],
        'target_rows':[{'StudyID':'Example2026','GlobalIndivID':'Example2026_a','TimeDays':'0'}]}})
    proposal = planning.assemble(decision, {'sources':[]})
    assert proposal.action == 'retire' and len(proposal.evidence) == 1
    assert proposal.target_rows[0].match['GlobalIndivID'] == 'Example2026_a'


def test_identical_verifier_rejection_stops_without_reexploration(ingestion_flow, monkeypatch):
    from agent.models import VerificationResult
    flow = ingestion_flow
    agent, proposer = flow.install([KBChangeProposal(action='recruit', extraction_plan=flow.plan,
                                                   reasoning_summary='New data', confidence=.9)])
    calls = []
    def reject(**kwargs):
        calls.append(kwargs)
        return VerificationResult(approved=False, errors=['Selected assay meaning is unsupported'])
    monkeypatch.setattr(flow.mg,'verify_proposal',reject)
    result = flow.rm.run_screened(flow.root,'record.json')
    assert result['status'] == 'failed' and not agent.seen
    assert len(proposer.prompts) == 2 and len(calls) == 1
    assert any('assay' in error for error in result['failure'])


def test_no_action_verifier_gets_actual_target_coverage(ingestion_flow, monkeypatch):
    import pandas as pd
    from agent.ingestion_models import ExtractionPlan
    from agent.extraction import extract
    from agent.models import VerificationResult
    flow = ingestion_flow
    record = json.loads((flow.root/'record.json').read_text())['record']
    rows = extract(ExtractionPlan.model_validate(flow.plan),flow.bundle,flow.root,PAPER,record,[])['rows']
    pd.DataFrame(rows).to_csv(flow.target,index=False)
    captured = {}
    def verify(**kwargs):
        captured.update(kwargs)
        return VerificationResult(approved=True)
    monkeypatch.setattr(flow.mg,'verify_proposal',verify)
    flow.install([KBChangeProposal(action='no_action',reasoning_summary='Observations already present',confidence=.9)])
    flow.rm.run_screened(flow.root,'record.json')
    supplied = json.loads(captured['current_records'])
    assert supplied['target_row_count'] == 4
    assert supplied['matching_row_count'] == 4
    assert supplied['matching_rows_sample'][0]['BiomarkerQuantity'] == '12'


def test_graph_uses_narrow_decision_and_code_supplies_the_complete_plan(ingestion_flow, monkeypatch):
    from agent.ingestion_models import TableDecision
    flow = ingestion_flow
    semantic_names = {'Pathogen','IndivSpecies','AssayType','Biomarker','Units'}
    semantics = {name: {'kind':'constant',**binding} for name,binding in flow.plan['fields'].items()
                 if name in semantic_names}
    decision = TableDecision.model_validate({'decision': {'action':'recruit','source_index':0,
        'study_id':'Test2026','semantic_fields':semantics,'time_unit':'hours','time_anchor':'infection',
        'time_quote':PAPER,'reasoning_summary':'New observations','confidence':.9}})
    class Narrow:
        def invoke(self, prompt): return decision
    class WrongRoute:
        def invoke(self, prompt): pytest.fail('Verified source sent to broad legacy proposal model')
    monkeypatch.setattr(flow.mg,'table_llm',Narrow())
    monkeypatch.setattr(flow.mg,'proposal_llm',WrongRoute())
    result = flow.rm.run_screened(flow.root,'record.json')
    assert result.get('__interrupt__') and len(result['application_plan']['operations']) == 4
    assert result['proposal'].study_id == result['planning_context']['metadata']['study_id']
    assert result['proposal'].study_id.startswith('opkc_')
    assert result['proposal'].source_doi == '10.1234/test'
    assert result['proposal'].extraction_plan.fields['TimeDays'].column == 'hours'


def test_unparsable_verifier_output_fails_cleanly_instead_of_crashing(ingestion_flow, monkeypatch):
    from langchain_core.exceptions import OutputParserException
    flow = ingestion_flow
    flow.install([KBChangeProposal(action='recruit', extraction_plan=flow.plan, reasoning_summary='New data', confidence=.9)])
    def empty(**kwargs):
        raise OutputParserException('Invalid json output: ')
    monkeypatch.setattr(flow.mg, 'verify_proposal', empty)
    result = flow.rm.run_screened(flow.root, 'record.json')
    assert result['status'] == 'failed'
    assert any('Verifier returned no usable output' in e for e in result['failure'])


def test_gpt_oss_gets_low_reasoning_and_more_output_room(monkeypatch):
    from agent import llm, settings
    monkeypatch.setattr(settings, 'model_name', lambda role='main': 'gpt-oss:20b')
    monkeypatch.setattr(settings, 'provider', lambda role='main': 'ollama')
    model = llm.make_chat_model('verifier')
    assert model.reasoning == 'low' and model.num_predict >= 4096


def test_verifier_errors_restating_approved_decisions_become_warnings():
    from agent.models import VerificationResult
    from maintain_graph import downgrade_restated_errors
    warnings = ["time unit 'days' inferred from day-offset values in 'Time'; the paper does not state it -- confirm before approving",
                '237 of 904 values are Ct 47, likely the assay no-detection value, but no source states it.']
    result = VerificationResult(approved=False, errors=[
        "Field 'TimeDays': the time anchor is marked as 'unstated' and the only evidence is the table header",
        "Time unit 'days' was inferred from the numeric values in the 'Time' column.",
        'The extraction report notes that 237 of 904 Ct values are 47, which is likely the no-detection value.',
        "Field 'Biomarker': the quote is a calibration heading, not evidence for pathogen load."])
    out = downgrade_restated_errors(result, warnings)
    assert out.errors == ["Field 'Biomarker': the quote is a calibration heading, not evidence for pathogen load."]
    assert out.approved is False and sum(w.startswith('(restated by the verifier)') for w in out.warnings) == 3
    wrong_anchor = VerificationResult(approved=False, errors=['The time anchor is a vaccine booster dose, not infection-related.'])
    assert downgrade_restated_errors(wrong_anchor, warnings).errors == wrong_anchor.errors
    only = downgrade_restated_errors(VerificationResult(approved=False, errors=["anchor 'unstated'"]), [])
    assert only.approved is True and not only.errors


def test_partial_mapper_repair_is_kept(monkeypatch):
    import agent.mapper as mapper
    from agent.planning import _amend_mapping
    repaired = {'bindings': {'AssayType': {'value': 'RT-PCR', 'quote': 'Samples were tested by RT-PCR.'}}}
    monkeypatch.setattr(mapper, 'map_source', lambda *a, **k: {
        'status': 'needs_mapping', 'context': repaired, 'issues': ['fields.Units: quote does not state the value'],
        'changes': [{'field': '*'}], 'method': 'deterministic'})
    candidate = {'extraction_context': {'bindings': {}}, 'extraction_readiness': {'status': 'needs_mapping', 'issues': ['a', 'b']}}
    _amend_mapping(candidate, {}, {'mapper_complete': lambda *a: {}})
    assert candidate['extraction_context'] == repaired
    assert candidate['extraction_readiness']['issues'] == ['fields.Units: quote does not state the value']


def test_planner_options_use_the_mapper_amended_quotes():
    from agent.evidence import semantic_options
    paper = ('This work was approved as research not involving human subjects by the board. '
             'Informed consent was obtained from all human participants in the study.')
    old = {'bindings': {'IndivSpecies': {'value': 'Human', 'scope': 'selected_source',
                                         'quote': 'This work was approved as research not involving human subjects by the board.'}}}
    new = {'bindings': {'IndivSpecies': {'value': 'Human', 'scope': 'selected_source',
                                         'quote': 'Informed consent was obtained from all human participants in the study.'}}}
    options = semantic_options(paper, {'extraction_context': new}, {'extraction_context': old})
    assert options['IndivSpecies'] == [{'value': 'Human', 'quote': new['bindings']['IndivSpecies']['quote']}]


def test_time_options_read_a_t_since_header():
    from agent.evidence import time_options
    [option] = time_options('No time phrase.', {'time': 't_since_first_pos'})
    assert (option['time_unit'], option['time_anchor'], option['time_quote_source']) == ('days', 'first pos', 'table_header')


def test_unapproved_with_only_restated_warnings_is_approved():
    """Ke2022 in opkc_digested_2026-11-23: the verifier said 'not approved' with no errors, citing only
    the Ct-47, inferred-days and unstated-anchor decisions the report already flags."""
    from agent.models import VerificationResult
    from maintain_graph import downgrade_restated_errors
    report = ["237 of 904 values are Ct 47, likely the assay's no-detection value, but no source states it. "
              "They are extracted as measured values with BelowLOD unknown; confirm before approving.",
              "time unit 'days' inferred from day-offset values in 'Time'; the paper does not state it -- confirm before approving",
              "time reference event not stated in the paper; TimeDays keeps the raw 'Time' values"]
    said = VerificationResult(approved=False, errors=[], warnings=[
        'The extraction report indicates that 237 of the 904 Ct values are 47, which is likely the assay no-detection '
        'threshold. The source paper does not explicitly state that a Ct of 47 corresponds to below-limit-of-detection.',
        'The time unit for the Time column is inferred as days because the values are whole-number offsets.',
        'The time reference event for the TimeDays column is marked as unstated because the paper does not specify '
        'what the day-offsets are relative to.'])
    assert downgrade_restated_errors(said, report).approved is True
    real = said.model_copy(update={'warnings': said.warnings + ['The Biomarker quote is a reference-list citation.']})
    assert downgrade_restated_errors(real, report).approved is False
    # a topic the report does not flag is a real objection
    assert downgrade_restated_errors(said, report[1:]).approved is False


def test_identical_series_in_two_files_is_one_stream():
    from agent.planning import same_series
    def src(sid, fingerprint, numeric, measurement='Saliva_Ct'):
        return {'source_mapping_id': sid, 'file': sid + '.csv', 'sheet': None,
                'extraction_readiness': {'status': 'ready'},
                'fixed_fields': {'BiomarkerQuantity': {'column': measurement}},
                'table_profile': {'series_sha256': fingerprint, 'measurement_summary': {'numeric_count': numeric}}}
    xlsx, csv, nasal = src('xlsx', 'A', 900), src('csv', 'A', 900), src('nasal', 'B', 800, 'Nasal_CN')
    kept = same_series([csv, xlsx, nasal])
    assert [s['source_mapping_id'] for s in kept] in (['csv', 'nasal'], ['xlsx', 'nasal'])
    dropped = [d['source_mapping_id'] for s in kept for d in s.get('duplicate_sources', [])]
    assert len(dropped) == 1 and dropped[0] in ('csv', 'xlsx')


def test_series_fingerprint_ignores_number_formatting():
    from agent.planning import _canonical_cell
    assert _canonical_cell('25.0') == _canonical_cell('25') and _canonical_cell(' a ') == 'a'


def test_distinguishing_columns_single_and_pair():
    from agent.planning import distinguishing_columns
    cols = {'individual_id': 'id', 'time': 't', 'measurement': 'ct'}
    header = ['id', 't', 'ct', 'gene', 'swab', 'row']
    rows = [['1', '0', '30', 'N', 'Dry', '1'], ['1', '0', '31', 'S', 'Dry', '2'],
            ['1', '0', '29', 'N', 'VTM', '3'], ['1', '0', '28', 'S', 'VTM', '4'],
            ['2', '1', '25', 'N', 'Dry', '5'], ['2', '1', '26', 'S', 'Dry', '6']]
    found = [c['column'] for c in distinguishing_columns(header, rows, cols)]
    assert sorted(found) == ['gene', 'swab']        # neither alone separates person 1 day 0; the pair does
    single = [r[:4] for r in rows[4:]] + [['3', '0', '20', 'N'], ['3', '0', '21', 'S']]
    assert [c['column'] for c in distinguishing_columns(header[:4], single, cols)] == ['gene']
    assert distinguishing_columns(header[:3], [['1', '0', '30'], ['1', '1', '31']], cols) == []   # no repeats


def test_model_choice_binds_fields_and_replicates():
    from agent.planning import choose_row_distinctions
    seen = {}
    def complete(system, user, schema):
        seen['schema'] = schema
        return {'gene': 'AssayTargets', 'swab': 'replicate', 'bogus': 'x'}
    out = choose_row_distinctions([{'column': 'gene', 'values': ['N', 'S']}, {'column': 'swab', 'values': ['L', 'R']}],
                                  'ct', 'SARS-CoV-2', complete)
    assert out == {'gene': 'AssayTargets', 'swab': 'replicate'}
    assert seen['schema']['properties']['gene']['enum'][-1] == 'replicate'


def test_text_column_preferred_over_its_numeric_code():
    from agent.planning import distinguishing_columns
    cols = {'individual_id': 'id', 'time': 't', 'measurement': 'ct'}
    header = ['id', 't', 'ct', 'swab_num', 'swab']
    rows = [['1', '0', '30', '0', 'Dry'], ['1', '0', '31', '1', 'VTM'], ['2', '0', '25', '0', 'Dry'], ['2', '0', '26', '1', 'VTM']]
    assert [c['column'] for c in distinguishing_columns(header, rows, cols)] == ['swab']


def test_row_distinction_column_replaces_a_constant_for_the_same_field():
    from agent.ingestion_models import FieldBinding
    fields = {'SampleSource': FieldBinding(value='oropharyngeal swab', quote='q')}
    for column, field in {'Swab_ID': 'SampleSource'}.items():
        if field not in fields or fields[field].column is None:
            fields[field] = FieldBinding(column=column)
    assert fields['SampleSource'].column == 'Swab_ID'


def test_unconverted_values_keep_their_raw_units():
    from agent.planning import _units_follow_raw
    from agent.ingestion_models import FieldBinding
    fields = {'Units': FieldBinding(value='copies/mL', quote='q'), 'BiomarkerQuantity': FieldBinding(column='vir')}
    context = {'semantic_evidence_options': {'Units': [{'value': 'log10(copies/mL)', 'quote': 'viremia in log10 copies per mL'}]}}
    _units_follow_raw(fields, {'raw_units': 'log-10 copies/ml', 'raw_scale': 'log10'}, context)
    assert fields['Units'].value == 'log10(copies/mL)'   # 'log-10 copies/ml' is log10 copies per mL
    _units_follow_raw(fields, {'raw_units': 'log10 copies per mL'}, context)
    assert fields['Units'].value == 'log10(copies/mL)' and fields['Units'].quote == 'viremia in log10 copies per mL'
    converted = {'Units': FieldBinding(value='copies/mL', quote='q'), 'BiomarkerQuantity': FieldBinding(column='vir', transform='log10')}
    _units_follow_raw(converted, {'raw_units': 'log10 copies per mL'}, context)
    assert converted['Units'].value == 'copies/mL'   # a declared conversion is left to its own checks

    # No separate Units evidence option, but the source contract records a log10 raw scale: an
    # unconverted quantity must keep the raw log10 units (s41564-024 / elife.92606 baseline), carried
    # by the source_context's own units quote rather than left as linear 'copies/mL'.
    no_option = {'Units': FieldBinding(value='copies/mL', quote='q'), 'BiomarkerQuantity': FieldBinding(column='vir')}
    _units_follow_raw(no_option, {'raw_units': 'log10 copies per mL', 'raw_scale': 'log10',
                                  'raw_units_quote': 'viremia reported as log10 copies per mL'}, {})
    assert no_option['Units'].value == 'log10(copies/mL)'
    assert no_option['Units'].quote == 'viremia reported as log10 copies per mL'
    # A linear raw scale with no option is left for the normal checks (no forcing).
    linear = {'Units': FieldBinding(value='copies/mL', quote='q'), 'BiomarkerQuantity': FieldBinding(column='vir')}
    _units_follow_raw(linear, {'raw_units': 'GE/mL', 'raw_scale': 'linear'}, {})
    assert linear['Units'].value == 'copies/mL'


def test_molecular_measurement_assay_overrides_an_antigen_pick():
    # A log10-copies viremia measurement bound to an antigen test (elife.92606 mapper error) is
    # corrected to the RT-qPCR candidate the paper itself supplies.
    from agent.planning import _assay_follows_measurement
    from agent.ingestion_models import FieldBinding
    fields = {'AssayType': FieldBinding(value='Antigen', quote='positive dengue NS1 antigen test')}
    context = {'semantic_evidence_options': {'AssayType': [
        {'value': 'RT-qPCR', 'quote': 'viremia was quantified by reverse-transcription PCR'}]}}
    _assay_follows_measurement(fields, {'raw_units': 'log10 copies per mL', 'raw_scale': 'log10'}, context)
    assert fields['AssayType'].value == 'RT-qPCR'
    # No PCR candidate available: the binding is left for the verifier to block (no silent guess).
    none_avail = {'AssayType': FieldBinding(value='Antigen', quote='NS1 antigen test')}
    _assay_follows_measurement(none_avail, {'raw_units': 'Ct', 'raw_scale': 'cycle_threshold'},
                               {'semantic_evidence_options': {'AssayType': []}})
    assert none_avail['AssayType'].value == 'Antigen'
    # A genuinely linear (non-molecular) measurement leaves an antigen/ELISA assay untouched.
    ser = {'AssayType': FieldBinding(value='ELISA', quote='antibody titres by ELISA')}
    _assay_follows_measurement(ser, {'raw_units': 'OD', 'raw_scale': 'linear'}, context)
    assert ser['AssayType'].value == 'ELISA'


def test_target_codes_map_only_when_they_contain_a_named_target():
    from agent.planning import target_names
    paper = 'Viral RNA was extracted. ORF1ab, N, and S gene Ct values were used for this analysis.'
    mapping, quote = target_names(['ct_value', 'ct_n_gene', 'ct_s_gene'], paper)
    assert mapping == {'ct_value': 'ct_value', 'ct_n_gene': 'N', 'ct_s_gene': 'S'}
    assert quote.startswith('ORF1ab, N, and S gene')
    assert target_names(['Dry', 'VTM'], paper) == ({}, '')


def test_constant_is_recovered_to_the_value_its_quote_supports():
    """A mis-stated semantic constant is corrected to the single canonical value its own quote
    names (the dengue failure), instead of being rejected for inventing a value."""
    from agent.ingestion_models import FieldBinding
    from agent.planning import _recover_constants_from_quotes
    fields = {'Units': FieldBinding(value='log10(copies/mL)',
                                    quote='viral RNA load was quantified in genome equivalents per ml of plasma')}
    _recover_constants_from_quotes(fields)
    assert fields['Units'].value == 'copies/mL'


def test_recovery_leaves_a_supported_value_and_a_column_binding_untouched():
    from agent.ingestion_models import FieldBinding
    from agent.planning import _recover_constants_from_quotes
    fields = {'AssayType': FieldBinding(value='RT-qPCR', quote='Ct values from RT-qPCR'),
              'SampleSource': FieldBinding(column='specimen', quote='')}
    _recover_constants_from_quotes(fields)
    assert fields['AssayType'].value == 'RT-qPCR'          # already supported: unchanged
    assert fields['SampleSource'].column == 'specimen' and fields['SampleSource'].value is None


def test_recovery_does_not_guess_when_the_quote_is_ambiguous():
    """When a quote names more than one canonical value for a field, recovery leaves the binding
    for the model/verifier rather than guessing (the jcm paper's 'saliva and nasal swabs')."""
    from agent.evidence import canonical_from_quote
    from agent.ingestion_models import FieldBinding
    from agent.planning import _recover_constants_from_quotes
    quote = 'paired saliva samples and nasal swabs were collected daily'
    assert canonical_from_quote('SampleSource', quote) is None
    # An unrecoverable, unsupported value is left as-is (validation still flags it, with a hint).
    fields = {'SampleSource': FieldBinding(value='milk', quote=quote)}
    _recover_constants_from_quotes(fields)
    assert fields['SampleSource'].value == 'milk'


def test_constant_recovery_runs_twice_so_a_recoverable_value_is_fixed_once():
    """Recovery is idempotent: applying it twice (as assemble does, before and after merging the
    screened/Mapper contract bindings) yields the same corrected value."""
    from agent.ingestion_models import FieldBinding
    from agent.planning import _recover_constants_from_quotes
    fields = {'Units': FieldBinding(value='log10(copies/mL)',
                                    quote='viraemia reported as copies per mL of plasma')}
    _recover_constants_from_quotes(fields)
    _recover_constants_from_quotes(fields)
    assert fields['Units'].value == 'copies/mL'


def test_lenient_does_not_demote_a_real_specimen_contradiction():
    """Under lenient extraction a SOFT specimen note is demoted, but a wrong-column / mixed-column /
    code-in-SampleSource objection stays an error (it would corrupt the KB). PLATCOV + cows regression."""
    from agent.models import VerificationResult
    from maintain_graph import downgrade_restated_errors
    real = VerificationResult(approved=False, errors=[
        'SampleSource is incorrectly bound to the raw Site column, which conflicts with the paper',
        'the binding claims a single uniform sample source while the data show multiple distinct sample types'])
    out = downgrade_restated_errors(real, [], lenient=True)
    assert out.errors == real.errors and out.approved is False   # both still block

    soft = VerificationResult(approved=False, errors=[
        'the SampleSource quote names the measurement rather than the specimen site'])
    out2 = downgrade_restated_errors(soft, [], lenient=True)
    assert out2.errors == [] and any('restated by the verifier' in w for w in out2.warnings)


def test_unstated_time_anchor_objection_demotes_when_the_report_flagged_it():
    """A verifier calling a missing/unstated time anchor a 'concrete error' is demoted when the
    extraction report already warned the anchor is unstated (jcm.01785-21 regression). A genuinely
    wrong anchor still blocks because the report would not have warned about it."""
    from agent.models import VerificationResult
    from maintain_graph import downgrade_restated_errors
    report_warnings = ["time reference event not stated in the paper; TimeDays keeps the raw "
                       "'Days Post-Enrollment' values"]
    objection = VerificationResult(approved=False, errors=[
        "TimeDays anchor: the paper never specifies a reference event for Days Post-Enrollment; "
        "a missing time-anchor is a concrete error."])
    out = downgrade_restated_errors(objection, report_warnings, lenient=True)
    assert out.errors == [] and out.approved is True

    # No report warning about the anchor -> a wrong-anchor objection still blocks.
    wrong = VerificationResult(approved=False, errors=[
        "The time anchor is a vaccine booster dose, not infection-related."])
    assert downgrade_restated_errors(wrong, [], lenient=True).errors == wrong.errors
