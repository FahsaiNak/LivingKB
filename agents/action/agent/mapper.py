"""Mapper: repair one selected source's interpretation so it passes the shared readiness check.

Screening may hand action a source that is needs_mapping, or whose interpretation action must
reject (a value its quote does not state, a time anchor missing from the time quote). The Mapper
amends that one source:

1. gather candidates -- several exact paper sentences per field that state a KB vocabulary value,
   and the paper's time phrases. They are never auto-selected: a sentence can contain a term and
   mean the opposite ('research not involving human subjects');
2. model repair -- ask a model for the amended interpretation, given the open issues and the
   candidates.

Every result is checked with the same agents.common.interpretation.assess() that screening uses,
so 'ready' means the same thing in both agents. The amendment may change screening's values when
the check passes (approved design); it is returned with its before/after changes so it can be
shown with the final diff for human approval. Nothing here writes files or the KB.
"""
import json
from copy import deepcopy

import re

from agent.evidence import aliases, time_options
from agents.common.interpretation import (VALUE_FIELDS, assess, canonicalize_values, model_context_schema,
                                          normalize_bindings)


def _prepare(context):
    return canonicalize_values(normalize_bindings(deepcopy(context or {})), aliases())


def _failing(field, issues):
    return any(i.startswith(f'fields.{field}:') for i in issues)


_SENTENCE = re.compile(r'[^.!?\n]*[.!?]?')
# Sentences that mention a value only to deny or contrast it are not evidence for it.
_NEGATED = re.compile(r'(?i)\b(?:not|no|non|without|never|neither|nor|except|excluding)\b')
MAX_CANDIDATES = 5


def candidate_quotes(paper, source=None):
    """Several exact sentences per field that state a vocabulary value (or alias), plus time phrases.

    Candidates only: a sentence that merely contains a term ('research not involving human
    subjects') is not evidence, so the choice is left to the model, then to assess(), the
    verifier and the human review of the final diff. Negated sentences are dropped."""
    from agents.common.interpretation import contextual_only, paper_sentences, states_several
    from agents.common.vocabulary import supporting_term
    # Whole sentences of the paper body only (paper_sentences stops at the reference list / back matter).
    sentences = [x for x in paper_sentences(paper) if len(x) >= 12 and not contextual_only(x) and not _NEGATED.search(x)]
    found = {}
    for field, values in aliases().items():
        for canonical in values:
            for sentence in sentences:
                if not supporting_term(field, canonical, sentence, aliases()) or states_several(field, sentence, aliases()):
                    continue
                bucket = found.setdefault(field, [])
                if sentence not in [c['quote'] for c in bucket] and len(bucket) < MAX_CANDIDATES * 3:
                    bucket.append({'value': canonical, 'quote': sentence})
    return {f: v[:MAX_CANDIDATES * 3] for f, v in found.items()}


def assess_context(context, source, paper):
    """(prepared context, assessment) with values in the KB vocabulary."""
    ctx = _prepare(context)
    ctx.setdefault('bindings', {})
    return ctx, assess(ctx, source, paper, aliases())


def time_candidates(paper, columns):
    """The planner's time options (agent.evidence.time_options): sampling-related phrases only, plus the
    'unstated' fallback on the raw time column header when the paper never says what it counts from."""
    return time_options(paper, columns)


MODEL_SYSTEM = (
    'Repair the source interpretation so every listed issue is resolved. Use only the given exact paper '
    'excerpts: each value binding quote must itself state the value (a standard synonym counts), and '
    'time_quote must contain the time_anchor words. Choose the time anchor only from candidate_time_quotes; '
    'if none says what the time column counts from, use the unstated fallback (time_anchor "unstated", '
    'time_quote = the column header, time_quote_source "table_header") rather than guessing. Keep correct '
    'bindings unchanged. Use scope unknown when the paper does not state a value; never invent values or quotes.')


PICK_SYSTEM = (
    'Some fields of a data source lack evidence. For each listed field, choose the ONE numbered candidate whose '
    'sentence states that field for the measured data of this study (not background, other studies or '
    'methods of a different measurement), or -1 if none does. Answer only with the numbers.')


