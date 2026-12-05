"""Screening steps and routing rules for the LangGraph workflow.

Each step returns an update; LangGraph merges it with the state reducers.
"""
import hashlib
import inspect
import json
import re
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from . import prompts
from . import recovery
from . import working_memory
from .kb import enabled as kb_enabled, creation_coverage
from .data_access import assess_access
from .vocabulary import SCHEMA_PATH, VOCABULARY, accepted_mappings
from .paper import _sentences, load_paper, normalize, quote_in_paper, snap_quote
from .rules import derive_label, assess_compatibility, assess_eligibility
from .schema import (DEFEND_SCHEMA, FACT_OWNER, FACT_VALUES, OWNERS, PLAN_SCHEMA,
                     ROUTER_SCHEMA, VERDICTS_SCHEMA, facts_of, owner_schema, step_schema)
from .tools import ROLE_TOOLS, ToolBox, valid_tool_ref

def init_state(paper_id):
    return {
        "paper_id": paper_id, "route": None, "router_labels": [], "router_mode": None,
        "router_confidence": None, "tier": "small", "plan": {},
        "owners_to_run": [], "owners_ran": 0, "replans": 0, "reflections": [],
        "facts": {}, "necessary": {}, "tool_log": [], "data_access": {}, "inspection": {}, "missing_fields": [], "necessary_evidence": {}, "reconciliation": {},
        "identifier_assignments": {}, "check_results": {}, "source_reviews": {},
        "data_provenance": {}, "data_coverage": {}, "recovery": {"attempts": []},
        "unsupported": [], "label": None, "rule": None, "deciding": [],
        "debate_round": 0, "debate": [], "challenges": {}, "critic_agreed": None,
        "defended": [], "flips_without_evidence": [], "unresolved": [],
        "escalate_reasons": [], "question": None, "confidence": None,
        "curator_answer": None, "record": None, "trace": [], "trajectories": [], "steps_done": [],
    }


@lru_cache(maxsize=None)
def _fixture_paper(paper_id):
    return load_paper(paper_id)


def _paper(paper_id, ctx):
    root = getattr(ctx, 'papers_dir', None)
    return load_paper(paper_id, fixtures=root, verify=True) if root is not None else _fixture_paper(paper_id)


def _done(name, msg):
    return {"steps_done": [name], "trace": [f"{name}: {msg}"]}


def _values(facts):
    return {f: d["value"] for f, d in facts.items()}


def _fmt_tool(entry, limit=600):
    result = entry["result"]
    if entry["tool"] == "verify_data_access" and isinstance(result, dict):
        # Keep mapped values visible to the Critic instead of spending its preview
        # on long artifact paths or unrelated spreadsheet columns.
        result = {k: result[k] for k in ('status', 'columns', 'method_status', 'reason') if k in result}
        raw = entry["result"].get('preview')
        if isinstance(raw, list) and raw and isinstance(raw[0], list):
            header = [str(x or '').strip() for x in raw[0]]
            indices = {k: header.index(v) for k, v in result.get('columns', {}).items() if v in header}
            result['sample'] = [{k: row[i] for k, i in indices.items() if i < len(row)} for row in raw[1:4]]
        elif isinstance(raw, str):
            result['preview'] = raw[:300]
    if entry["tool"] == "peek_table" and isinstance(result, dict) and isinstance(result.get('head'), list) and result['head']:
        # Show every header first (identifiers may be far right), then a few sample rows within the budget.
        head = result['head']
        result = {'column_count': result.get('column_count', len(head[0])), 'columns': head[0],
                  **({'columns_truncated': True} if result.get('columns_truncated') else {}),
                  **({'sheet': result['sheet']} if result.get('sheet') else {}), 'rows': head[1:4]}
        limit = max(limit, len(json.dumps({k: v for k, v in result.items() if k != 'rows'})) + 600)
    res = json.dumps(result)
    return f"[{entry['id']}] {entry['tool']}({json.dumps(entry['args'])}) -> {res[:limit]}"


def evidence_ok(items, paper, tool_log):
    """All items must be valid and there must be at least one."""
    if not items:
        return False, "no evidence"
    for it in items:
        if it.get("quote"):
            if not quote_in_paper(it["quote"], paper):
                return False, f"quote not found in paper: \"{it['quote'][:80]}\""
        elif it.get("tool_call_id"):
            if not valid_tool_ref(it["tool_call_id"], tool_log):
                return False, f"tool call {it['tool_call_id']} missing or failed"
        else:
            return False, "evidence item has neither quote nor tool_call_id"
    return True, ""


# ===================================================================== steps

def router(state, ctx):
    """Select a model tier only; all papers take the full evidence path."""
    cfg = ctx.cfg
    if cfg.router_mode not in {"tier", "off"}:
        raise ValueError("router_mode must be 'tier' or 'off'; all papers use the full path")
    if cfg.router_mode == "off" or not cfg.tiering:
        return {"route": "full", "router_mode": "off", "tier": cfg.default_tier,
                **_done("router", f"fixed tier={cfg.default_tier} -> full agent loop")}
    p = _paper(state["paper_id"], ctx)
    out = ctx.llm.complete("router", p["id"], prompts.ROUTER, p["text"], ROUTER_SCHEMA,
                           temperature=0.0, tier="small")
    tier = out["tier"]
    if tier not in {"small", "large"}:
        raise ValueError(f"invalid model tier: {tier!r}")
    return {"router_mode": "tier", "tier": tier, "route": "full",
            **_done("router", f"tier={tier} ({out['tier_reason']}) -> full agent loop")}


def planner(state, ctx):
    p = _paper(state["paper_id"], ctx)
    replan = state["owners_ran"] > 0
    user = f"Title: {p['meta']['title']}\n\nAbstract:\n{p['sections'].get('Abstract', '')}"
    targeted = recovery.requests(state) if replan else []
    if replan:
        user += "\nTARGETED RECOVERY (existing owners/tools; no new budget):\n" + json.dumps(targeted)
        reasons = "; ".join(f"{u['fact']}: {u['reason']}" for u in state["unsupported"])
        reasons += "; required fields: " + ", ".join(state.get("missing_fields", []))
        user += f"\n\nThe previous attempt failed verification: {reasons}"
    out = ctx.llm.complete("planner", p["id"], prompts.PLANNER, user, PLAN_SCHEMA, tier=state["tier"])
    if replan:
        owners = sorted({request["owner"] for request in targeted})
    else:
        owners = list(OWNERS)
    upd = {"plan": out, "owners_to_run": owners, "owners_ran": state["owners_ran"] + 1,
           "route": "full",
           **_done("planner", f"study_type={out['study_type']}; run {owners}"
                   + (f"; reflection: {out['reflection']}" if replan else ""))}
    if replan:
        upd["replans"] = state["replans"] + 1
        upd.update(debate_round=0, challenges={}, critic_agreed=None)
        upd["recovery"] = {"attempts": state.get("recovery", {}).get("attempts", []) + [
            {"cycle": state["replans"] + 1, "requests": targeted, "evidence_before": recovery.evidence_signature(state)}]}
        upd["reflections"] = [out["reflection"]]
    return upd


# Repeats answered from working memory that do not use up a step, per loop; later ones do,
# so a model that keeps asking for stored results still reaches its step cap.
FREE_SERVED_REPEATS = 2


