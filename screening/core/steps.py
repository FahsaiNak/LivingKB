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
from .paper import load_paper, quote_in_paper
from .rules import derive_label
from .schema import (DEFEND_SCHEMA, FACT_OWNER, FACT_VALUES, OWNERS, PLAN_SCHEMA,
                     ROUTER_SCHEMA, VERDICTS_SCHEMA, facts_of, owner_schema, step_schema)
from .tools import ROLE_TOOLS, ToolBox, valid_tool_ref

def init_state(paper_id):
    return {
        "paper_id": paper_id, "route": None, "router_labels": [], "router_mode": None,
        "router_confidence": None, "tier": "small", "plan": {},
        "owners_to_run": [], "owners_ran": 0, "replans": 0, "reflections": [],
        "facts": {}, "necessary": {}, "tool_log": [],
        "unsupported": [], "label": None, "rule": None, "deciding": [],
        "debate_round": 0, "debate": [], "challenges": {}, "critic_agreed": None,
        "defended": [], "flips_without_evidence": [], "unresolved": [],
        "escalate_reasons": [], "question": None, "confidence": None,
        "curator_answer": None, "record": None, "trace": [], "steps_done": [],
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
    res = json.dumps(entry["result"])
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
    """Cheap by default, the full loop on exception.

    confidence: one screen; the token probability of the label-deciding facts
                decides the route (Jev/Browserbase-style threshold).
    vote:       ReAct's CoT-SC backoff, 3 screens, unanimous -> fast path.
    off:        always the full loop (A/B baseline).
    The Router also picks the model tier once per paper.
    """
    cfg = ctx.cfg
    if cfg.router_mode == "off":
        return {"route": "full", "router_mode": "off", "tier": cfg.default_tier,
                **_done("router", f"off -> full agent loop, tier={cfg.default_tier}")}
    p = _paper(state["paper_id"], ctx)
    vote = cfg.router_mode == "vote"
    n = cfg.router_samples if vote else 1
    samples, labels, decidings = [], [], []
    for _ in range(n):
        out = ctx.llm.complete("router", p["id"], prompts.ROUTER, p["text"], ROUTER_SCHEMA,
                               temperature=cfg.router_temperature if vote else 0.0,
                               tier="small", want_probs=not vote)
        vals = {f: v["value"] for f, v in out["facts"].items()}
        vals["kb_relation"] = "new"  # unknown until the KB Librarian checks
        label, _, deciding = derive_label(vals, out.get("necessary", {}))
        samples.append(out)
        labels.append(label)
        decidings.append(deciding)
    s0 = samples[0]
    s0.setdefault("_value_probs", None)
    tier = s0.get("tier", "small") if cfg.tiering else cfg.default_tier
    if vote:
        conf = sum(l == labels[0] for l in labels) / len(labels)
        fast = len(set(labels)) == 1
        why = f"labels {labels}"
    elif not s0.get("_value_probs"):
        # This Ollama build/model returned no token log-probs: fall back to voting.
        for _ in range(cfg.router_samples - 1):
            out = ctx.llm.complete("router", p["id"], prompts.ROUTER, p["text"], ROUTER_SCHEMA,
                                   temperature=cfg.router_temperature, tier="small")
            vals = {f: v["value"] for f, v in out["facts"].items()}
            vals["kb_relation"] = "new"
            labels.append(derive_label(vals, out.get("necessary", {}))[0])
        conf = sum(l == labels[0] for l in labels) / len(labels)
        fast = len(set(labels)) == 1
        why = f"no log-probs, fell back to vote: labels {labels}"
    else:
        probs = s0.pop("_value_probs", {}) or {}
        conf = min((probs.get(f, 0.0) for f in decidings[0]), default=0.0)
        fast = conf >= cfg.router_confidence
        why = (f"label {labels[0]}, confidence {conf:.2f} on "
               f"{decidings[0]} (threshold {cfg.router_confidence})")
    upd = {"router_labels": labels, "router_mode": cfg.router_mode, "router_confidence": round(conf, 3),
           "tier": tier, "route": "fast" if fast else "full",
           **_done("router", f"{why} -> {'fast path' if fast else 'full agent loop'}; tier={tier}"
                   + (f" ({s0.get('tier_reason', '')})" if cfg.tiering and s0.get("tier_reason") else ""))}
    s0.pop("_value_probs", None)
    if fast:
        upd["facts"] = {f: {**v, "owner": FACT_OWNER[f]} for f, v in s0["facts"].items()}
        upd["necessary"] = s0.get("necessary", {})
    return upd


def planner(state, ctx):
    p = _paper(state["paper_id"], ctx)
    replan = state["owners_ran"] > 0
    user = f"Title: {p['meta']['title']}\n\nAbstract:\n{p['sections'].get('Abstract', '')}"
    if replan:
        reasons = "; ".join(f"{u['fact']}: {u['reason']}" for u in state["unsupported"])
        user += f"\n\nThe previous attempt failed verification: {reasons}"
    out = ctx.llm.complete("planner", p["id"], prompts.PLANNER, user, PLAN_SCHEMA, tier=state["tier"])
    if replan:
        owners = sorted({FACT_OWNER[u["fact"]] for u in state["unsupported"]})
    else:
        owners = list(OWNERS)
    upd = {"plan": out, "owners_to_run": owners, "owners_ran": state["owners_ran"] + 1,
           "route": "full",
           **_done("planner", f"study_type={out['study_type']}; run {owners}"
                   + (f"; reflection: {out['reflection']}" if replan else ""))}
    if replan:
        upd["replans"] = state["replans"] + 1
        upd["reflections"] = [out["reflection"]]
    return upd


def _react(ctx, p, owner, role, system, task, box, max_steps, tier):
    """Minimal ReAct loop: one tool call per turn until 'finish' (or a cap / repeat)."""
    signatures = [f"{name}{inspect.signature(getattr(box, f'_t_{name}'))}"
                  for name in ROLE_TOOLS[owner]]
    system += ("\n\nAvailable tools and exact argument names:\n" + "\n".join(signatures)
               + '\nPut arguments in "args" using exactly those names. No-argument tools and finish use {}.')
    transcript, last, repeats = [], None, 0
    for _ in range(max_steps):
        user = task + ("\n\nTranscript so far:\n" + "\n".join(transcript) if transcript else "")
        step = ctx.llm.complete(f"{role}.step", p["id"], system, user,
                                step_schema(ROLE_TOOLS[owner]), tier=tier)
        action, args = step["action"], step.get("args") or {}
        if action == "finish":
            break
        if (action, json.dumps(args, sort_keys=True)) == last:  # ReAct loop guard
            repeats += 1
            transcript.append(f"(note) You already called {action} with these arguments. "
                              "Choose a different action or finish.")
            if repeats >= 2:
                break
            continue
        last = (action, json.dumps(args, sort_keys=True))
        transcript.append(_fmt_tool(box.call(action, args)))
    return transcript


def owner_step(state, ctx, owner):
    """Reader-Extractor / Data Locator / KB Librarian. In debate, answers the Critic."""
    if state["debate_round"] == 1:
        return defend(state, ctx, owner)
    p = _paper(state["paper_id"], ctx)
    box = ToolBox(p, owner, state["replans"], backend=getattr(ctx, "tool_backend", None))
    plan = state.get("plan") or {}
    task = (f"Paper: {p['meta']['title']} (DOI {p['meta']['doi']})\n"
            f"Study type: {plan.get('study_type', 'unknown')}\nFocus: {plan.get('focus', '')}")
    if state["reflections"]:
        task += "\nLessons from earlier attempts: " + " | ".join(state["reflections"][-3:])
    transcript = _react(ctx, p, owner, owner, prompts.OWNER_STEP[owner], task, box,
                        ctx.cfg.max_react_steps, state["tier"])
    schema = deepcopy(owner_schema(owner))
    tool_ids = [entry["id"] for entry in box.calls if valid_tool_ref(entry["id"], box.calls)]
    if tool_ids:
        for fact in schema["properties"]["facts"]["properties"].values():
            fact["properties"]["evidence"]["items"]["properties"]["tool_call_id"]["enum"] = tool_ids
    final = ctx.llm.complete(f"{owner}.final", p["id"], prompts.OWNER_STEP[owner],
                             task + "\n\nTranscript:\n" + "\n".join(transcript) + "\n\n"
                             + prompts.OWNER_FINAL, schema, tier=state["tier"])
    facts = {f: {**final["facts"][f], "owner": owner} for f in facts_of(owner) if f in final["facts"]}
    upd = {"facts": facts, "tool_log": box.calls,
           **_done(owner, f"{len(box.calls)} tool calls -> "
                   + ", ".join(f"{f}={v['value']}" for f, v in facts.items()))}
    if owner == "reader":
        upd["necessary"] = final.get("necessary", {})
    return upd


def verifier(state, ctx):
    """No LLM: check every piece of evidence, then derive the label by rules."""
    p = _paper(state["paper_id"], ctx)
    unsupported = []
    for f, allowed in FACT_VALUES.items():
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
    label, rule, deciding = derive_label(_values(state["facts"]), state["necessary"])
    msg = f"label {label} ({rule})"
    if unsupported:
        msg += "; UNSUPPORTED " + "; ".join(f"{u['fact']}: {u['reason']}" for u in unsupported)
    return {"unsupported": unsupported, "label": label, "rule": rule, "deciding": deciding,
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
                "debate": [{"round": 0, "critic": out["verdicts"]}], **_done("critic", msg)}

    # final round (debate_round == 2)
    responses = [r for d in state["debate"] if d.get("round") == 1 for r in d["responses"]]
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
            "debate": [{"round": 2, "critic": out["verdicts"]}],
            **_done("critic", "final: " + (f"still disputes {unresolved}" if unresolved else "all challenges resolved"))}