def _failing_fields(issues):
    return sorted({m.group(1) for i in issues for m in [re.match(r'fields\.(\w+): ', i)] if m})


def pick_candidates(ctx, issues, paper, complete):
    """Ask the model to choose, per failing field, one numbered candidate (value + exact sentence) or none;
    the code copies the chosen candidate exactly, so the answer can never mix a new quote with an old value.
    Returns (context, picked {field: candidate})."""
    candidates = candidate_quotes(paper)
    fields = [f for f in _failing_fields(issues) if candidates.get(f)]
    if not fields:
        return ctx, {}
    options = {f: [f"{i}: {c['value']} -- {c['quote'][:300]}" for i, c in enumerate(candidates[f])] for f in fields}
    schema = {'title': 'CandidateChoice', 'type': 'object', 'additionalProperties': False, 'required': fields,
              'properties': {f: {'type': 'integer', 'minimum': -1, 'maximum': len(candidates[f]) - 1} for f in fields}}
    from agents.common import pathogens
    pathogen = ((ctx.get('bindings') or {}).get('Pathogen') or {}).get('value')
    user = json.dumps({'fields': options, 'current': {f: (ctx.get('bindings') or {}).get(f) for f in fields},
                       'pathogen_background': pathogens.context([pathogen] if pathogen else None)},
                      ensure_ascii=False)
    answer = complete(PICK_SYSTEM, user, schema) or {}
    bindings, picked = dict(ctx.get('bindings') or {}), {}
    for field in fields:
        index = answer.get(field)
        if isinstance(index, int) and 0 <= index < len(candidates[field]):
            choice = candidates[field][index]
            bindings[field] = {**(bindings.get(field) or {}), 'value': choice['value'], 'quote': choice['quote'],
                               'scope': 'selected_source'}
            picked[field] = choice
    return {**ctx, 'bindings': bindings}, picked


def map_source(context, source, paper, complete=None, attempts=2):
    """Amend one source's interpretation. `complete(system, user, schema) -> dict` is an optional
    model call for what deterministic repair leaves open. Returns a dict with status
    ('ready' | 'needs_mapping'), context, issues, changes and method."""
    import json
    from agents.common.interpretation import repair_quotes
    ctx, result = assess_context(context, source, paper)
    changes, method = [], 'unchanged'
    if result['status'] != 'ready':
        # Deterministic first: quotes from the paper's own sentences, the unstated time fallback.
        repaired, items = repair_quotes(ctx, paper, (source or {}).get('columns'), aliases())
        verdict = assess(repaired, source, paper, aliases())
        if items and len(verdict['issues']) < len(result['issues']):
            changes.append({'field': '*', 'before': ctx, 'after': repaired, 'repaired': items})
            ctx, result, method = repaired, verdict, 'deterministic'
    if complete and result['status'] != 'ready':
        # Choose among candidates first: a choice is easier and safer than rewriting the interpretation.
        chosen, picked = pick_candidates(ctx, result['issues'], paper, complete)
        if picked:
            verdict = assess(_prepare(chosen), source, paper, aliases())
            if len(verdict['issues']) < len(result['issues']):
                changes.append({'field': '*', 'before': ctx, 'after': chosen, 'picked': picked})
                ctx, result, method = _prepare(chosen), verdict, 'model choice'
    for _ in range(attempts if complete and result['status'] != 'ready' else 0):
        user = json.dumps({'issues': result['issues'], 'current_interpretation': ctx,
                           'columns': (source or {}).get('columns') or {},
                           'candidate_value_quotes': candidate_quotes(paper, source),
                           'candidate_time_quotes': time_candidates(paper, (source or {}).get('columns') or {})},
                          ensure_ascii=False, default=str)
        proposal = _prepare(complete(MODEL_SYSTEM, user, model_context_schema()))
        verdict = assess(proposal, source, paper, aliases())
        if len(verdict['issues']) < len(result['issues']) or verdict['status'] == 'ready':
            changes.append({'field': '*', 'before': ctx, 'after': proposal})
            ctx, result, method = proposal, verdict, 'model'
        if result['status'] == 'ready':
            break
    return {'status': result['status'], 'context': ctx, 'issues': result['issues'],
            'changes': changes, 'method': method, 'mapper_version': 1}
