"""Deterministic scientific eligibility and data-access label policy."""
from .schema import NECESSARY_FIELDS


def necessary_ok(necessary):
    return all(necessary.get(k) in ("present", "derivable") for k in NECESSARY_FIELDS)


def derive_label(values, necessary):
    """Public extraction is DE; contact is DE-NEA; uncertainty is DME."""
    v = values.get
    if v("in_domain") == "no":
        return "NA", "R1: not in domain", ["in_domain"]
    if v("granularity") in ("aggregate", "individual_single_timepoint"):
        return "NA", "R1b: no individual longitudinal kinetics", ["granularity"]
    if v("empirical") in ("model_only", "reuses_others"):
        return "MO", "R2: no new empirical data", ["empirical"]
    if v("kb_relation") not in (None, "new"):
        return "DAI", f"R3: KB relation = {v('kb_relation')}", ["kb_relation"]
    if v("in_domain") != "yes" or v("empirical") != "new_data" or v("granularity") != "individual_longitudinal":
        return "DME", "R0: scientific eligibility uncertain", ["in_domain", "empirical", "granularity"]
    if v("data_exists") == "no":
        return "NA", "R7: confirmed no usable data", ["data_exists"]
    if v("data_exists") != "yes":
        return "DME", "R6: data existence uncertain", ["data_exists", "access"]
    if not necessary_ok(necessary):
        return "DME", "R6b: required information not established", ["data_exists", "access"]
    if v("access") == "public":
        return "DE", "R4: eligible data publicly accessible; extraction permitted", ["data_exists", "access"]
    if v("access") in ("on_request", "unknown"):
        return "DE-NEA", "R5: data exist; contact needed for access", ["data_exists", "access"]
    return "DME", "R0: access not established", ["access"]
