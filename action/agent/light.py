"""A light way to run the REAL model: no LangGraph, no tool loop, no verifier call.

The full agent explores with tools over many model calls. This path makes ONE small
call per attempt instead:
  - code pre-fetches the KB context (what the tools would have returned) into the prompt
  - the model fills a flat JSON answer (LIGHT_SCHEMA); code builds the proposal from it
  - thinking is off, the context window is small, the answer length is capped
  - the SAME deterministic validation, review step and CSV edit as the full agent run

It tests the model's judgment (action, row, value, exact evidence quote). It does not test
its tool use or the LLM verifier. Uses the shared action validation dependencies. It never applies KB mutations.
"""
import json
import os
import time
import uuid
from pathlib import Path
from types import SimpleNamespace as NS

from agent import application, checks, columns, intake, settings
from KB.opkc.handoff import sha256
from agent.database import compact, load_kb
from agent.columns import load_schema, normalize_proposal

ACTIONS = ["recruit", "revise", "retire", "no_action", "schema_gap"]

# Flat on purpose: small local models follow short, simple schemas best.
_STR = {"type": "string"}
LIGHT_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ACTIONS},
        "reasoning": {"type": "string", "description": "One or two sentences."},
        "confidence": {"type": "number"},
        "evidence_quote": {"type": "string",
                           "description": "ONE sentence copied exactly from the paper; empty for no_action."},
        "target": {"type": "object",
                   "properties": {"StudyID": _STR, "GlobalIndivID": _STR, "TimeDays": _STR},
                   "description": "The existing row to revise or retire; empty otherwise."},
        "changes": {"type": "array", "maxItems": 4,
                    "items": {"type": "object",
                              "properties": {"field": _STR, "old_value": _STR, "new_value": _STR},
                              "required": ["field", "new_value"]}},
    },
    "required": ["action", "reasoning", "confidence", "evidence_quote"],
}

SYSTEM = """You maintain the OPKC knowledge base: a CSV with one row per sample measurement.
A paper has already been screened. Decide what, if anything, should change in the KB.
Answer with ONE JSON object.

Actions:
- recruit: the paper has NEW data that is not in the KB. List the columns you can fill in "changes".
- revise: change one existing value. Give "target" (StudyID, GlobalIndivID, TimeDays) and the change with old_value exactly as it is in the KB.
- retire: an existing row should no longer be used.
- no_action: the KB is already right, or the evidence is weak. PREFER THIS WHEN UNSURE.
- schema_gap: the paper has useful information that no KB column can hold.

Rules:
- evidence_quote must be ONE sentence copied EXACTLY from the paper. Never invent or paraphrase.
- Use the CSV column names given below, and reuse existing values exactly as written.
- Make the smallest change the paper justifies. Never invent values."""

STATUS = {"applied": "kb_updated", "approved_manual": "kb_proposal_approved",
          'review_pending': 'kb_review_pending',
          "rejected": "kb_proposal_rejected", "no_change": "kb_no_change", "failed": "kb_agent_failed"}

KEY_COLUMNS = ["GlobalIndivID", "TimeDays", "Pathogen", "Biomarker", "BiomarkerQuantity", "Units",
               "SampleSource", "IndivSpecies", "DOI"]
VOCAB_COLUMNS = ["Pathogen", "IndivSpecies", "AssayType", "Units", "SampleSource", "Biomarker"]