def _react(ctx, p, owner, role, system, task, box, max_steps, tier, prior=None, serve_repeats=True):
    """Minimal ReAct loop: one tool call per turn until 'finish' (or a cap / repeat).

    prior: {(tool, args): entry} of the owner's earlier calls (working_memory.prior_calls).
    A call matching one of those, or an earlier call of this loop, is not run again: the
    stored result is shown instead and its id stays citable (box.served). serve_repeats=False
    (working memory off) runs every call except an immediate repeat, as before working memory."""
    signatures = [f"{name}{inspect.signature(getattr(box, f'_t_{name}'))}"
                  for name in ROLE_TOOLS[owner]]
    system += ("\n\nAvailable tools and exact argument names:\n" + "\n".join(signatures)
               + '\nPut arguments in "args" using exactly those names. No-argument tools and finish use {}.')
    transcript, last, repeats = [], None, 0
    known = dict(prior or {})
    box.served = []
    # Every step the model takes, including blocked repeats that never reach the tool_log,
    # so tool-use quality can be audited per agent run (see eval/scripts/trajectory_audit.py).
    trajectory = {"agent": owner, "role": role, "attempt": str(box.attempt),
                  "max_steps": max_steps, "steps": [], "stop": "max_steps"}
    box.trajectory = trajectory
    spent, free, i = 0, 0, 0
    while spent < max_steps:
        i += 1
        user = task + ("\n\nTranscript so far:\n" + "\n".join(transcript) if transcript else "")
        step = ctx.llm.complete(f"{role}.step", p["id"], system, user,
                                step_schema(ROLE_TOOLS[owner]), tier=tier)
        action, args = step["action"], step.get("args") or {}
        if action == "finish":
            trajectory["steps"].append({"step": i, "action": "finish", "outcome": "finish"})
            trajectory["stop"] = "finish"
            break
        key = working_memory.call_key(action, args)
        if key == last:  # ReAct loop guard
            spent += 1
            repeats += 1
            trajectory["steps"].append({"step": i, "action": action, "args": args,
                                        "outcome": "repeat_blocked"})
            transcript.append(f"(note) You already called {action} with these arguments. "
                              "Choose a different action or finish.")
            if repeats >= 2:
                trajectory["stop"] = "repeat_guard"
                break
            continue
        last = key
        if serve_repeats and key in known:  # repeat protection: answer from working memory
            stored = known[key]
            if free < FREE_SERVED_REPEATS:
                free += 1
            else:
                spent += 1
            if stored["id"] not in box.served and stored not in box.calls:
                box.served.append(stored["id"])
            trajectory["steps"].append({"step": i, "action": action, "args": args,
                                        "outcome": "repeat_served", "call_id": stored["id"]})
            transcript.append(f"(memory) This exact call was already made as [{stored['id']}]; it was not run "
                              "again. Stored result: " + _fmt_tool(stored)
                              + "\nCite that id if it helps; otherwise choose an action you have not taken.")
            continue
        spent += 1
        entry = box.call(action, args)
        known[key] = entry
        trajectory["steps"].append({"step": i, "action": action, "args": args, "outcome": "call",
                                    "call_id": entry["id"],
                                    "error": isinstance(entry["result"], dict) and "error" in entry["result"]})
        transcript.append(_fmt_tool(entry))
    return transcript


def snap_evidence(facts, paper):
    """Replace quotes that are not in the paper by the paper sentence they paraphrase; returns snapped facts."""
    snapped = []
    for fact, value in facts.items():
        items = []
        for item in value.get("evidence", []):
            quote = item.get("quote")
            if quote and not quote_in_paper(quote, paper) and (real := snap_quote(quote, paper)):
                item = {**item, "quote": real}
                snapped.append(fact)
            items.append(item)
        value["evidence"] = items
    return sorted(set(snapped))


def owner_step(state, ctx, owner):
    """Reader-Extractor / Data Locator / KB Librarian. In debate, answers the Critic."""
    if owner == 'librarian' and not kb_enabled(ctx):
        return {'facts':{'kb_relation':{'value':'unknown','owner':'librarian','evidence':[]}},
                **_done('librarian','KB duplicate assessment skipped: no index provided')}
    if state["debate_round"] == 1:
        return defend(state, ctx, owner)
    p = _paper(state["paper_id"], ctx)
    box = ToolBox(p, owner, state["replans"], backend=getattr(ctx, "tool_backend", None),
                  ctx=ctx if owner == "locator" else None, tier=state.get("tier", "small"))
    plan = state.get("plan") or {}
    task = (f"Paper: {p['meta']['title']} (DOI {p['meta']['doi']})\n"
            f"Study type: {plan.get('study_type', 'unknown')}\nFocus: {plan.get('focus', '')}")
    attempts = state.get("recovery", {}).get("attempts", [])
    if attempts:
        mine = []
        for request in attempts[-1]["requests"]:
            if request["owner"] != owner:
                continue
            candidates = exclusion_candidates(request["target"], p) if request["kind"] == "fact" else []
            mine.append({**request, "candidate_quotes": candidates} if candidates else request)
        offered = any("candidate_quotes" in request for request in mine)
        task += "\nTARGETED RECOVERY: " + json.dumps(mine)
        if offered:
            task += ("\ncandidate_quotes are exact sentences of this paper found by code. Cite one verbatim (with its "
                     "section) if it supports your value; if they show repeated sampling or new measurements, "
                     "change the value instead of repeating it.")
        task += "\nUse a targeted tool action to resolve each gap. Reuse existing evidence when sufficient; do not repeat broad searches."
    if state["reflections"]:
        task += "\nLessons from earlier attempts: " + " | ".join(state["reflections"][-3:])
    prior = None
    if attempts and ctx.cfg.working_memory:
        memory_note = working_memory.summary(state, owner)
        if memory_note:
            task += "\n" + memory_note
        prior = working_memory.prior_calls(state["tool_log"], owner)
    transcript = _react(ctx, p, owner, owner, prompts.OWNER_STEP[owner], task, box,
                        ctx.cfg.max_react_steps, state["tier"], prior=prior,
                        serve_repeats=ctx.cfg.working_memory)
    schema = deepcopy(owner_schema(owner))
    tool_ids = [entry["id"] for entry in box.calls if valid_tool_ref(entry["id"], box.calls)]
    tool_ids += [ref for ref in box.served if valid_tool_ref(ref, state["tool_log"])]
    if tool_ids:
        for fact in schema["properties"]["facts"]["properties"].values():
            fact["properties"]["evidence"]["items"]["properties"]["tool_call_id"]["enum"] = tool_ids
    final = ctx.llm.complete(f"{owner}.final", p["id"], prompts.OWNER_STEP[owner],
                             task + "\n\nTranscript:\n" + "\n".join(transcript) + "\n\n"
                             + prompts.OWNER_FINAL, schema, tier=state["tier"])
    facts = {f: {**final["facts"][f], "owner": owner} for f in facts_of(owner) if f in final["facts"]}
    snapped = snap_evidence(facts, p)
    upd = {"facts": facts, "tool_log": box.calls, "trajectories": [box.trajectory],
           **_done(owner, f"{len(box.calls)} tool calls -> "
                   + ", ".join(f"{f}={v['value']}" for f, v in facts.items())
                   + (f"; quotes replaced by the paper's sentence: {', '.join(snapped)}" if snapped else ""))}
    if owner == "reader":
        upd["necessary"] = final.get("necessary", {})
        upd["identifier_assignments"] = final.get("identifier_assignments", {})
    return upd


