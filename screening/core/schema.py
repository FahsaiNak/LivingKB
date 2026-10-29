"""Fact definitions, owners, and the JSON schemas the LLM calls must follow.

Mirrors "Label taxonomy and admission criteria" in the design spec. The LLM
agents never choose a label; they fill these atomic facts with evidence and
core.rules derives the label.
"""

# Atomic facts and their allowed values (spec: "Atomic facts the agents must establish").
FACT_VALUES = {
    "in_domain": ["yes", "no"],
    "empirical": ["new_data", "reuses_others", "model_only"],
    "granularity": ["individual_longitudinal", "individual_single_timepoint", "aggregate", "unknown"],
    "data_exists": ["yes", "maybe", "no"],
    "access": ["open_machine_readable", "extract_from_figure", "on_request", "unknown"],
    "kb_relation": ["new", "same_doi", "same_cohort", "preprint_of", "sub_study_of"],
}

# Which agent owns each fact (spec: "Who the Critic argues with").
FACT_OWNER = {
    "in_domain": "reader",
    "empirical": "reader",
    "granularity": "reader",
    "data_exists": "locator",
    "access": "locator",
    "kb_relation": "librarian",
}
OWNERS = ["reader", "locator", "librarian"]


def facts_of(owner):
    return [f for f, o in FACT_OWNER.items() if o == owner]


# Necessary fields from OPKC data/README.md (simplified: status only in the demo).
NECESSARY_FIELDS = [
    "pathogen",
    "time_relative_to_day0",
    "pathogen_load",
    "units",
    "assay_type",
    "study_identifier",
    "individual_id_and_species",
]
NECESSARY_STATUS = ["present", "derivable", "missing"]


STUDY_TYPES = ["cohort", "challenge", "trial", "animal", "vector_surveillance",
               "meta_analysis", "modeling", "other"]

LABELS = ["DE", "DE-NEA", "DME", "DME*", "NA", "MO", "DAI"]

# ---------------------------------------------------------------- JSON schemas
# Kept flat (no oneOf) so small local models can follow them via Ollama `format`.

EVIDENCE_ITEM = {
    "type": "object",
    "properties": {
        "quote": {"type": "string", "description": "Exact sentence copied from the paper"},
        "section": {"type": "string"},
        "tool_call_id": {"type": "string", "description": "id of a tool call in the transcript"},
    },
}

TOOL_EVIDENCE_ITEM = {
    "type": "object", "properties": {"tool_call_id": EVIDENCE_ITEM["properties"]["tool_call_id"]},
    "required": ["tool_call_id"], "additionalProperties": False,
}


def _fact_schema(name):
    evidence_item = EVIDENCE_ITEM if name != "kb_relation" else TOOL_EVIDENCE_ITEM
    return {
        "type": "object",
        "properties": {
            "value": {"type": "string", "enum": FACT_VALUES[name]},
            "evidence": {"type": "array", "items": evidence_item},
        },
        "required": ["value", "evidence"],
    }


def facts_schema(fact_names, with_necessary=False):
    props = {"facts": {
        "type": "object",
        "properties": {f: _fact_schema(f) for f in fact_names},
        "required": list(fact_names),
    }}
    required = ["facts"]
    if with_necessary:
        props["necessary"] = {
            "type": "object",
            "properties": {k: {"type": "string", "enum": NECESSARY_STATUS} for k in NECESSARY_FIELDS},
            "required": NECESSARY_FIELDS,
        }
        required.append("necessary")
    return {"type": "object", "properties": props, "required": required}


def owner_schema(owner):
    schema = facts_schema(facts_of(owner),
                         with_necessary=(owner == "reader"))
    if owner == "locator":
        for fact in schema["properties"]["facts"]["properties"].values():
            fact["properties"]["evidence"]["items"] = TOOL_EVIDENCE_ITEM
    return schema


# Router: one-shot screen of every fact the paper text can support (kb_relation
# needs the KB tools, so the fast path still runs the KB Librarian).
ROUTER_FACTS = [f for f in FACT_VALUES if f != "kb_relation"]
ROUTER_SCHEMA = facts_schema(ROUTER_FACTS, with_necessary=True)
# The Router also picks the model tier once per paper (model router in the harness).
ROUTER_SCHEMA["properties"]["tier"] = {"type": "string", "enum": ["small", "large"]}
ROUTER_SCHEMA["properties"]["tier_reason"] = {"type": "string"}
ROUTER_SCHEMA["required"] += ["tier", "tier_reason"]

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "study_type": {"type": "string", "enum": STUDY_TYPES},
        "focus": {"type": "string", "description": "What the evidence agents should look for first"},
        "reflection": {"type": "string", "description": "On a re-plan: one sentence on why the last attempt failed"},
    },
    "required": ["study_type", "focus", "reflection"],
}


def step_schema(actions):
    """One ReAct step: think, then pick a tool (or finish)."""
    return {
        "type": "object",
        "properties": {
            "thought": {"type": "string"},
            "action": {"type": "string", "enum": list(actions) + ["finish"]},
            "args": {"type": "object"},
        },
        "required": ["thought", "action", "args"],
    }


VERDICTS_SCHEMA = {
    "type": "object",
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "fact": {"type": "string", "enum": list(FACT_VALUES)},
            "position": {"type": "string", "enum": ["agree", "challenge"]},
            "proposed_value": {"type": "string"},
            "evidence": {"type": "array", "items": EVIDENCE_ITEM},
            "argument": {"type": "string"},
        },
        "required": ["fact", "position", "proposed_value", "evidence", "argument"],
    }}},
    "required": ["verdicts"],
}

DEFEND_SCHEMA = {
    "type": "object",
    "properties": {"responses": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "fact": {"type": "string", "enum": list(FACT_VALUES)},
            "value": {"type": "string"},
            "changed": {"type": "boolean"},
            "evidence": {"type": "array", "items": EVIDENCE_ITEM},
            "argument": {"type": "string"},
        },
        "required": ["fact", "value", "changed", "evidence", "argument"],
    }}},
    "required": ["responses"],
}
