import json
import re
import os
import sqlite3
import uuid
from pathlib import Path

from pydantic import ValidationError
from langchain_core.exceptions import OutputParserException

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
# >>> CHANGED: ChatOllama import removed; the model now comes from agent/llm.py
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from agent import application, corpus, extraction, planning, settings
from agent.evidence import source_view
from agent.checks import repair_proposal, validate
from agent.columns import normalize_proposal
from agent.database import apply_proposal, compact, kb_columns, select, load_kb
from agents.common.handoff import sha256
from agents.common import runtime
from agent.intake import proposal_links, screening_context
from agents.common import memory
from agent.llm import make_chat_model, structured   # >>> NEW
from agent.models import KBChangeProposal, ValidationResult
from agent.ingestion_models import TableDecision
from agent.prompts import PLANNING_CONTRACT, TABLE_DECISION_CONTRACT, SCREENING_NOTE, SYSTEM_PROMPT
from agent.state import AgentState
from agent.tools import TOOLS
from agent.verifier import verify_proposal

MODEL_NAME = settings.model_name()
MAX_TOOL_STEPS = runtime.load()['action']['max_tool_steps']   # tool rounds per attempt
PROPOSALS_DIR = Path(os.environ.get("KB_PROPOSALS_DIR", "data/proposals"))

# Bounded in-node retry when the model returns a malformed structured response
# (missing required fields / invalid JSON). A transient bad response recovers within
# the same attempt; a persistent failure still falls through to the clean-failure path.
PROPOSAL_TRIES = 3
RETRY_NUDGE = (
    "\n\nYour previous response was missing required fields or was not valid JSON. "
    "Return the COMPLETE response as ONE object with ALL required fields for the "
    "OUTPUT JSON SCHEMA above. Do not omit any required field.")


# A prior-attempt failure reason is worth showing the model on an informed retry ONLY when it is a
# concrete, deterministic, fixable blocker: a wrong/mixed/code column, a conflicting identity, a
# wrong measurement column, or a source/handoff mismatch. Verifier interpretation opinions (specimen
# wording, 'the quote does not explicitly state...', time-anchor philosophising) are NOT shown,
# because feeding those back makes the model abandon correct bindings, over-correct, or flip to a
# no_action with invented quotes -- which regressed H5N1 and jcm in the 12-05 run. Policy-acceptable
# items (unstated anchor, BelowLOD at the stated LOD) are also excluded: they are warnings, not fixes.
_ACTIONABLE_FAILURE = re.compile(
    r"(?i)duplicate or conflicting measurement identity|map it as sampleid|"
    r"holds identifier-like codes|holds calendar dates|could not be read as a day number|"
    r"no complete observations|measurement column is likely wrong|bind a raw column|"
    r"bundle source does not match|"
    r"numeric cells cannot represent|varies by row|wrong column|bound to the")
_OPINION_FAILURE = re.compile(
    r"(?i)does not explicitly (?:state|mention)|interpretation note|minor (?:semantic|inconsistency|"
    r"documentation)|should be (?:flagged|documented|noted|reviewed)|concrete scientific error|"
    r"must be recorded with belowlod|time anchor|reference event")


def _actionable_prior_failures(reasons):
    """Keep only concrete, deterministic blockers to show on an informed retry; drop verifier opinions
    and policy-acceptable items that destabilise a sound proposal when fed back (see note above)."""
    kept = []
    for r in reasons or []:
        text = str(r)
        if _ACTIONABLE_FAILURE.search(text) and not _OPINION_FAILURE.search(text):
            kept.append(text)
    return kept


# >>> CHANGED: was a hard-wired ChatOllama(...). Provider, model, key and URL now come from
# settings (KB_PROVIDER / KB_MODEL / agent/keys.py). The Ollama-only knobs (num_ctx, reasoning)
# are applied inside agent/llm.py. Names llm_with_tools / proposal_llm are kept: scripted.install() swaps them.
llm = make_chat_model("main")
llm_with_tools = llm.bind_tools(TOOLS)
proposal_llm = structured(llm, KBChangeProposal)
table_llm = structured(llm, TableDecision)
_default_table_llm = table_llm


def _paper_doi(state):
    record = state.get('screening') or {}
    return ((record.get('paper') or {}).get('doi')
            or (state.get('envelope') or {}).get('doi')
            or getattr(state.get('proposal'), 'source_doi', None))


def _memory_action_note(state) -> str:
    """Remembered human approve/reject decision for this paper's measurement stream, or ''."""
    try:
        path = memory.store_path()
    except Exception:
        return ''
    if path is None:
        return ''
    doi = _paper_doi(state)
    if not doi:
        return ''
    return memory.action_note(path, doi, state.get('source_mapping_id'))


def _screening_text(state) -> str:
    target = state.get("envelope") or state.get("screening")
    if state.get('handoff'):
        record = state.get('screening') or {}
        text = json.dumps({**{k: record.get(k) for k in ('record_id','necessary_fields','kb_match','decision')},
                           'paper': {k: (record.get('paper') or {}).get(k) for k in ('doi','title','content_hash')}})
    else:
        text = screening_context(target) if target else ""
    # Cross-source reference from the screening/retrieval stages (already-in-KB status,
    # canonical study_id, verified repository). Helps both the proposal and the verifier.
    record = state.get("screening") or {}
    doi = ((record.get("paper") or {}).get("doi")
           or (state.get("envelope") or {}).get("doi"))
    if doi:
        try:
            note = corpus.recommendation_note(doi)
            if note:
                text = (text + "\n\n" if text else "") + "CORPUS REFERENCE (screening + retrieval)\n" + note
        except Exception:
            pass
    if state.get('handoff'):
        bundle = state['handoff']
        text += '\n\nPORTABLE SOURCE BUNDLE:\n' + json.dumps({
            'record_id': bundle.get('record_id'), 'paper': bundle.get('paper'),
            'artifact_count': len(bundle.get('artifacts', [])), 'unresolved': bundle.get('unresolved', [])})
    text += '\nSource view: ' + ('verified complete paper' if state.get('source_verified') else 'limited screening quotes; automatic writes blocked')
    note = _memory_action_note(state)
    if note:
        text += '\n\n' + note + ('\nTreat this as human-provided context, not as source evidence; '
                                 'the human reviews the new proposal again.')
    return text