# Values that exclude a paper (NA/MO) or deny data existence need evidence about THIS study.
EXCLUSION_VALUES = {'in_domain': {'no'}, 'empirical': {'model_only'},
                    'granularity': {'aggregate', 'individual_single_timepoint'}, 'data_exists': {'no'}}
BACKGROUND_HEADING = re.compile(
    r'(?i)^\W*(?:\d+(?:\.\d+)*\.?\s*)?(?:introduction|background|related work|references?|bibliography|'
    r'literature cited|acknowledg\w*|elife assessment|public reviews?|peer review\w*|reviewer\w*|'
    r'recommendations for the authors|author response)\b')


@lru_cache(maxsize=64)
def _heading_blocks(text):
    """(nearest heading of any level, normalized text) blocks of a paper."""
    blocks, heading, lines = [], 'Title', []
    for line in text.splitlines():
        m = re.match(r'^#{1,6}\s+(.*)', line)
        if m:
            blocks.append((heading, normalize('\n'.join(lines))))
            heading, lines = m.group(1).strip(), []
        else:
            lines.append(line)
    blocks.append((heading, normalize('\n'.join(lines))))
    return tuple(blocks)


def quote_headings(quote, paper):
    q = normalize(quote).rstrip('.')
    return [h for h, body in _heading_blocks(paper['text']) if q and q in body]


def _unseen_sheets(inspection):
    seen, known = {}, {}
    for p in inspection.get('previews', []):
        key = (p.get('url'), p.get('file'))
        if p.get('sheets'):
            known[key] = set(p['sheets'])
            seen.setdefault(key, set()).add(p.get('sheet'))
    return sum(len(known[k] - seen.get(k, set())) for k in known)


SAMPLING_TERMS = re.compile(
    r'(?i)\bsingle\b|\bonce\b|\bone (?:sample|specimen|time ?point|measurement|visit|swab)|cross.?sectional|'
    r'\bbaseline\b|\bpool(?:ed|s|ing)?\b|aggregat|summar|per (?:group|cohort|week|day)|'
    # a summary statistic only describes the data level when it summarizes a measurement, not age or sex
    r'(?:\bmean\b|\bmedian\b|\baverage)\s+(?:\w+\s+){0,2}(?:viral|virus|rna|load|ct\b|cq\b|titr?e|copies|shedding|concentration)|'
    r'\bweekly\b|\bincidence\b|\bprevalence\b|\bproportion|\bcounts?\b|at (?:admission|enrol?lment|diagnosis|presentation)|'
    r'first (?:positive )?(?:sample|specimen|test)|\bindividual|\bper (?:patient|participant|animal)|\brepeated\b|\bserial\b|'
    r'\blongitudinal\b|\bdaily\b|time ?points?|follow.?up|\bsampling\b|each (?:day|week|visit)|every (?:day|week|\d+)|'
    r'(?:samples?|specimens?|swabs?) (?:were |was )?(?:collected|taken|obtained|tested)|'
    # study designs that by themselves describe the level of the data
    r'meta.?analys|systematic review|\breview\b|sensitivity|specificity|diagnostic accuracy|predictive value|'
    r'(?:cases|deaths) (?:were |have been )?reported|included studies|\bstudies\b')
NO_DATA_STATEMENT = re.compile(
    r'(?i)not (?:publicly )?(?:available|shared|deposited|provided|reported|collected|measured)|'
    r'no (?:individual|raw|patient.level|participant.level)[- ]?(?:level )?data|unavailable|cannot be shared|'
    r'were not (?:quantified|measured|collected)|only (?:summary|aggregate)|'
    r'no (?:new )?(?:samples?|data|measurements?|specimens?) (?:were|was) (?:collected|generated|obtained|measured)')


def exclusion_issue(fact, value, evidence, paper, state):
    """Why an excluding fact value is not established for this study, or None."""
    if value not in EXCLUSION_VALUES.get(fact, ()):
        return None
    quotes = [e for e in evidence if e.get('quote')]
    if quotes and not any(e.get('tool_call_id') for e in evidence):
        places = [quote_headings(e['quote'], paper) for e in quotes]
        if all(p and all(BACKGROUND_HEADING.match(h) for h in p) for p in places):
            where = ', '.join(sorted({h for p in places for h in p}))
            return (f'quoted only from {where}, which describes background or other work; '
                    "cite this study's own methods or results")
    if fact == 'granularity':
        # Verification itself (table preview or figure image) checks repeated individual measurements;
        # source review never runs once a paper is excluded, so it cannot be required here.
        conflict = [e['id'] for e in state.get('tool_log', []) if e.get('tool') == 'verify_data_access'
                    and e.get('result', {}).get('status') == 'verified']
        if conflict:
            return f'conflicts with verified individual-level source {conflict[0]}'
        if quotes and not any(SAMPLING_TERMS.search(e['quote']) for e in quotes):
            return 'quoted evidence does not describe how often or at what level samples were measured'
    if fact == 'data_exists':
        # Failed searches or rejected figures do not show absence; an explicit statement does.
        if not any(NO_DATA_STATEMENT.search(e.get('quote', '')) for e in quotes):
            return ('absence of usable data needs an explicit statement in the paper; failed searches or '
                    'unusable figures only show where the data are not')
        inspection = state.get('inspection') or {}
        gaps = [f"inspection {inspection['status']}"] if inspection.get('status') in ('budget_limited', 'blocked') else []
        if (unseen := _unseen_sheets(inspection)):
            gaps.append(f'{unseen} workbook sheets not previewed')
        if gaps:
            return 'absence of usable data is not established: ' + '; '.join(gaps)
    return None


def granularity_from_verified_source(facts, tool_log):
    """{'granularity': individual_longitudinal} when the Reader excluded on granularity but a source
    was verified, else {}.

    'verified' means repeated measurements per individual were checked: a table by verify_table, a
    figure by visual inspection (caption-only figures are 'source_verified' and do not count). The
    verifier used to reject the exclusion and re-plan the Reader, who repeated it until the budget ran
    out (Zhao, Liu, Kujawski, Danis and Woelfel 2020; OPKC DE/DE-NEA). The checked source settles it;
    whether it measures the pathogen is still decided by source review."""
    current = facts.get('granularity') or {}
    if current.get('value') not in EXCLUSION_VALUES['granularity']:
        return {}
    verified = [e['id'] for e in tool_log if e.get('tool') == 'verify_data_access'
                and (e.get('result') or {}).get('status') == 'verified']
    if not verified:
        return {}
    return {'granularity': {**current, 'value': 'individual_longitudinal',
                            'evidence': [{'tool_call_id': verified[0]}]}}


_SPECIMEN = re.compile(r'(?i)sampl|specimen|swab|serum|plasma|blood|saliva|sputum|stool|faec|fec|urine|lavage|wash|'
                       r'viral|virus|rna\b|load|titr|\bct\b|\bcq\b|pcr|culture|shedding|isolat')
_SERIAL = re.compile(r'(?i)serial(?![\s-]+intervals?)|daily|consecutive|repeated|longitudinal|every (?:day|other day|\d+)|each day|'
                     r'follow.?up|days? (?:after|post|since)|time ?points?|\bday \d+')