# ------------------------------------------------------------ the prompt
def kb_context(record, df=None, top=6):
    """What the tools would have told the model, fetched by code and kept short."""
    df = load_kb() if df is None else df
    doi = record["paper"].get("doi")
    lines = [f"- Rows already in the KB with this paper's DOI ({doi}): "
             f"{int((df['DOI'] == doi).sum()) if doi else 0}"]
    match = record.get("kb_match")
    if match and match.get("study_id"):
        rows = df[df["StudyID"] == match["study_id"]]
        if rows.empty:
            lines.append(f"- The screener matched KB study {match['study_id']}, but the OPKC CSV has NO rows for it.")
        else:
            keys = [c for c in KEY_COLUMNS if c in rows.columns]
            sample = "; ".join(json.dumps(compact(r)) for r in rows.head(3)[keys].to_dict(orient="records"))
            lines.append(f"- Matched KB study {match['study_id']} ({match.get('relation')}): {len(rows):,} rows. "
                         f"Sample rows: {sample}")
    lines.append("- Values already in use (most common first):")
    for col in VOCAB_COLUMNS:
        if col in df.columns:
            counts = df[col].value_counts().head(top)
            lines.append(f"    {col}: " + ", ".join(f"{v or '(blank)'} ({n:,})" for v, n in counts.items()))
    try:
        essential = ", ".join(columns.essential_columns(columns.load_schema(), list(df.columns)))
    except (FileNotFoundError, ValueError):
        essential = "(schema not found)"
    lines.append(f"- Essential columns every new row needs: {essential}")
    schema = load_schema()
    lines.append("- Shared field meanings and evidence rules:")
    for name, spec in schema["fields"].items():
        if spec["tier"] == "essential":
            lines.append(f"    {name}: {spec['definition']} Evidence: {spec['evidence_required']} "
                         f"Derivations: {' '.join(spec['allowed_derivations'])} "
                         f"Avoid: {' '.join(spec['counterexamples'])}")
    lines.append('- Preserve source IndivID; code derives GlobalIndivID from StudyID and IndivID.')
    lines.append("- All CSV columns: " + ", ".join(df.columns))
    return "\n".join(lines)


def build_prompt(record, paper_text, context, errors=None, max_paper_chars=6000):
    label = record["label"]
    facts = ", ".join(f"{k}={v['value']}" for k, v in record.get("facts", {}).items())
    user = (f"SCREENING RESULT\nlabel: {label['status']} ({label['rule']})\n"
            f"{intake.LABEL_HINTS.get(label['status'], '')}\n"
            f"screened facts: {facts}\n\n"
            f"KB CONTEXT\n{context}\n\n"
            f"PAPER\n{paper_text[:max_paper_chars]}\n")
    if errors:
        user += ("\nYOUR PREVIOUS ANSWER WAS REJECTED. Fix these problems and answer again:\n"
                 + "\n".join(f"- {e}" for e in errors) + "\n")
    return SYSTEM, user