def _tool_steps(messages) -> int:
    """Actual model tool-request rounds since the last human message."""
    n = 0
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            break
        if getattr(m, 'type', None) == 'ai' and getattr(m, 'tool_calls', None):
            n += 1
    return n


# ==========================================================
# AGENT NODE (tool-using exploration)
# ==========================================================

def agent_node(state: AgentState):
    messages = state.get("messages") or []

    if not messages:
        context = _screening_text(state)
        known = planning.build_context(state)
        prior_failure = _actionable_prior_failures(state.get('prior_failure') or [])
        prior_failure_note = (
            "A DETERMINISTIC CHECK rejected a previous attempt on this paper for the reason(s) below. "
            "Use tools only to resolve THIS (e.g. confirm the correct measurement/identifier column); "
            "do not re-litigate bindings the reason does not mention:\n"
            + "\n".join(f"  - {r}" for r in prior_failure) + "\n\n"
        ) if prior_failure else ""
        prompt = (
            f"SOURCE PAPER EXCERPTS (complete source retained for search and validation)\n{source_view(state['paper_text'],limit=settings.paper_excerpt_chars())}\n\n"
            + prior_failure_note
            + (f"{SCREENING_NOTE}\n{context}\n\n" if context else "")
            + "KNOWN INPUTS (code-inspected target/schema and verified source mappings):\n"
            + json.dumps(known) + "\nUse tools only for unresolved evidence. Do not directly modify the database.\n"
        )
        messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
        if state.get('handoff') and known['coverage'].get('readiness') in {'needs_digitization','needs_source_bytes'}:
            return {'messages':messages,'planning_context':known}
        # Complete source inputs and an empty target need semantic interpretation,
        # not repeated per-individual database lookups. The proposer has the paper.
        if (state.get('source_verified') and known['kb']['row_count'] == 0
                and known['sources'] and all(source['complete_mapping'] for source in known['sources'])):
            return {'messages': messages, 'planning_context': known}
        response = llm_with_tools.invoke(messages)
        return {"messages": messages + [response], 'planning_context': known}

    # The model must see the tool results from earlier rounds.
    # (The previous version rebuilt a two-message prompt on every call, so
    # tool output never reached the model and it kept repeating tool calls.)
    return {"messages": [llm_with_tools.invoke(messages)]}


tool_node = ToolNode(TOOLS)


def route_after_agent(state: AgentState):
    if state.get('handoff') and (state.get('planning_context') or {}).get('coverage',{}).get('readiness') in {'needs_digitization','needs_source_bytes'}:
        return 'source_work'
    messages = state.get("messages") or []
    if not messages:
        return "proposal"
    if getattr(messages[-1], "tool_calls", None) and _tool_steps(messages) < MAX_TOOL_STEPS:
        return "tools"
    return "proposal"


# ==========================================================
# PROPOSAL NODE (structured output)
# ==========================================================