_SPECIMEN_WORD = (r'(?:samples?|specimens?|swabs?|washes|wash|lavages?|aspirates?|serum|sera|plasma|blood|sputum|'
                  r'stools?|faeces|feces|urine|saliva|milk)')
_COLLECTED = re.compile(rf'(?i)\b{_SPECIMEN_WORD}\b[^.]{{0,80}}?\b(?:(?:were|was|are|is)\s+(?:\w+\s+)?)?'
                        rf'(?:collected|obtained|taken|drawn|sampled|performed)\b|\b(?:collected|obtained|took|drew)\b[^.]{{0,40}}\b{_SPECIMEN_WORD}\b')
# Laboratory processing ("plates were evaluated for cytopathic effect daily") is not the sampling design.
_LAB_PROCESS = re.compile(r'(?i)cytopathic|\bcpe\b|\bplates?\b|monolayers?|incubat|dilutions?|\bwells?\b|'
                          r'centrifug|stored at|frozen|passag')
_STUDY_DESIGN = {
    # empirical = model_only: the authors describing their own model, or saying their data came from elsewhere
    'empirical': re.compile(
        r'(?i)\bwe (?:developed|built|constructed|used|fitted|fit|propose|present|formulated|parameteri[sz]ed|'
        r'simulated|estimated)\b[^.]{0,150}\b(?:model|simulation|framework|parameters?)|mathematical model|'
        r'agent.based|compartmental|stochastic model|\bsimulat(?:ed|ions?)\b|'
        r'(?:data|cases|measurements) (?:were|was) (?:obtained|taken|extracted|collated|digitized) from|'
        r'publicly available data|previously (?:published|reported|described) (?:data|studies|cohort)'),
    # in_domain = no: the authors calling their work a review/commentary, or an in-vitro design of their own
    'in_domain': re.compile(
        r'(?i)\b(?:this|we|our|the present) (?:review|systematic review|perspective|commentary|meta.?analysis)|'
        r'\bwe (?:review|summari[sz]e|searched|discuss)\b|this (?:article|perspective|commentary|editorial) |'
        r'\b(?:we|our)\b[^.]{0,80}\b(?:in vitro|cell lines?|cell cultures?)\b'),
}
CANDIDATE_FACTS = ('granularity', 'empirical', 'in_domain')
MAX_CANDIDATES = 6


def exclusion_candidates(fact, paper):
    """Exact sentences of this study's own sections that can decide `fact`, found by code.

    A re-plan used to get only the verifier's complaint, and the Reader repeated an enrollment count
    as granularity evidence or wrote its own summary ("The study is a modeling effort ...") as a quote
    for model_only. These are real sentences the Reader can quote -- or that show its value is wrong.
    Granularity: sampling-design sentences, serial sampling first; empirical/in_domain: design sentences."""
    if fact not in CANDIDATE_FACTS:
        return []
    found, seen = [], set()
    for section, body in (paper.get('sections') or {}).items():
        if BACKGROUND_HEADING.match(section) or not body:
            continue
        for sentence in _sentences(body):
            if len(sentence) < 30 or len(sentence) > 400 or normalize(sentence) in seen:
                continue
            if fact == 'granularity':
                if not (SAMPLING_TERMS.search(sentence) and _SPECIMEN.search(sentence)) or _LAB_PROCESS.search(sentence):
                    continue
                if re.search(r'(?i)serial[\s-]+intervals?', sentence) and not _COLLECTED.search(sentence):
                    continue   # the epidemiological serial interval is not a sampling schedule
                # 'Swabs were collected daily' first, then other collection sentences, then serial wording.
                rank = (0 if _COLLECTED.search(sentence) else 2) + (0 if _SERIAL.search(sentence) else 1)
            elif _STUDY_DESIGN[fact].search(sentence):
                rank = 0 if re.search(r'(?i)\b(?:we|our|this (?:study|review|article))\b', sentence) else 1
            else:
                continue
            if quote_in_paper(sentence, paper):
                seen.add(normalize(sentence))
                found.append((rank, len(found), {'section': section, 'quote': sentence}))
    return [item for _, _, item in sorted(found, key=lambda x: x[:2])][:MAX_CANDIDATES]


ON_REQUEST_STATEMENT = re.compile(
    r'(?i)\b(?:data|datasets?|data ?set)\b[^.;]{0,200}?\b(?:available|provided|shared|obtained|accessible|released)\b'
    r'[^.;]{0,100}?\b(?:up)?on\s+(?:a\s+)?(?:reasonable\s+)?request\b'
    r'|\bdata(?: sharing| access)?\b[^.;]{0,150}?\b(?:may|can|should)\s+(?:contact|write to|e-?mail)\b')


def on_request_statement(tool_log):
    """The first tool call whose result states that this study's data are available on request."""
    for entry in tool_log:
        if entry.get('tool') not in {'read_section', 'find_data_links', 'search_paper'}:
            continue
        result = entry.get('result')
        if isinstance(result, dict):
            if result.get('error'):
                continue
            result = result.get('data_availability_statement') or result.get('text') or json.dumps(result)
        for sentence in re.split(r'(?<=[.;])\s+', str(result or '')):
            if ON_REQUEST_STATEMENT.search(sentence) and not NO_DATA_STATEMENT.search(sentence):
                return entry
    return None


def promote_on_request(facts, tool_log, unsupported):
    """An explicit on-request statement establishes that eligible data exist (DE-NEA, rule R5).

    The Locator often keeps data_exists=maybe after a failed preview even though the paper says the
    individual-level data are available on request. Only applies once scientific eligibility is
    supported and no public source was verified; returns the changed facts or None."""
    values = _values(facts)
    if values.get('data_exists') != 'maybe' or values.get('access') not in {'on_request', 'unknown'}:
        return None
    if assess_eligibility(values)['status'] != 'eligible' or any(
            u['fact'] in {'in_domain', 'empirical', 'granularity'} for u in unsupported):
        return None
    if any(e.get('tool') == 'verify_data_access' and (e.get('result') or {}).get('status')
           in {'verified', 'source_verified'} for e in tool_log):
        return None
    entry = on_request_statement(tool_log)
    if not entry:
        return None
    evidence = [{'tool_call_id': entry['id']}]
    return {f: {**facts[f], 'value': v, 'evidence': evidence}
            for f, v in (('data_exists', 'yes'), ('access', 'on_request'))}