def defend(state, ctx, owner):
    """An owner answers the Critic, optionally re-checking with its tools."""
    p = _paper(state["paper_id"], ctx)
    mine = {f: c for f, c in state["challenges"].items() if FACT_OWNER[f] == owner}
    box = ToolBox(p, owner, "d", backend=getattr(ctx, "tool_backend", None))
    task = ("CHALLENGES TO YOUR FACTS:\n" + json.dumps(mine, indent=1)
            + "\n\nYOUR CURRENT FACTS:\n"
            + json.dumps({f: state["facts"][f] for f in mine}, indent=1))
    transcript = _react(ctx, p, owner, f"{owner}.defend", prompts.DEFEND, task, box,
                        ctx.cfg.defend_steps, state["tier"])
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
    return {"facts": facts, "tool_log": box.calls, "flips_without_evidence": flips,
            "defended": [owner], "debate_round": 2,
            "debate": [{"round": 1, "owner": owner, "responses": out["responses"]}],
            **_done(f"{owner}(defend)", "; ".join(notes) or "no response")}


def gate(state, ctx):
    """Decide: auto-accept the record, or send one question to the curator."""
    reasons = []
    if state["unsupported"]:
        reasons.append("unsupported after re-plans: " + ", ".join(u["fact"] for u in state["unsupported"]))
    rel = state["facts"].get("kb_relation", {}).get("value")
    if rel and rel != "new":
        reasons.append(f"KB match (kb_relation={rel}); KB matches are always reviewed")
    if state["unresolved"]:
        reasons.append("Unresolved Critic review on " + ", ".join(state["unresolved"]))
    if state["flips_without_evidence"]:
        reasons.append("changed without new evidence: " + ", ".join(state["flips_without_evidence"]))
    if state["label"] in ("NA", "MO") and not state["critic_agreed"]:
        reasons.append(f"rejection label {state['label']} without Critic agreement")
    if (state["rule"] or "").startswith("R5b"):
        missing = [k for k, v in state["necessary"].items() if v == "missing"]
        reasons.append("Necessary field missing: " + ", ".join(missing))
    if state["label"] == "DME*":
        reasons.append("no access route found")

    signals = {"router_unanimous": state["route"] == "fast", "replans": state["replans"],
               "critic_agreed": state["critic_agreed"], "unsupported_facts": len(state["unsupported"]),
               "flips_without_evidence": len(state["flips_without_evidence"])}
    score = 1.0 - 0.1 * state["replans"] - (0 if state["critic_agreed"] else 0.1) \
        - 0.3 * len(state["unsupported"]) - 0.2 * len(state["unresolved"])
    question = None
    if reasons:
        question = (f"Proposed label {state['label']} ({state['rule']}). Reason for review: "
                    f"{reasons[0]}. Accept {state['label']}, or give the correct label?\n"
                    f"Evidence:\n{_deciding_view(state)}")
    return {"escalate_reasons": reasons, "question": question,
            "confidence": {"score": round(max(0.0, min(1.0, score)), 2), "signals": signals},
            **_done("gate", ("ESCALATE: " + "; ".join(reasons)) if reasons else "auto-accept")}