def proposal_node(state: AgentState):
    messages = state.get('messages') or []
    known = state.get('planning_context') or planning.build_context(state)
    tool_context = '\n\n'.join(
        f"[{getattr(m, 'name', None) or 'tool'}] {str(m.content)[:3000]}"
        for m in messages if isinstance(m, ToolMessage))
    answers = [m.content for m in messages if getattr(m, 'type', None) == 'ai' and m.content]
    previous = state.get('proposal')
    table_mode = bool(known['sources'] and state.get('source_verified'))
    output_schema = planning.decision_schema(known) if table_mode else KBChangeProposal
    contract = TABLE_DECISION_CONTRACT if table_mode else PLANNING_CONTRACT
    prompt_known=known
    if table_mode:
        active=known['active_source_index'];mapping=known['sources'][active]['source_mapping_id']
        prompt_known={**known,'sources':[s if i==active else
            {k:s[k] for k in ('source_index','source_mapping_id','file')}
            for i,s in enumerate(known['sources'])],
            'semantic_evidence_options':{field:{i:o for i,o in enumerate(options)
                if o.get('source_mapping_id')==mapping}
                for field,options in known['semantic_evidence_options'].items()},
            'time_evidence_options':{i:o for i,o in enumerate(known['time_evidence_options'])
                if o.get('source_mapping_id')==mapping}}
    previous_view=previous.model_dump(exclude_none=True,exclude_defaults=True) if previous else None
    if table_mode and previous_view and 'extraction_plan' in previous_view:
        prior=previous_view['extraction_plan']
        prior.pop('source_context',None)
        prior['fields']={name:{k:v for k,v in binding.items() if k not in {'quote'}} for name,binding in prior.get('fields',{}).items()}
    prior_failure = _actionable_prior_failures(state.get('prior_failure') or [])
    prior_failure_block = (
        "\nONE ISSUE TO FIX FROM A PREVIOUS ATTEMPT (a deterministic check -- not an opinion -- "
        "rejected the earlier proposal for the reason(s) below). Address ONLY this; keep every other "
        "binding, column, specimen, unit and time choice that was already correct exactly as the "
        "KNOWN INPUTS give them. Do NOT rewrite fields the reason does not mention, and do NOT switch "
        "to no_action or invent new quotes to avoid the issue:\n"
        + "\n".join(f"  - {r}" for r in prior_failure) + "\n"
    ) if prior_failure else ""
    prompt = f"""Produce the structured action decision under this contract:
{contract}
{prior_failure_block}
SOURCE PAPER EXCERPTS (exact source text; use search_paper for missing context)
{source_view(state['paper_text'],limit=settings.paper_excerpt_chars())}

{SCREENING_NOTE}
{_screening_text(state)}

KNOWN INPUTS (fixed_fields are already verified; code fills omitted known bindings)
{json.dumps(prompt_known)}

KB TOOL RESULTS FROM THIS RUN
{tool_context or '(none needed beyond supplied inputs)'}

EXPLORER WORKING NOTES (unverified suggestions, never source evidence)
{answers[-1] if answers else '(none)'}

PREVIOUS PROPOSAL (repair this draft; do not repeat its errors)
{json.dumps(previous_view) if previous_view else '(none)'}

PREVIOUS TABLE DECISION (same response shape to repair)
{json.dumps(state.get('table_decision'))}

PREVIOUS FEEDBACK (fix every listed field)
{json.dumps(state.get('agent_feedback') or [])}

OUTPUT JSON SCHEMA
{json.dumps(output_schema.model_json_schema())}

Return the corrected complete structured response matching OUTPUT JSON SCHEMA.
Preserve supplied source mappings and raw units. Do not add legacy edits to a table decision.
"""
    attempt = state.get("attempt", 0) + 1
    table_decision = None
    assembly_errors = []
    try:
        # Preserve the scripted model injection used by deterministic graph tests.
        model = structured(llm, output_schema) if table_mode and table_llm is _default_table_llm else (table_llm if table_mode else proposal_llm)
        # Retry a malformed structured response in-node with a nudge before giving up,
        # so a transient bad parse recovers within this attempt. The final failure is
        # re-raised and handled by the existing except block below (unchanged behavior).
        output = None
        for _try in range(PROPOSAL_TRIES):
            try:
                output = model.invoke(prompt + (RETRY_NUDGE if _try else ""))
            except (ValidationError, OutputParserException):
                if _try == PROPOSAL_TRIES - 1:
                    raise
                continue
            if output is None:
                if _try == PROPOSAL_TRIES - 1:
                    raise OutputParserException("Structured model returned no output")
                continue
            break
        if isinstance(output, TableDecision):
            table_decision = output.model_dump()
            try:
                proposal = planning.assemble(output, known)
            except ValueError as exc:
                choice = output.decision
                proposal = KBChangeProposal(action=choice.action, reasoning_summary=choice.reasoning_summary,
                                            confidence=choice.confidence)
                assembly_errors = [str(exc)]
        else:
            proposal = output  # Compatibility for scripted models / legacy proposals.
    except (ValidationError, OutputParserException) as e:
        # The model returned JSON that does not fit KBChangeProposal (e.g. a required
        # field omitted). Turn it into a failed validation so the graph retries or
        # stops cleanly, instead of crashing the whole run with a traceback.
        issues = ("; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                           for err in e.errors()[:10]) if isinstance(e,ValidationError)
                  else str(e).split('For troubleshooting,')[0][-2500:])
        placeholder = KBChangeProposal(action="no_action", confidence=0.0,
                                       reasoning_summary="model output did not parse")
        return {"proposal": placeholder, "attempt": attempt, 'planning_context': known,
                'repeated_proposal': False, 'verification': None,
                "proposal_parse_errors": [
                    f"Your response did not match the required format. Fix these fields "
                    f"and return the whole proposal again: {issues}"]}

    # Deterministic clean-up: link tool-call ids put in evidence_ids, and drop evidence
    # (and changes) that cannot be verified against the paper or a real tool call. This
    # keeps a sound proposal alive instead of failing it over a few over-reached fields.
    record = state.get("screening")
    proposal, repair_warnings = repair_proposal(proposal, state["paper_text"], record)

    # Speak the CSV's vocabulary from here on ("Time" -> TimeDays), whatever the model wrote.
    proposal, _ = normalize_proposal(proposal, kb_columns())

    # Link to the screening record deterministically; never trust the LLM for ids.
    if record:
        proposal = proposal.model_copy(update=proposal_links(record))

    proposal, planning_errors = planning.prefill(proposal, known)
    planning_errors.extend(assembly_errors)
    payload = proposal.model_dump()
    keys = ['action', 'extraction_plan'] if proposal.extraction_plan else [
        'action', 'changes', 'target_rows', 'row_revisions', 'evidence']
    fingerprint = application.digest({'table_decision': table_decision}) if assembly_errors else application.digest({key: payload[key] for key in keys})
    history = state.get('proposal_fingerprints') or []
    return {"proposal": proposal, "attempt": attempt, 'planning_context': known,
            'table_decision': table_decision, 'planning_errors': planning_errors, 'proposal_fingerprints': history + [fingerprint],
            'repeated_proposal': fingerprint in history, 'verification': None,
            "repair_warnings": repair_warnings}


# ==========================================================
# DETERMINISTIC VALIDATION
# ==========================================================