def verifier(state, ctx):
    """No LLM: check every piece of evidence, then derive the label by rules."""
    p = _paper(state["paper_id"], ctx)
    from .inspection import validated_identifier_assignments
    assignments = validated_identifier_assignments(state.get("identifier_assignments", {}), p, state["tool_log"])
    necessary = dict(state["necessary"])
    if necessary.get("IndivID") == "assignable" and "IndivID" not in assignments:
        necessary["IndivID"] = "missing"
    unsupported = []
    for f, allowed in FACT_VALUES.items():
        if f == "kb_relation" and not kb_enabled(ctx):continue
        d = state["facts"].get(f)
        if d is None:
            unsupported.append({"fact": f, "reason": "not reported"})
            continue
        if d.get("value") not in allowed:
            unsupported.append({"fact": f, "reason": f"invalid value {d.get('value')!r}"})
            continue
        ok, why = evidence_ok(d.get("evidence", []), p, state["tool_log"])
        if not ok:
            unsupported.append({"fact": f, "reason": why})
        elif (issue := exclusion_issue(f, d.get("value"), d.get("evidence", []), p, state)):
            unsupported.append({"fact": f, "reason": issue})
    facts = state["facts"]
    corrected = granularity_from_verified_source(facts, state["tool_log"])
    if corrected:
        facts = {**facts, **corrected}
        unsupported = [u for u in unsupported if u["fact"] != "granularity"]
    promoted = promote_on_request(facts, state["tool_log"], unsupported)
    if promoted:
        facts = {**facts, **promoted}
        unsupported = [u for u in unsupported if u["fact"] not in promoted]
    access_check = assess_access(facts, state["tool_log"], state.get("source_reviews", {}))
    from .provenance import remaining_access
    coverage = state.get("data_coverage") if kb_enabled(ctx) else creation_coverage()
    access_check = remaining_access(access_check, state.get("data_provenance", {}), coverage or {})
    label, rule, deciding = derive_label(_values(facts), necessary, coverage)
    waived = []
    if label in {"NA", "MO"}:
        # An exclusion rests only on its deciding fact (e.g. in_domain for R1, empirical for R2).
        # Gaps in other facts -- such as an unstated data absence -- cannot change the label,
        # so they must not block the Critic or force re-plans.
        waived = [u for u in unsupported if u["fact"] not in deciding]
        unsupported = [u for u in unsupported if u["fact"] in deciding]
    if label not in {"NA", "MO", "DAI"} and not any(
            u['fact'] in {'in_domain', 'empirical', 'granularity'} for u in unsupported):
        unsupported.extend({"fact": "access", "reason": reason} for reason in access_check['issues'])
    dai_gaps = label == "DAI" and any(u["fact"] in {"in_domain", "empirical", "granularity", "kb_relation"}
                                          for u in unsupported)
    if (label in {"DE", "DE-NEA"} and unsupported) or dai_gaps or any(u["fact"] in deciding for u in unsupported):
        label, rule = "DME", "R0: evidence or access verification unresolved"
        deciding = sorted({u['fact'] for u in unsupported})
    compatibility = assess_compatibility(necessary)
    missing_fields = compatibility["missing_fields"]
    eligibility = assess_eligibility(_values(facts))
    scientific_gaps = sorted({u["fact"] for u in unsupported
                              if u["fact"] in {"in_domain", "empirical", "granularity"}})
    if scientific_gaps:
        eligibility = {"status": "uncertain", "label": "DME",
                       "rule": "Scientific eligibility evidence unresolved", "deciding": scientific_gaps}
    checks = {"opkc_compatibility": compatibility,
              "screening_eligibility": eligibility,
              "database_coverage": coverage or {"status":"unknown", "verified":False},
              "access_policy": {k: access_check[k] for k in ("access", "status", "contact_basis", "issues")}}
    if label in {"NA", "MO", "DAI"}:
        missing_fields = []
    msg = f"label {label} ({rule})"
    if unsupported:
        msg += "; UNSUPPORTED " + "; ".join(f"{u['fact']}: {u['reason']}" for u in unsupported)
    if waived:
        msg += "; not deciding this exclusion: " + ", ".join(sorted({u['fact'] for u in waived}))
    if promoted:
        msg += (f"; data_exists=yes, access=on_request from the on-request statement in "
                f"{promoted['data_exists']['evidence'][0]['tool_call_id']}")
    if corrected:
        msg += (f"; granularity=individual_longitudinal from verified source "
                f"{corrected['granularity']['evidence'][0]['tool_call_id']} "
                f"(reader said {state['facts']['granularity']['value']})")
    changed = {**corrected, **(promoted or {})}
    return {**({"facts": changed} if changed else {}),"necessary": necessary, "identifier_assignments": assignments,
            "check_results": checks, "data_coverage":coverage, "missing_fields": missing_fields, "data_access": access_check, "unsupported": unsupported, "label": label, "rule": rule, "deciding": deciding,
            **_done("verifier", msg)}


def _deciding_view(state):
    tl = {e["id"]: e for e in state["tool_log"]}
    lines = []
    for f in state["deciding"]:
        d = state["facts"][f]
        ev = []
        for it in d["evidence"]:
            if it.get("quote"):
                ev.append(f"quote: \"{it['quote']}\"")
            elif it.get("tool_call_id") in tl:
                ev.append(_fmt_tool(tl[it["tool_call_id"]], 300))
        lines.append(f"- {f} = {d['value']} (owner: {d['owner']}); evidence: " + " | ".join(ev))
    if state.get("data_coverage"):
        lines.append("Verified data-coverage assessment: " + json.dumps(state["data_coverage"]))
    return "\n".join(lines)


def critic(state, ctx):
    p = _paper(state["paper_id"], ctx)
    tools = "\n".join(_fmt_tool(e, 300) for e in state["tool_log"]) or "(none)"
    if state["debate_round"] == 0:
        user = (f"PAPER:\n{p['text']}\n\nTOOL LOG:\n{tools}\n\nLABEL-DECIDING FACTS "
                f"(proposed label {state['label']}):\n{_deciding_view(state)}")
        out = ctx.llm.complete("critic", p["id"], prompts.CRITIC, user, VERDICTS_SCHEMA, tier=state["tier"])
        challenges, dropped = {}, []
        for v in out["verdicts"]:
            if v["fact"] not in state["deciding"] or v["position"] != "challenge":
                continue
            ok, _ = evidence_ok(v.get("evidence", []), p, state["tool_log"])
            if ok and v.get("proposed_value") in FACT_VALUES[v["fact"]]:
                challenges[v["fact"]] = v
            else:
                dropped.append(v["fact"])
        msg = (("review incomplete" if dropped else "agrees with all label-deciding facts") if not challenges
               else "challenges " + ", ".join(f"{f} -> {c['proposed_value']}" for f, c in challenges.items()))
        if dropped:
            msg += f" (dropped unsupported challenge on {dropped})"
        return {"challenges": challenges, "critic_agreed": not challenges and not dropped,
                "unresolved": dropped,
                "debate_round": 1 if challenges else 3,
                "debate": [{"round": 0, "cycle": state["replans"], "critic": out["verdicts"]}], **_done("critic", msg)}

    # final round (debate_round == 2)
    responses = [r for d in state["debate"] if d.get("round") == 1 and d.get("cycle", 0) == state["replans"] for r in d["responses"]]
    user = (f"PAPER:\n{p['text']}\n\nTOOL LOG:\n{tools}\n\nYOUR CHALLENGES:\n"
            + json.dumps(state["challenges"], indent=1)
            + "\n\nOWNER RESPONSES:\n" + json.dumps(responses, indent=1))
    out = ctx.llm.complete("critic.final", p["id"], prompts.CRITIC + "\n\n" + prompts.CRITIC_FINAL,
                           user, VERDICTS_SCHEMA, tier=state["tier"])
    final = {v["fact"]: v for v in out["verdicts"]}
    unresolved = list(state["unresolved"])
    for f, ch in state["challenges"].items():
        v = final.get(f)
        if not v:
            unresolved.append(f)
        elif v["position"] == "challenge":
            ok, _ = evidence_ok(v.get("evidence", []), p, state["tool_log"])
            if (not ok or v.get("proposed_value") not in FACT_VALUES[f]
                    or state["facts"][f]["value"] != v.get("proposed_value")):
                unresolved.append(f)
    return {"unresolved": unresolved, "debate_round": 3,
            "debate": [{"round": 2, "cycle": state["replans"], "critic": out["verdicts"]}],
            **_done("critic", "final: " + (f"still disputes {unresolved}" if unresolved else "all challenges resolved"))}


