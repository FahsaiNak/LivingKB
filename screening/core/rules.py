"""Deterministic label rules (spec: "Label rules, applied in order").

derive_label() returns the label, the rule that fired, and the facts that rule
depended on. Those are the "label-deciding" facts the Critic is allowed to
challenge. (Simplification of the spec's flip-each-fact test: flipping almost
any fact changes the label, so the demo uses the facts in the fired rule.)
"""


def necessary_ok(necessary):
    if not necessary:
        return False
    return all(v in ("present", "derivable") for v in necessary.values())


def derive_label(values, necessary):
    """values: {fact: value}. Missing facts count as unknown."""
    v = values.get
    if v("in_domain") == "no":
        return "NA", "R1: not in domain", ["in_domain"]
    if v("granularity") == "aggregate":
        return "NA", "R1b: aggregate data only (no individual kinetics)", ["granularity"]
    if v("empirical") in ("model_only", "reuses_others"):
        return "MO", "R2: no new empirical data", ["empirical"]
    if v("kb_relation") not in (None, "new"):
        return "DAI", f"R3: KB relation = {v('kb_relation')}", ["kb_relation"]
    if v("data_exists") == "yes" and v("access") == "open_machine_readable":
        if necessary_ok(necessary):
            return "DE", "R4: exists + open + Necessary fields satisfied", ["data_exists", "access"]
        return "DE-NEA", "R5b: open data but a Necessary field is missing", ["data_exists", "access"]
    if v("data_exists") == "yes" and v("access") in ("extract_from_figure", "on_request"):
        return "DE-NEA", "R5: exists, needs extraction or a request", ["data_exists", "access"]
    if v("data_exists") == "yes":
        return "DME", "R6a: exists but access unknown", ["access"]
    if v("data_exists") == "maybe":
        if v("access") in (None, "unknown"):
            return "DME*", "R6*: may exist, no access route found", ["data_exists", "access"]
        return "DME", "R6: may exist", ["data_exists"]
    if v("data_exists") == "no":
        return "NA", "R7: no usable data", ["data_exists"]
    return "DME*", "R0: insufficient facts", []