def validation_node(state: AgentState):
    # The model's structured output did not parse this turn: report that as a failed
    # validation (so the graph retries or stops cleanly) and clear the flag.
    parse_errors = state.get("proposal_parse_errors")
    if parse_errors:
        return {"validation": ValidationResult(valid=False, errors=parse_errors),
                "proposal_parse_errors": None}
    errors, warnings = validate(state["proposal"], state["paper_text"], state.get("screening"))
    errors.extend(state.get('planning_errors') or [])
    warnings = (state.get("repair_warnings") or []) + warnings
    if state['proposal'].unresolved_questions:
        warnings.extend('Unresolved task: ' + question for question in state['proposal'].unresolved_questions)
    candidates, plan = None, None
    proposal = state['proposal']
    if proposal.action == 'revise' and not proposal.extraction_plan:
        warnings.append('Revision lacks source-cell bindings; recommendation requires manual handling')
    if not errors and proposal.extraction_plan:
        try:
            schema_hash=(state.get('planning_context') or {}).get('schema',{}).get('sha256')
            if schema_hash and sha256(settings.schema_path().read_bytes())!=schema_hash:
                raise ValueError('Shared schema changed since interpretation; rebuild the source context')
            if not state.get('source_verified'):
                raise ValueError('Automatic changes require the complete hashed source paper')
            dependencies = []
            paper_path = Path(state['paper_source_path'])
            paper_hash = sha256(paper_path.read_bytes())
            if paper_hash != sha256(state['paper_text'].encode()):
                raise ValueError('Paper changed between intake and validation')
            dependencies.append({'path': str(paper_path), 'sha256': paper_hash})
            if proposal.extraction_plan:
                if proposal.action not in {'recruit', 'revise'}:
                    raise ValueError('Extraction plan requires RECRUIT or REVISE')
                root = Path(state['paper_path']).resolve().parent
                candidates = extraction.extract(proposal.extraction_plan, state.get('handoff'), root,
                    state['paper_text'], state['screening'], load_kb().to_dict(orient='records'),
                    allow_existing=proposal.action == 'revise')
                if schema_hash and sha256(settings.schema_path().read_bytes())!=schema_hash:
                    raise ValueError('Shared schema changed during extraction; discard candidates and rebuild context')
                warnings.extend(candidates['report'].get('warnings', []))
                for artifact in state['handoff']['artifacts']:
                    if artifact['sha256'] == proposal.extraction_plan.artifact_sha256:
                        dependencies.append({'path': str((root / artifact['path']).resolve()), 'sha256': artifact['sha256']})
            if state.get('screening_record_id'):
                record_path = Path(state['paper_path']).resolve()
                payload = json.loads(record_path.read_text())
                if payload.get('record', payload) != state['screening']:
                    raise ValueError('Screening record changed between intake and validation')
                dependencies.append({'path': str(record_path), 'sha256': sha256(record_path.read_bytes())})
            context = {k: state[k] for k in ('screening_dir', 'screening_key', 'screening_record_id') if k in state}
            context['source_mapping_id']=proposal.extraction_plan.source_mapping_id if proposal.extraction_plan else None
            plan = application.prepare(proposal, candidates=candidates, dependencies=dependencies, context=context)
        except (ValueError, OSError, KeyError) as exc:
            errors.extend(str(exc).splitlines())

    # accept_unactionable: a table whose only blocker is that every source row is indeterminate/
    # non-numeric carries no insertable observation (no column is wrong; the data simply are not
    # quantitative here). Rather than failing the paper, present a no-op no_action for human review
    # so auto-approve accepts it without a KB write. The dropped-rows detail stays as a warning.
    if errors and settings.accept_unactionable() and _only_no_observations(errors):
        note = 'Accepted as no_action (no insertable observations): ' + ' '.join(errors)
        accepted = KBChangeProposal(action='no_action', confidence=0.0,
                                    reasoning_summary='no complete observations to insert from the selected source')
        return {'proposal': accepted, 'accept_unactionable': True,
                'validation': ValidationResult(valid=True, warnings=warnings + [note]),
                'extraction': None, 'application_plan': None,
                'application_id': uuid.uuid4().hex, 'verification': None}

    result = {"validation": ValidationResult(valid=not errors, errors=errors, warnings=warnings),
              'extraction': candidates, 'application_plan': plan, 'application_id': uuid.uuid4().hex}
    if plan:
        result['proposal_path'] = _save_proposal({**state, **result}, 'candidate')
    return result


def _only_no_observations(errors) -> bool:
    """True when the one blocking reason is 'no complete observations' caused solely by
    indeterminate/non-numeric cells (not a wrong-column/other failure)."""
    text = '\n'.join(errors)
    if 'Extraction produced no complete observations' not in text:
        return False
    # A wrong measurement column shows up as missing/blank values; only treat the purely
    # indeterminate/non-numeric case as benign and un-actionable.
    return 'indeterminate/non-numeric result' in text and 'missing/blank value' not in text


def _out_of_attempts(state) -> bool:
    return state.get("attempt", 1) >= state.get("max_attempts", 3)


def route_after_validation(state: AgentState):
    # A no-op no_action accepted under accept_unactionable skips the verifier and goes straight to
    # human review, where auto-approve records it without any KB write.
    if state.get('accept_unactionable'):
        return 'human_review'
    if state["validation"].valid:
        history = state.get('proposal_fingerprints') or []
        if history and history[-1] in (state.get('verification_rejections') or {}):
            return 'failed'
        return "verify"
    return "failed" if state.get('repeated_proposal') or _out_of_attempts(state) else "retry"