def defend(state, ctx, owner):
    """An owner answers the Critic, optionally re-checking with its tools."""
    p = _paper(state["paper_id"], ctx)
    mine = {f: c for f, c in state["challenges"].items() if FACT_OWNER[f] == owner}
    box = ToolBox(p, owner, "d" if state["replans"] == 0 else f"d{state['replans']}", backend=getattr(ctx, "tool_backend", None),
                  ctx=ctx if owner == "locator" else None, tier=state.get("tier", "small"))
    task = ("CHALLENGES TO YOUR FACTS:\n" + json.dumps(mine, indent=1)
            + "\n\nYOUR CURRENT FACTS:\n"
            + json.dumps({f: state["facts"][f] for f in mine}, indent=1))
    transcript = _react(ctx, p, owner, f"{owner}.defend", prompts.DEFEND, task, box,
                        ctx.cfg.defend_steps, state["tier"],
                        prior=working_memory.prior_calls(state["tool_log"], owner) if ctx.cfg.working_memory else None,
                        serve_repeats=ctx.cfg.working_memory)
    out = ctx.llm.complete(f"{owner}.defend", p["id"], prompts.DEFEND,
                           task + "\n\nTranscript:\n" + "\n".join(transcript), DEFEND_SCHEMA,
                           tier=state["tier"])
    log = state["tool_log"] + box.calls
    facts, flips, notes = {}, [], []
    for r in out["responses"]:
        f = r["fact"]
        if f not in mine:
            continue
        old = state["facts"][f]
        new_items = [e for e in r.get("evidence", []) if e not in old["evidence"]]
        ok, _ = evidence_ok(new_items, p, log)
        if r.get("changed") and r.get("value") != old["value"]:
            if ok and r["value"] in FACT_VALUES[f]:
                facts[f] = {"value": r["value"], "evidence": r["evidence"], "owner": owner}
                notes.append(f"{f}: {old['value']} -> {r['value']} (new evidence)")
            else:
                flips.append(f)  # persuaded without evidence (Du et al.)
                notes.append(f"{f}: tried to change without new evidence; kept {old['value']}")
        else:
            if ok:
                facts[f] = {**old, "evidence": old["evidence"] + new_items}
            notes.append(f"{f}: kept {old['value']}")
    return {"facts": facts, "tool_log": box.calls, "trajectories": [box.trajectory], "flips_without_evidence": flips,
            "defended": [owner], "debate_round": 2,
            "debate": [{"round": 1, "cycle": state["replans"], "owner": owner, "responses": out["responses"]}],
            **_done(f"{owner}(defend)", "; ".join(notes) or "no response")}


def gate(state, ctx):
    """Keep supported decisions, queue technical recovery, or request curator judgment."""
    reasons = []
    if state.get("missing_fields"):
        reasons.append("Required fields unresolved after targeted retries: " + ", ".join(state["missing_fields"]))
    relevant_unsupported = [u for u in state["unsupported"] if state["label"] not in {"NA","MO"} or u["fact"] in state["deciding"]]
    if relevant_unsupported:
        reasons.append("unsupported after re-plans: " + ", ".join(u["fact"] for u in relevant_unsupported))
    rel = state["facts"].get("kb_relation", {}).get("value")
    # A DAI resting only on curator-established inclusion (OPKC-curated records under the paper's DOI, or
    # links confirmed in KB studies.csv) with the Critic's confirmation is accepted without review.
    from .provenance import inclusion_established
    established = state["label"] == "DAI" and inclusion_established(state.get("data_coverage", {}))
    if state["label"] not in {"NA","MO"} and kb_enabled(ctx) and rel and rel not in {"new", "unknown"} and not established:
        reasons.append(f"KB match (kb_relation={rel}); KB matches are always reviewed")
    if state.get("data_coverage", {}).get("status") == "all" and not established:
        reasons.append("Verified source-data inclusion; DAI requires curator review")
    if state.get("data_coverage", {}).get("issues"):
        reasons.extend(state["data_coverage"]["issues"])
    if state["unresolved"]:
        reasons.append("Unresolved Critic review on " + ", ".join(state["unresolved"]))
    if state["flips_without_evidence"]:
        reasons.append("changed without new evidence: " + ", ".join(state["flips_without_evidence"]))
    if state["label"] in ("NA", "MO") and not state["critic_agreed"]:
        reasons.append(f"rejection label {state['label']} without Critic agreement")
    proposed = state["label"] if state["label"] != "DME" else None
    label, rule = state["label"], state["rule"]
    if state["unresolved"] or state["flips_without_evidence"] or (
            label in {"NA", "MO"} and not state["critic_agreed"]):
        label, rule = "DME", "R0: unresolved evidence or exclusion; curator must decide"
    if state.get('data_access', {}).get('status') == 'source_verified':
        if any(src.get('layout_unresolved') for src in state['data_access'].get('sources', [])):
            reasons.append("table layout unresolved: a public individual-kinetics table was found but its columns "
                           "could not be mapped; confirm the table and map it before extraction")
        else:
            reasons.append("figure location verified; extraction method needs visual confirmation")
    if label == "DME":
        reasons.append("uncertain eligibility, data or access; decision remains pending")

    signals = {"router_unanimous": state["route"] == "fast", "replans": state["replans"],
               "critic_agreed": state["critic_agreed"], "unsupported_facts": len(state["unsupported"]),
               "flips_without_evidence": len(state["flips_without_evidence"])}
    score = 1.0 - 0.1 * state["replans"] - (0 if state["critic_agreed"] else 0.1) \
        - 0.3 * len(state["unsupported"]) - 0.2 * len(state["unresolved"])
    question = None
    if reasons:
        heading = f"Proposed label {proposed}" if proposed else "No supported label yet"
        action = f"Accept {proposed}, or give the correct label?" if proposed else "Provide a supported label, or leave review pending."
        question = (f"{heading} ({rule}). Reason for review: "
                    f"{'; '.join(reasons)}. {action}\n"
                    f"Evidence:\n{_deciding_view(state)}")
    structured = []
    for reason in reasons:
        code, facts = ('review_required', list(state['deciding']))
        if reason.startswith('Required fields'):code, facts = 'required_fields', list(state.get('missing_fields',[]))
        elif reason.startswith('unsupported'):code, facts = 'unsupported_facts', sorted({u['fact'] for u in relevant_unsupported})
        elif reason in state.get('data_coverage',{}).get('issues',[]):code, facts = 'kb_coverage', ['kb_relation']
        elif reason.startswith('KB match') or reason.startswith('Verified source-data'):code, facts = 'kb_match', ['kb_relation']
        elif reason.startswith('figure'):code, facts = 'visual_confirmation', ['access']
        elif reason.startswith('table layout'):code, facts = 'layout_mapping', ['access']
        elif 'Critic' in reason:code = 'critic_disagreement'
        elif reason.startswith('changed'):code = 'changed_without_evidence'
        structured.append({'code':code,'facts':facts,'detail':reason})
    resolution = verification_resolution({**state, "label": label, "review_reasons": structured}, bool(reasons))
    if resolution["route"] == "recovery_needed":
        question = heading + ". Verification recovery queued; no final label. " + "; ".join(task["question"] for task in resolution["tasks"])
    return {"label": label, "proposed_label":proposed, "review_reasons":structured,
            "rule": rule, "escalate_reasons": reasons, "question": question,
            "confidence": {"score": round(max(0.0, min(1.0, score)), 2), "signals": signals,
                           "kind":"heuristic", "calibrated":False, "used_for_review":False},
            **_done("gate", ("ESCALATE: " + "; ".join(reasons)) if reasons else "auto-accept")}