def parse_curator_answer(answer, proposed):
    """Accepts '', 'accept', a label, or a dict {'label':..., 'note':...}."""
    from .schema import LABELS
    if isinstance(answer, dict):
        label = answer.get("label") or proposed
        return {"decision": "accept" if label == proposed else "override",
                "label": label, "note": answer.get("note", "")}
    text = (answer or "").strip()
    first = text.split()[0].rstrip(".,:;") if text else ""
    if not text or first.lower() in ("accept", "yes", "y", "ok"):
        return {"decision": "accept", "label": proposed, "note": text}
    if first.upper() in LABELS:
        label = first.upper()
        return {"decision": "accept" if label == proposed else "override", "label": label,
                "note": text[len(first):].strip()}
    return {"decision": "accept", "label": proposed, "note": text}


RECORD_SCHEMA_VERSION = "1.0"
_CORE = Path(__file__).resolve().parent


def _short_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _kb_match(state):
    """The KB record behind kb_relation, read from the Librarian's cited kb_lookup results."""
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


def finalize(state, ctx):
    p = _paper(state["paper_id"], ctx)
    ans = state["curator_answer"]
    final_label = ans["label"] if ans else state["label"]
    meta = p["meta"]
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
        "kb_match": _kb_match(state),
        "facts": state["facts"],
        "necessary_fields": state["necessary"],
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
            "models": dict(ctx.cfg.models.get(state["tier"], {})),
        },
        "usage": json.loads(json.dumps(getattr(ctx.llm, "usage", {}))),
        "path": {"route": state["route"], "router_labels": state["router_labels"],
                 "replans": state["replans"], "reflections": state["reflections"],
                 "debate": state["debate"]},
        "tool_log": state["tool_log"],
        "trace": state["trace"],
    }
    return {"record": record, **_done("finalize", f"final label {final_label}"
                                      + (f" (curator {ans['decision']})" if ans else ""))}


# ===================================================================== routing
# The transition graph from the spec's figure, as plain functions. LangGraph
# uses them as conditional edges.

def after_router(state):
    return ["librarian"] if state["route"] == "fast" else ["planner"]


def after_planner(state):
    return list(state["owners_to_run"])


def after_verifier(state, cfg):
    if state["unsupported"] and state["debate_round"] == 0:
        if state["route"] == "fast" and state["owners_ran"] == 0:
            return "planner"  # fast path failed verification -> full loop
        if state["replans"] < cfg.max_replans:
            return "planner"  # Reflexion-style re-plan
        return "gate"
    if state["debate_round"] == 0 and state["deciding"]:
        return "critic"
    return "gate"


def after_critic(state):
    if state["debate_round"] == 1:
        return sorted({FACT_OWNER[f] for f in state["challenges"]})  # fact owners defend
    return ["verifier"]


def after_gate(state):
    return "curator" if state["escalate_reasons"] else "finalize"