# >>> NEW: OpenAI/Anthropic reject a conversation where an AI tool call has no ToolMessage after it.
# That happens when MAX_TOOL_STEPS cuts the tool loop short. Ollama tolerated it; others do not.
def _close_dangling_tool_calls(state):
    messages = state.get("messages") or []
    last = messages[-1] if messages else None
    return [ToolMessage(content="Skipped: tool step limit reached.", tool_call_id=tc["id"],
                        name=tc.get("name"))
            for tc in (getattr(last, "tool_calls", None) or [])]


# >>> CHANGED: takes `state` so dangling tool calls can be closed first
MAX_FEEDBACK_ITEMS = 8


def _feedback(state, items):
    # De-duplicate and cap so a flood of similar errors does not drown the signal;
    # a focused list is what lets the next attempt actually converge.
    seen, unique = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            unique.append(i)
    shown = unique[:MAX_FEEDBACK_ITEMS]
    more = f"\n- ...and {len(unique) - len(shown)} more similar issue(s)." if len(unique) > len(shown) else ""
    return {
        "agent_feedback": unique,
        "messages": _close_dangling_tool_calls(state) + [HumanMessage(
            content="Your previous proposal was rejected. Fix these issues before returning a new "
                    "proposal. Repair the previous draft using the supplied source/schema/KB facts. "
                    "For recruitment no existing target or old value is required.\n" + "\n".join(f"- {i}" for i in shown) + more)],
    }


def retry_node(state: AgentState):
    return _feedback(state, state["validation"].errors)   # >>> CHANGED: passes state


# ==========================================================
# VERIFICATION (independent LLM check)
# ==========================================================

def verification_node(state: AgentState):
    proposal = state["proposal"]
    records = []
    for target in proposal.target_rows:
        try:
            total, rows = select(target.match, limit=20)
            records.append({"target": target.match, "total_matches": total,
                            "rows": [compact(r) for r in rows]})
        except ValueError as e:
            records.append({"target": target.match, "error": str(e)})

    warnings = state["validation"].warnings
    context = _screening_text(state)
    if warnings:
        context += "\n\nDETERMINISTIC WARNINGS:\n" + "\n".join(f"- {w}" for w in warnings)
    if state.get('application_plan'):
        plan = state['application_plan']
        indices = sorted({0, len(plan['operations'])-1})
        summary = {k: plan[k] for k in ('before_sha256', 'schema_sha256', 'extraction_report')}
        summary.update(operation_count=len(plan['operations']), complete_diff_path=state.get('proposal_path'),
            samples=[{
                'operation': {**plan['operations'][i],
                              'before': compact(plan['operations'][i]['before']) if plan['operations'][i].get('before') else None,
                              'after': compact(plan['operations'][i]['after'])},
                'provenance': {field: {k:v for k,v in cell.items() if k in ('source_row','sheet','column','raw_value','time_unit','time_anchor','duplicate_source_rows')}
                               for field,cell in plan['provenance'][i].items() if cell.get('column') is not None}}
                     for i in indices],
            evidence_note='Repeated mapping quotes are in the proposal; complete cells and all operations are retained in the exact diff.')
        context += ('\n\nSOURCE-BOUND EXTRACTION: verify the selected source, mappings, units, time anchor and '
                    'scientific interpretation. The parser validates every selected cell; these are bounded '
                    'samples, not a claim that a model inspected every row.\n' + json.dumps(summary))

    # No-action still needs actual coverage evidence, even with no row targets.
    frame = load_kb()
    record = state.get('screening') or {}
    match = record.get('kb_match') or {}
    dois = {extraction._doi(value) for value in [proposal.source_doi,
             (record.get('paper') or {}).get('doi'), match.get('doi')] if value}
    studies = {value for value in [proposal.study_id, match.get('study_id')] if value}
    mask = frame.index.isin([])
    if 'DOI' in frame:
        mask |= frame['DOI'].map(extraction._doi).isin(dois).to_numpy()
    if 'StudyID' in frame:
        mask |= frame['StudyID'].isin(studies).to_numpy()
    hits = frame[mask]
    current = {'target_row_count': len(frame), 'target_columns': list(frame.columns),
               'scope': {'dois': sorted(dois), 'study_ids': sorted(studies)},
               'matching_row_count': len(hits),
               'matching_rows_sample': [compact(row) for row in hits.head(20).to_dict(orient='records')],
               'target_records': records,
               'coverage_note': 'DOI/study presence does not prove complete source/measurement coverage.'}
    try:
        result = verify_proposal(
            paper=state["paper_text"],
            proposal=proposal,
            current_records=json.dumps(current, indent=1),
            screening_context=context,
        )
    except Exception as exc:  # an empty or unparsable verifier answer must not crash the run
        from langchain_core.exceptions import OutputParserException
        if not isinstance(exc, (OutputParserException, ValueError)):
            raise
        from agent.models import VerificationResult
        result = VerificationResult(approved=False, errors=[f'Verifier returned no usable output ({type(exc).__name__}); '
                                                            'the proposal is not verified'])
    result = downgrade_restated_errors(result, state['validation'].warnings if state.get('validation') else [])
    if result.approved and result.errors:
        result=result.model_copy(update={'approved':False,'warnings':result.warnings+
            ['Verifier returned approval with errors; treated as unapproved']})
    rejections = dict(state.get('verification_rejections') or {})
    history = state.get('proposal_fingerprints') or []
    if not result.approved and history:
        rejections[history[-1]] = result.errors + result.warnings or [result.summary]
    return {"verification": result, 'verification_rejections': rejections}