def parse_curator_answer(answer, proposed):
    """Accepts '', 'accept', a label, or a dict {'label':..., 'note':...}."""
    from .schema import LABELS
    if isinstance(answer, dict):
        label = answer.get("label") or proposed
        if label not in LABELS:
            raise ValueError(f"invalid or retired label {label!r}; use DME for uncertainty")
        return {"decision": "accept" if label == proposed else "override",
                "label": label, "note": answer.get("note", "")}
    text = (answer or "").strip()
    first = text.split()[0].rstrip(".,:;") if text else ""
    if not text or first.lower() in ("accept", "yes", "y", "ok"):
        return {"decision": "accept", "label": proposed, "note": text}
    if first.upper() == "DME*":
        raise ValueError("DME* is retired; use DME for uncertainty")
    if first.upper() in LABELS:
        label = first.upper()
        return {"decision": "accept" if label == proposed else "override", "label": label,
                "note": text[len(first):].strip()}
    return {"decision": "accept", "label": proposed, "note": text}


RECORD_SCHEMA_VERSION = VOCABULARY["version"]
_CORE = Path(__file__).resolve().parent


def _short_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _kb_match(state):
    """The KB record behind kb_relation, read from the Librarian's cited kb_lookup results."""
    coverage = state.get("data_coverage", {})
    if coverage.get("mode") == "creation":return None
    if coverage.get("matches"):
        match = coverage["matches"][0]
        row = next((r for r in coverage.get("kb_records",[]) if r["record_id"]==match["kb_record_id"]), {})
        return {"study_id":row.get("study_id"), "doi":row.get("doi"), "title":row.get("title"),
                "cohort":row.get("cohort") or None, "kb_status":None,
                "relation":state["facts"].get("kb_relation",{}).get("value", "unknown"),
                "found_by":next((c["id"] for c in state["tool_log"] if c["tool"]=="kb_lookup"
                    and any(m.get("record_id")==match["kb_record_id"] for m in c["result"].get("matches",[]))), None)}
    fact = state["facts"].get("kb_relation") or {}
    if fact.get("value") in (None, "new"):
        return None
    cited = {e.get("tool_call_id") for e in fact.get("evidence", [])}
    for entry in state["tool_log"]:
        if entry["id"] in cited and entry["tool"] == "kb_lookup":
            matches = (entry["result"] or {}).get("matches") or []
            if matches:
                m = matches[0]
                return {"study_id": m.get("study_id"), "doi": m.get("doi"), "title": m.get("title"),
                        "cohort": m.get("cohort") or None, "kb_status": m.get("status"),
                        "relation": fact["value"], "found_by": entry["id"]}
    return None


def _leads(state):
    """References worth scanning: citation markers in quotes behind a reuses_others/model_only fact."""
    leads = []
    f = state["facts"].get("empirical") or {}
    if f.get("value") in ("reuses_others", "model_only"):
        for ev in f.get("evidence", []):
            for ref in re.findall(r"\[(\d+(?:[,\u2013-]\s*\d+)*)\]", ev.get("quote", "")):
                leads.append({"type": "REF", "citation": f"[{ref}]", "why": "data source of a re-analysis",
                              "quote": ev["quote"]})
    return leads


def _open_questions(state):
    qs = [f"{u['fact']}: {u['reason']}" for u in state["unsupported"]]
    qs += [f"{f}: unresolved Critic review" for f in state["unresolved"]]
    qs += [f"{f}: changed without new evidence" for f in state["flips_without_evidence"]]
    qs += [f"Necessary field {k} is missing" for k, v in (state["necessary"] or {}).items() if v == "missing"]
    if state["question"] and not state["curator_answer"]:
        qs.append(state["question"].split("\n")[0])
    return qs


def verification_resolution(state, pending):
    """Route technical gaps to queued recovery, without claiming they are resolved."""
    if not pending:
        return {'route': 'resolved', 'tasks': []}
    tasks = []
    if state.get('missing_fields'):
        tasks.append({'type': 'recover_field_evidence', 'fields': state['missing_fields'],
                      'status': 'queued', 'question': 'Inspect selected source headers, footnotes and methods for: ' + ', '.join(state['missing_fields']) + '.'})
    unsupported = sorted({item['fact'] for item in state.get('unsupported', [])
                          if state['label'] not in {'NA', 'MO'} or item['fact'] in state['deciding']})
    if unsupported:
        tasks.append({'type': 'recover_deciding_evidence', 'fields': unsupported,
                      'status': 'queued', 'question': 'Retrieve evidence for deciding facts: ' + ', '.join(unsupported) + '.'})
    if state.get('data_access', {}).get('status') == 'source_verified' and not any(
            src.get('layout_unresolved') for src in state['data_access'].get('sources', [])):
        tasks.append({'type': 'inspect_figure', 'fields': ['access'], 'status': 'queued',
                      'question': 'Inspect figure axes, units, empirical observations and individual time linkage.'})
    judgment = any(reason['code'] in {'critic_disagreement', 'changed_without_evidence', 'kb_match', 'kb_coverage'}
                   for reason in state.get('review_reasons', []))
    return {'route': 'human_review' if judgment or not tasks else 'recovery_needed', 'tasks': tasks}