# ------------------------------------------------------------ the model call
def ollama_ask(model, system, user, *, num_ctx=4096, max_tokens=700, threads=None,
               keep_alive="2m", client=None):
    """One structured call. Returns (decision dict, usage dict)."""
    import ollama
    client = client or ollama.Client()
    options = {"temperature": 0, "num_ctx": num_ctx, "num_predict": max_tokens}
    if threads:
        options["num_thread"] = threads
    kwargs = dict(model=model, format=LIGHT_SCHEMA, keep_alive=keep_alive, options=options,
                  messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    start = time.time()
    try:
        resp = client.chat(think=False, **kwargs)        # thinking off: the biggest saving
    except (ollama.ResponseError, TypeError):
        resp = client.chat(**kwargs)                     # a model without a thinking switch
    usage = {"calls": 1, "prompt_tokens": getattr(resp, "prompt_eval_count", 0) or 0,
             "output_tokens": getattr(resp, "eval_count", 0) or 0, "seconds": time.time() - start}
    try:
        return json.loads(resp.message.content), usage
    except json.JSONDecodeError as e:
        return {"_invalid": f"Your answer was not valid JSON ({e}); it may have been cut off at "
                            f"{max_tokens} tokens. Answer again, more briefly."}, usage


def unload(model, client=None):
    """Free the model's memory (Ollama otherwise keeps it loaded for minutes)."""
    try:
        import ollama
        (client or ollama.Client()).generate(model=model, prompt="", keep_alive=0)
    except Exception:
        pass


# ------------------------------------------------------------ >>> NEW: other providers
# Same contract as ollama_ask: (system, user) -> (decision dict, usage dict).
def _invalid(why, max_tokens):
    return {"_invalid": f"Your answer was not valid ({why}); it may have been cut off at "
                        f"{max_tokens} tokens. Answer again, more briefly."}


def openai_ask(model, system, user, *, api_key=None, base_url=None, max_tokens=700, client=None):
    """OpenAI or any OpenAI-compatible server. Needs `pip install openai`."""
    from openai import OpenAI
    client = client or OpenAI(api_key=api_key or "not-needed", base_url=base_url)
    kwargs = dict(model=model,
                  messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                  response_format={"type": "json_schema",
                                   "json_schema": {"name": "kb_decision", "schema": LIGHT_SCHEMA, "strict": False}})
    kwargs["max_tokens" if base_url else "max_completion_tokens"] = max_tokens
    if not model.lower().startswith(("o1", "o3", "o4", "gpt-5")):
        kwargs["temperature"] = 0
    start = time.time()
    resp = client.chat.completions.create(**kwargs)
    u = resp.usage
    usage = {"calls": 1, "prompt_tokens": getattr(u, "prompt_tokens", 0) or 0,
             "output_tokens": getattr(u, "completion_tokens", 0) or 0, "seconds": time.time() - start}
    try:
        return json.loads(resp.choices[0].message.content), usage
    except (json.JSONDecodeError, TypeError) as e:
        return _invalid(e, max_tokens), usage


def anthropic_ask(model, system, user, *, api_key=None, max_tokens=700, client=None):
    """Claude via a forced tool call (gives clean JSON). Needs `pip install anthropic`."""
    import anthropic
    client = client or anthropic.Anthropic(api_key=api_key)
    start = time.time()
    resp = client.messages.create(
        model=model, max_tokens=max_tokens, temperature=0, system=system,
        messages=[{"role": "user", "content": user}],
        tools=[{"name": "kb_decision", "description": "Report the KB decision.", "input_schema": LIGHT_SCHEMA}],
        tool_choice={"type": "tool", "name": "kb_decision"})
    usage = {"calls": 1, "prompt_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens,
             "seconds": time.time() - start}
    block = next((b for b in resp.content if b.type == "tool_use"), None)
    return (dict(block.input), usage) if block else (_invalid("no tool call returned", max_tokens), usage)


def make_ask(role="main", **ollama_opts):
    """Build the `ask` callable for run_light() from KB_PROVIDER / KB_MODEL / keys.
    ollama_opts (num_ctx, max_tokens, threads, keep_alive) are passed to Ollama;
    max_tokens is honoured by every provider."""
    provider, model = settings.provider(role), settings.model_name(role)
    key, url = settings.api_key(role), settings.base_url(role)
    max_tokens = ollama_opts.get("max_tokens", 700)
    if provider == "ollama":
        return lambda system, user: ollama_ask(model, system, user, **ollama_opts)
    if provider == "openai":
        return lambda system, user: openai_ask(model, system, user, api_key=key, base_url=url, max_tokens=max_tokens)
    if provider == "anthropic":
        return lambda system, user: anthropic_ask(model, system, user, api_key=key, max_tokens=max_tokens)
    raise ValueError(f"Unknown provider {provider!r}")


# ------------------------------------------------------------ answer -> proposal
def to_proposal(decision, record):
    action = decision.get("action")
    if action not in ACTIONS:
        raise ValueError(f"Unknown action {action!r}; use one of {', '.join(ACTIONS)}.")
    quote = (decision.get("evidence_quote") or "").strip()
    evidence = ([NS(evidence_id="e1", claim=(decision.get("reasoning") or "")[:200], quote=quote,
                    tool_call_id=None, source_document=record["paper_id"], section=None, patient_id=None)]
                if quote else [])
    ids = [e.evidence_id for e in evidence]
    changes = [NS(field=c.get("field", ""), old_value=c.get("old_value") or None, new_value=c.get("new_value"),
                  evidence_ids=ids) for c in decision.get("changes") or [] if c.get("field")]
    target = {k: v for k, v in (decision.get("target") or {}).items() if v not in ("", None)}
    try:
        confidence = min(1.0, max(0.0, float(decision.get("confidence", 0.0))))
    except (TypeError, ValueError):
        confidence = 0.0
    proposal = NS(action=action, source_document=record["paper_id"], reasoning_summary=decision.get("reasoning", ""),
              confidence=confidence, evidence=evidence, changes=changes,
              target_rows=[NS(match=target)] if target else [], risks=[], unresolved_questions=[],
              **{"source_doi": None, "study_id": None, "screening_record_id": None, **intake.proposal_links(record)})
    proposal, errors = normalize_proposal(proposal, list(load_schema()["fields"]))
    if errors:
        raise ValueError("; ".join(errors))
    return proposal


def to_dict(obj):
    if isinstance(obj, NS):
        return {k: to_dict(v) for k, v in vars(obj).items()}
    if isinstance(obj, (list, tuple)):
        return [to_dict(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}
    return obj


# ------------------------------------------------------------ one paper, end to end
def run_light(screening_dir, key, *, ask, allow_demo=False, attempts=2, interactive=False, approve=None,
              proposals_dir=None, log=print):
    """screened paper -> one model call per attempt -> validation -> review -> apply -> status write-back."""
    item = intake.load_intake(screening_dir, key, allow_demo)
    log('[light] Experimental: no independent verifier. Writes require explicit approval of the concrete diff.')
    record, text = item.record, item.paper_text
    context = kb_context(record)
    usage = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0, "seconds": 0.0}
    errors, warnings, proposal = [], [], None

    for attempt in range(1, attempts + 1):
        system, user = build_prompt(record, text, context, errors)
        log(f"[light] attempt {attempt}/{attempts}: one model call, prompt ~{len(system) + len(user):,} characters")
        decision, used = ask(system, user)
        for k in usage:
            usage[k] += used.get(k, 0)
        if "_invalid" in decision:
            errors, proposal = [decision["_invalid"]], None
        else:
            try:
                proposal = to_proposal(decision, record)
                errors, warnings = checks.validate(proposal, text, record)
            except ValueError as e:
                errors, proposal = [str(e)], None
        if not errors:
            break
        log("[light] rejected by validation:\n" + "\n".join(f"    - {e}" for e in errors))

    status, failure, path = "failed", errors, None
    plan, receipt_path = None, None
    if not errors:
        log(f"[light] model proposes: {proposal.action.upper()}  (confidence {proposal.confidence:.2f})\n"
            f"        {proposal.reasoning_summary}")
        for c in proposal.changes:
            log(f"        {c.field}: {c.old_value!r} -> {c.new_value!r}")
        for w in warnings:
            log(f"        WARNING: {w}")
        if proposal.action == 'revise':
            try:
                if not item.source_verified:
                    raise ValueError('Automatic changes require complete hashed paper text')
                source_path = Path(item.paper_source_path)
                expected = sha256(text.encode())
                if sha256(source_path.read_bytes()) != expected:
                    raise ValueError('Paper changed before review')
                dependencies = [{'path': str(source_path), 'sha256': expected},
                                {'path': str(item.record_path.resolve()), 'sha256': sha256(item.record_path.read_bytes())}]
                plan = application.prepare(proposal, dependencies=dependencies)
                log('EXACT DIFF:\n' + json.dumps(plan, indent=2))
            except (ValueError, OSError) as exc:
                failure = [str(exc)]
        if proposal.action == "no_action" and not warnings:
            status = "no_change"                              # same shortcut as the full agent
        else:
            answer = ('pending' if approve is None else "approve" if approve else "reject") if not interactive else \
                input("\nApprove this change? [approve/reject]: ").strip().lower()
            if not interactive:
                log(f'[light] decision: {answer}; use the full workflow for independent verification')
            status = 'review_pending' if answer == 'pending' else "rejected" if answer != "approve" else "approved"
        if status == 'review_pending':
            path = _save(proposals_dir, record, proposal, warnings, status, plan)
        if status in ("approved", "no_change"):
            path = _save(proposals_dir, record, proposal, warnings, status, plan)
            if status == "approved":
                if proposal.action == 'no_action':
                    status = 'no_change'
                else:
                    status = 'approved_manual'
                    failure = ['Light-mode RECRUIT/REVISE recommendations require the full source-backed workflow; automatic application is disabled']
    try:
        intake.mark_status(screening_dir, key, record["record_id"], STATUS[status], proposal_path=path,
                           receipt_path=receipt_path)
    except RuntimeError as e:
        log(f"[light] status not written: {e}")
    log(f"[light] result: {status} -> index status {STATUS[status]}")
    return {"status": status, "proposal": proposal, "warnings": warnings, "failure": failure,
            "usage": usage, "proposal_path": path, 'receipt_path': receipt_path}


def _save(proposals_dir, record, proposal, warnings, decision, plan=None):
    folder = Path(proposals_dir or os.environ.get("KB_PROPOSALS_DIR", "data/proposals"))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{record['record_id']}-{uuid.uuid4().hex}-{decision}.json"
    path.write_text(json.dumps({"decision": decision, "screening_record_id": record["record_id"],
                                "proposal": to_dict(proposal), "warnings": warnings,
                                'application_plan': plan}, indent=2, default=str))
    return str(path)