def route_after_verification(state: AgentState):
    if state["verification"].approved:
        proposal, validation = state["proposal"], state["validation"]
        # A clean no_action needs no human; anything surprising still does.
        if proposal.action == "no_action" and not validation.warnings:
            return "no_change"
        if _auto_recruit_ready(state):
            return "apply"
        return "human_review"
    return "failed" if state.get('repeated_proposal') or _out_of_attempts(state) else "retry_verification"


def _auto_recruit_ready(state: AgentState) -> bool:
    """A verified recruit that the auto-recruit option may apply without a human pause:
    the option is on, the action is recruit, a complete validated row diff exists, nothing was
    flagged for review, and the paper is not already represented in the KB. Validation already
    blocks a recruit of a represented paper; this is a final guard before an unattended write."""
    from agent.checks import already_in_kb_reasons
    proposal, validation = state["proposal"], state["validation"]
    if not state.get("auto_recruit") or proposal.action != "recruit":
        return False
    if validation.warnings or not state.get("application_plan"):
        return False
    return not already_in_kb_reasons(proposal, state.get("screening"))


def retry_verification_node(state: AgentState):
    v = state["verification"]
    return _feedback(state, v.errors + v.warnings)   # >>> CHANGED: passes state


# ==========================================================
# HUMAN REVIEW
# ==========================================================

def human_review_node(state: AgentState):
    record = state.get("screening") or {}
    path = _save_proposal(state, 'review_pending')
    plan = state.get('application_plan')
    approval_hash = application.digest(plan) if plan else None
    decision = interrupt({
        "type": "opkc_change_approval",
        "message": "Review this proposed OPKC change.",
        "screening_record_id": state.get("screening_record_id"),
        "screening_label": (record.get("label") or {}).get("status"),
        "proposal": state["proposal"].model_dump(),
        "verification": state['verification'].model_dump() if state.get('verification') else None,
        "warnings": state["validation"].warnings,
        'application_plan': plan, 'approval_sha256': approval_hash, 'proposal_path': path,
        'mapping_amendment': mapping_amendment(state),
        'memory_note': _memory_action_note(state) or None,
    })
    status = 'approved' if decision == 'approve' else 'rejected'
    if status == 'rejected':
        path = _save_proposal(state, 'rejected')
    return {"status": status, 'approval_hash': approval_hash, 'proposal_path': path}


def route_after_human(state: AgentState):
    return "apply" if state.get("status") == "approved" else "end"


# ==========================================================
# APPLY / TERMINAL NODES
# ==========================================================

# Curator-approved decisions (see verifier.APPROVED_DECISIONS). Verifier models restate them as errors
# despite the instructions; code enforces that they stay warnings for the human review.
# Narrow on purpose: an objection to a WRONG anchor (e.g. a vaccine-dose sentence) must still block.
_APPROVED_DECISION = re.compile(
    r"(?i)\bunstated\b|(?:days?|unit)[^.]{0,60}\binferred\b|\binferred\b[^.]{0,60}\b(?:days?|unit)|"
    r"day-offset|same-time|sequence sampleid")
_SIGNIFICANT = re.compile(r"[a-z0-9]{4,}")
# Topics of decisions the extraction report itself flags for the reviewer. A verifier item that only
# touches topics the report already warns about restates them, whatever its wording.
_TOPICS = {
    'detection': re.compile(r"(?i)no.?detection|below.?(?:the.)?(?:limit|lod)|belowlod|detection (?:limit|threshold)"),
    'time_unit': re.compile(r"(?i)time unit|\bunit\b[^.]{0,40}\bdays?\b|\bdays?\b[^.]{0,40}\binferred|inferred[^.]{0,40}\bdays?\b"),
    'time_anchor': re.compile(r"(?i)\bunstated\b|reference event|time[ -]?anchor|anchor[^.]{0,40}(?:unstated|missing|not stated)|"
                              r"(?:never|not|does not|doesn't|no) (?:specif\w+|stat\w+|provide\w*|defin\w+)[^.]{0,50}"
                              r"(?:reference event|anchor|relative to|day[- ]?count|time axis)|"
                              r"days?[ -]?post[- ]?enrol|documented event"),
    'repeats': re.compile(r"(?i)same.time|repeated (?:same.time )?tests|sequence sampleid"),
    'time_column': re.compile(r"(?i)time column changed"),
    'replicates': re.compile(r"(?i)\breplicates?\b"),
}


def _topics(text):
    return {name for name, pattern in _TOPICS.items() if pattern.search(text)}


def _restates(item, warned_words, warned_topics):
    words = set(_SIGNIFICANT.findall(item.casefold()))
    if any(len(words & w) >= max(4, 0.5 * len(w)) for w in warned_words if w):
        return True
    topics = _topics(item)
    return bool(topics) and topics <= warned_topics


# Under lenient extraction, a SOFT verifier objection about how a semantic constant (specimen / host
# species) is interpreted -- e.g. its quote names the measurement rather than the species, or the
# wording is less specific than the paper -- is a scientific-interpretation note, not a
# data-corruption finding, and is demoted to a reviewer warning. The topic must be specimen/species.
_LENIENT_VERIFIER = re.compile(
    r"(?i)\b(?:samplesource|indivspecies)\b|sample[ -]?source|"
    r"(?:specimen|sample|host|species)[^.]{0,60}\b(?:source|quote|identif\w*|state\w*|support\w*)")