def finalize(state, ctx):
    p = _paper(state["paper_id"], ctx)
    ans = state["curator_answer"]
    final_label = ans["label"] if ans else state["label"]
    if final_label == "DAI" and not kb_enabled(ctx):
        raise ValueError("DAI requires an explicitly configured KB index and verified coverage.")
    meta = p["meta"]
    proposed = state.get('proposed_label',state['label'] if state['label']!='DME' else None)
    pending = bool(state['escalate_reasons']) and ans is None or final_label=='DME'
    resolution = verification_resolution(state, pending)
    supplement_tasks = _supplement_requests(state, ctx, p) if final_label in {'DE', 'DE-NEA', 'DME'} else []
    record = {
        "schema_version": RECORD_SCHEMA_VERSION,
        "record_id": f"scr-{p['id']}-{uuid.uuid4().hex[:8]}",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "paper_id": p["id"],
        "paper": {"doi": meta["doi"], "title": meta["title"], "is_preprint": meta["is_preprint"],
                  "version": meta["version"], "source_url": meta.get("source_url"),
                  "retrieved_at": meta.get("retrieved_at"),
                  "content_hash": "sha256:" + hashlib.sha256(p["text"].encode()).hexdigest()},
        "label": {"status": final_label, "derived": state["label"], "rule": state["rule"]},
        "proposed_label":proposed,
        "final_label":None if pending else final_label,
        "review_status":"pending" if pending else "resolved" if ans else "not_required",
        "review_reasons":state.get('review_reasons',[]),
        "verification_resolution":resolution,
        "kb_match": _kb_match(state),
        "facts": state["facts"],
        "necessary_fields": state["necessary"],
        "data_access": state.get("data_access", {}),
        "inspection": state.get("inspection", {}),
        "necessary_evidence": state.get("necessary_evidence", {}),
        "identifier_assignments": state.get("identifier_assignments", {}),
        "source_reviews": state.get("source_reviews", {}),
        "data_provenance": state.get("data_provenance", {}),
        "data_coverage": state.get("data_coverage", {}),
        "schema_vocabulary": {"version":VOCABULARY["version"], "source":VOCABULARY["source"]},
        "field_mappings": accepted_mappings(state["necessary"],state.get("necessary_evidence",{}),p,state["tool_log"]),
        "check_results": state.get("check_results", {}),
        "reconciliation": state.get("reconciliation", {}),
        "recovery": {**state.get("recovery", {"attempts": []}), "stop_reason": recovery.stop_reason(state, ctx.cfg)},
        "human_tasks": ([{"type": "request_data", "status": "pending",
                          "question": "Contact the authors/data holder to request the individual longitudinal data.",
                          "contact_basis": state.get("data_access", {}).get("contact_basis")}]
                        if final_label == "DE-NEA" else [])
                       + ([{"type": "curator_review", "status": "pending", "question": state["question"]}]
                          if pending and resolution['route'] == 'human_review' else [])
                       + supplement_tasks,
        "tags": [],
        "study_type": (state.get("plan") or {}).get("study_type"),
        "leads": _leads(state),
        "open_questions": _open_questions(state),
        "confidence": state["confidence"],
        "review": {"required": bool(state["escalate_reasons"]), "reasons": state["escalate_reasons"],
                   "question": state["question"], "curator": ans},
        "routing": {"mode": state["router_mode"], "confidence": state["router_confidence"],
                    "tier": state["tier"], "router_labels": state["router_labels"]},
        "agent_versions": {
            "framework": "langgraph",
            "prompts": _short_hash((_CORE / "prompts.py").read_text()),
            "rules": _short_hash((_CORE / "rules.py").read_text()),
            "vocabulary": _short_hash(SCHEMA_PATH.read_text()),
            "models": dict(ctx.cfg.models.get(state["tier"], {})),
        },
        "usage": json.loads(json.dumps(getattr(ctx.llm, "usage", {}))),
        "path": {"route": state["route"], "router_labels": state["router_labels"],
                 "replans": state["replans"], "reflections": state["reflections"],
                 "debate": state["debate"]},
        "tool_log": state["tool_log"],
        "trajectories": state.get("trajectories", []),
        "trace": state["trace"],
    }
    record['human_tasks'] += source_tasks(record['data_access'].get('sources',[]))
    return {"record": record, **_done("finalize", f"final label {final_label}"
                                      + (f" (curator {ans['decision']})" if ans else ""))}


def _supplement_requests(state, ctx, paper):
    """Human tasks (and an uploads/data request) for supplementary data files the paper names but
    acquisition never downloaded (publisher blocked; see core/supplements.py)."""
    from .supplements import missing_data_files
    catalog = (state.get('inspection') or {}).get('catalog') or {}
    missing = missing_data_files(paper.get('text', ''), catalog.get('sources', []))
    if not missing:
        return []
    names = [name for name, _ in missing]
    statement = next((sentence for _, sentence in missing), '')
    request = {}
    backend = getattr(ctx, 'tool_backend', None)
    if backend is not None and hasattr(backend, 'request_data_files'):
        try:
            request = backend.request_data_files(names, statement) or {}
        except Exception as exc:   # the record still carries the task
            request = {'error': str(exc)}
    return [{'type': 'provide_supplementary_file', 'status': 'pending', 'files': names, 'statement': statement,
             'request_file': request.get('request_file'),
             'question': ('The paper names ' + ', '.join(names) + ' but no data file was downloaded (publisher '
                          'blocked or not deposited). Download it in a browser and submit it with '
                          'agents/retrieval/tool.py submit-data; re-screen afterwards. Digitizing a figure is the '
                          'fallback only if the file cannot be obtained.')}]


def source_tasks(sources):
    """One curator task per selected source that is not ready to extract.

    A source is a file + sheet, or a paper table/figure. Several verification calls on the
    same source share one task, with their issues merged in order.
    """
    tasks={}
    for source in sources:
        readiness=source.get('extraction_readiness') or {}
        if readiness.get('status') in {None,'ready'}:
            continue
        review=source.get('source_review_id') or source.get('evidence_tool_call_id')
        location=source.get('location') or {}
        identity=tuple(location.get(k) for k in ('file','sheet','paper_id','section','table','figure')) if location else (review,)
        kind='digitize_source' if readiness['status']=='needs_digitization' else 'resolve_source_mapping'
        task=tasks.get((kind,identity))
        if task is None:
            task=tasks[(kind,identity)]={'type':kind,'status':'pending','source_review_id':review,'issues':[]}
            if location.get('file'):
                name=re.sub(r'^[0-9a-f]{64}-','',location['file'].rsplit('/',1)[-1])   # stored names carry a sha256 prefix
                task['source']=name+(f" (sheet {location['sheet']})" if location.get('sheet') else '')
        task['issues']+=[i for i in readiness.get('issues',[]) if i not in task['issues']]
    out=[]
    for task in tasks.values():
        where=f" ({task['source']})" if task.get('source') else ''
        out.append(task | {'question':f'Resolve this selected source only{where}: '+'; '.join(task['issues'])})
    return out


# ===================================================================== routing
# The transition graph from the spec's figure, as plain functions. LangGraph
# uses them as conditional edges.

def after_planner(state):
    return list(state["owners_to_run"])


def after_verifier(state, cfg):
    if not state.get("inspection"):
        return "inspect_data"
    if recovery.requests(state):
        attempts = state.get("recovery", {}).get("attempts", [])
        if (attempts and attempts[-1]["cycle"] == state["replans"]
                and state["unresolved"] and state["debate_round"] == 0
                and not state["unsupported"] and not state.get("missing_fields")
                and attempts[-1]["evidence_before"] != recovery.evidence_signature(state)):
            return "critic"  # Review the last allowed recovery too; this does not spend another replan.
        if recovery.stop_reason(state, cfg) in {"no_new_evidence", "replan_budget_exhausted"}:
            return "gate"
        no_new = (state["replans"] > 0 and state["inspection"].get("last_replan", -1) == state["replans"]
                  and state["inspection"].get("last_new_previews") == 0
                  and state.get("reconciliation", {}).get("new_context_hits") == 0)
        if no_new and not state.get("recovery", {}).get("attempts"):
            return "gate"
        if state["replans"] < cfg.max_replans:
            return "planner"  # Reflexion-style re-plan
        return "gate"
    if state["debate_round"] == 0 and state["deciding"]:
        return "critic"
    return "gate"


def after_critic(state):
    if state["debate_round"] == 1:
        return sorted({FACT_OWNER[f] for f in state["challenges"]})  # fact owners defend
    return ["resolve_provenance"]


def after_gate(state):
    route = verification_resolution(state, bool(state["escalate_reasons"]))["route"]
    return "curator" if route == "human_review" else "finalize"