# A specimen/species objection is NOT demoted when it reports a real data contradiction: a field
# bound to the WRONG column, a constant that disagrees with a MIXED/varying raw column, or values
# that plainly are not a specimen (a site/trial code in SampleSource). These corrupt the KB and must
# still block even under lenient extraction. (PLATCOV: SampleSource='Site' holding 'th001'; cows
# 08166-6: constant 'milk' over a Blood/NS/OPS/Saliva column.)
_BLOCKING_SPECIMEN = re.compile(
    r"(?i)incorrectly bound|wrong column|bound to the (?:raw )?\S+ column|mislabel|"
    r"multiple (?:distinct )?(?:sample|specimen) types|mixed (?:sample|specimen)|"
    r"heterogeneous|contradict|conflicts? with|cannot be justified for all rows|"
    r"not (?:a|an|the) (?:specimen|anatomical|sample source)|internal (?:sample )?identifier")


def downgrade_restated_errors(result, report_warnings, lenient=None):
    """Move verifier errors that only restate a report warning or an approved decision to warnings.

    An item is a restatement when it matches an approved-decision pattern, shares most of its
    significant words with a report warning, or touches only decision topics (detection limit,
    inferred time unit, unstated anchor, same-time repeats ...) that the report already flags.
    When `lenient` is on, a semantic specimen/species binding dispute is also demoted (see
    _LENIENT_VERIFIER). A verifier that says 'not approved' with no errors and only restated
    warnings has no objection left, so the plan is approved; real objections still block."""
    if lenient is None:
        lenient = settings.lenient_extraction()
    warned_words = [set(_SIGNIFICANT.findall(w.casefold())) for w in report_warnings]
    warned_topics = set().union(*(_topics(w) for w in report_warnings)) if report_warnings else set()
    def _lenient_demote(text):
        # A specimen/species interpretation note is demoted, but NEVER a real contradiction / wrong
        # column / non-specimen value: those corrupt the KB and must keep blocking.
        return (lenient and _LENIENT_VERIFIER.search(text) and not _BLOCKING_SPECIMEN.search(text))

    keep, moved = [], []
    for error in result.errors:
        restated = (_restates(error, warned_words, warned_topics) or _APPROVED_DECISION.search(error)
                    or _lenient_demote(error))
        (moved if restated else keep).append(error)
    if not moved:
        if (not result.approved and not result.errors and result.warnings
                and all(_restates(w, warned_words, warned_topics) or _APPROVED_DECISION.search(w)
                        or _lenient_demote(w) for w in result.warnings)):
            return result.model_copy(update={'approved': True, 'warnings': result.warnings +
                                             ['(verifier withheld approval citing only decisions the report already flags)']})
        return result
    return result.model_copy(update={'errors': keep, 'approved': result.approved or not keep,
                                     'warnings': result.warnings + [f'(restated by the verifier) {m}' for m in moved]})


def mapping_amendment(state):
    """The Mapper's amendment of the selected source (issues before/after and changes), or None."""
    known = state.get('planning_context') or {}
    sources = known.get('sources') or []
    index = known.get('active_source_index', 0)
    return sources[index].get('mapping_amendment') if 0 <= index < len(sources) else None


def _save_proposal(state, decision) -> str:
    PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)
    name = state.get("screening_record_id") or Path(state.get("paper_path", "paper")).stem
    # Resolve to an ABSOLUTE path: PROPOSALS_DIR defaults to the relative 'data/proposals', and the
    # returned string is stored in the overlay as kb_proposal_path. Later readers run from a different
    # cwd (the batch orchestrator at the repo root, the pass-2 informed-retry lookup), so a relative
    # path there resolves to a non-existent file. Storing the absolute path makes it unambiguous.
    path = (PROPOSALS_DIR / f"{name}-{state.get('application_id', 'standalone')}-{decision}.json").resolve()
    path.write_text(json.dumps({
        "decision": decision,
        "workflow_configuration": state.get("workflow_configuration") or settings.effective_config(),
        "screening_record_id": state.get("screening_record_id"),
        "proposal": state["proposal"].model_dump(),
        "verification": state["verification"].model_dump() if state.get("verification") else None,
        "warnings": state["validation"].warnings,
        'application_plan': state.get('application_plan'),
        'application_id': state.get('application_id'),
        'failure': state.get('failure'),
        'recovery_tasks':state.get('recovery_tasks',[]),
        # Reviewed together with the final diff (curator decision): what the Mapper changed in the
        # screened source interpretation before extraction.
        'mapping_amendment': mapping_amendment(state),
    }, indent=2, default=str))
    return str(path)


def apply_node(state: AgentState):
    path = _save_proposal(state, "approved")
    if state["proposal"].action == "no_action":
        return {"status": "no_change", "proposal_path": path}
    # Auto-recruit reaches here without the human_review pause, so it never set approval_hash;
    # derive it from the validated plan the same way the human path does.
    approval_hash = state.get('approval_hash')
    if approval_hash is None and state.get('application_plan'):
        approval_hash = application.digest(state['application_plan'])
    try:
        if not state.get('application_plan') or not approval_hash:
            raise ValueError('No complete validated row diff; approved recommendation requires manual handling')
        receipt = apply_proposal(state["proposal"], approved_plan=state['application_plan'],
            approval_hash=approval_hash, application_id=state['application_id'])
    except (ValueError, OSError) as e:
        return {"status": "approved_manual", "failure": [str(e)], "proposal_path": path}
    return {"status": "applied", "proposal_path": path, 'receipt_path': receipt['receipt_path']}


def no_change_node(state: AgentState):
    return {"status": "no_change", "proposal_path": _save_proposal(state, "no_change")}


def recovery_kind(errors):
    """Name the curator task by the blocking cause, so it lands with the right person."""
    text = '\n'.join(errors)
    if 'Duplicate or conflicting measurement identity' in text:
        return 'resolve_duplicate_observations'
    if 'source publications' in text:
        return 'lineage_review'
    if 'names a pathogen classification' in text:
        return 'rescreen_source_mapping'
    return 'resolve_source_mapping'


def failed_node(state: AgentState):
    errors = []
    if state.get("validation") and not state["validation"].valid:
        errors += state["validation"].errors
    if state.get("verification") and not state["verification"].approved:
        errors += state["verification"].errors
    if state.get('repeated_proposal'):
        history = state.get('proposal_fingerprints') or []
        if history:
            errors.extend((state.get('verification_rejections') or {}).get(history[-1], []))
        errors.append('Repeated identical invalid proposal; stopped instead of spending another model attempt.')
    sources=(state.get('planning_context') or {}).get('sources',[])
    plan=state['proposal'].extraction_plan
    mapping=plan.source_mapping_id if plan else (sources[(state.get('planning_context') or {}).get('active_source_index',0)]['source_mapping_id'] if sources else None)
    tasks=[{'kind':recovery_kind(errors),'source_mapping_id':mapping,'issues':errors,
            'resume_args':['--screening-dir',state.get('screening_dir') or str(Path(state['paper_path']).parent),
                           'run-screened',state.get('screening_key') or str(state['paper_path'])]+
                          (['--source-mapping-id',mapping] if mapping else [])}]
    return {"status": "failed", "failure": errors,'recovery_tasks':tasks,
            'proposal_path': _save_proposal({**state, 'failure': errors,'recovery_tasks':tasks}, 'failed')}


def source_work_node(state: AgentState):
    status=state['planning_context']['coverage']['readiness']
    if status=='needs_digitization':
        task=('Figure-only source: the observations live in a plot, not a digitized table, so the '
              'table extractor cannot read them. Digitize the figure into a CSV (one row per point '
              'with series/individual id, x-axis time and y-axis value plus axis evidence), attach it '
              'as a verified source, and re-run run-screened for this paper.')
    else:
        task='Supply hash-verified source bytes for the selected mapping'
    proposal=KBChangeProposal(action='no_action',reasoning_summary=task,
                             unresolved_questions=[task],confidence=0)
    # accept_unactionable: a paper whose only blocker is un-digitized figure data (or missing source
    # bytes) carries no insertable observation. Rather than failing it, present a no-op no_action for
    # human review so auto-approve accepts it without writing to the KB. The task stays recorded as a
    # warning/unresolved question for a curator; nothing is fabricated.
    if settings.accept_unactionable():
        result={'status':'running','proposal':proposal,
                'validation':ValidationResult(valid=True,warnings=[f'{status}: {task}']),
                'verification':None,'application_plan':None,'application_id':uuid.uuid4().hex,
                'recovery_tasks':[{'kind':status,'issues':[task]}]}
        result['proposal_path']=_save_proposal({**state,**result},status)
        return result
    result={'status':status,'proposal':proposal,'validation':ValidationResult(valid=False,errors=[task]),
            'verification':None,'failure':[task],'recovery_tasks':[{'kind':status,'issues':[task]}],
            'application_plan':None,'application_id':uuid.uuid4().hex}
    result['proposal_path']=_save_proposal({**state,**result},status)
    return result


def route_after_source_work(state: AgentState):
    """With accept_unactionable on, a benign un-actionable paper goes to human review as a no-op
    acceptance (auto-approve then accepts it); otherwise it ends as before."""
    if settings.accept_unactionable() and state.get('status') == 'running':
        return 'human_review'
    return 'end'


# ==========================================================
# GRAPH
# ==========================================================

builder = StateGraph(AgentState)

for name, fn in [
    ("agent", agent_node), ("tools", tool_node), ("proposal", proposal_node),
    ("validate", validation_node), ("retry", retry_node), ("verify", verification_node),
    ("retry_verification", retry_verification_node), ("human_review", human_review_node),
    ("apply", apply_node), ("no_change", no_change_node), ("failed", failed_node),
    ('source_work',source_work_node),
]:
    builder.add_node(name, fn)

builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", route_after_agent, {"tools": "tools", "proposal": "proposal",'source_work':'source_work'})
builder.add_conditional_edges('tools', lambda state: 'proposal' if _tool_steps(state.get('messages') or []) >= MAX_TOOL_STEPS else 'agent',
                              {'proposal': 'proposal', 'agent': 'agent'})
builder.add_edge("proposal", "validate")
builder.add_conditional_edges("validate", route_after_validation,
                              {"retry": "retry", "verify": "verify", "failed": "failed",
                               "human_review": "human_review"})
builder.add_edge("retry", "proposal")
builder.add_conditional_edges("verify", route_after_verification,
                              {"retry_verification": "retry_verification",
                               "human_review": "human_review", "apply": "apply",
                               "no_change": "no_change", "failed": "failed"})
builder.add_edge("retry_verification", "proposal")
builder.add_conditional_edges("human_review", route_after_human, {"apply": "apply", "end": END})
builder.add_edge("apply", END)
builder.add_edge("no_change", END)
builder.add_edge("failed", END)
builder.add_conditional_edges('source_work', route_after_source_work,
                              {'human_review': 'human_review', 'end': END})


# A file-backed checkpointer, so `main.py approve <thread>` works from a
# different process than the one that hit the interrupt (InMemorySaver cannot).
def make_checkpointer(path=None):
    path = path or os.environ.get("KB_CHECKPOINT_DB", "data/checkpoints.sqlite")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(path, check_same_thread=False))


graph = builder.compile(checkpointer=make_checkpointer())
