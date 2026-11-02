"""Separate scientific eligibility, OPKC compatibility and access-label policy."""
from .schema import NECESSARY_FIELDS


def assess_compatibility(necessary):
    missing = [k for k in NECESSARY_FIELDS if necessary.get(k) not in
               ({'present', 'derivable', 'assignable'} if k == 'IndivID' else {'present', 'derivable'})]
    return {'status': 'incomplete' if missing else 'ready', 'missing_fields': missing,
            'assignable_fields': [k for k in NECESSARY_FIELDS if k == 'IndivID' and necessary.get(k) == 'assignable'],
            'scope': 'screening_evidence_only'}


def necessary_ok(necessary):
    return assess_compatibility(necessary)['status'] == 'ready'


def assess_eligibility(values):
    """Scientific/KB checks do not depend on field completeness or public access."""
    v = values.get
    if v('in_domain') == 'no':
        label, rule, deciding = 'NA', 'R1: not in domain', ['in_domain']
    elif v('granularity') in ('aggregate', 'individual_single_timepoint'):
        label, rule, deciding = 'NA', 'R1b: no individual longitudinal kinetics', ['granularity']
    elif v('empirical') == 'model_only':
        label, rule, deciding = 'MO', 'R2: modeling only', ['empirical']
    elif v('kb_relation') not in (None, 'new'):
        label, rule, deciding = 'DAI', f"R3: KB relation = {v('kb_relation')}", ['kb_relation']
    elif v('in_domain') != 'yes' or v('empirical') != 'new_data' or v('granularity') != 'individual_longitudinal':
        label, rule, deciding = 'DME', 'R0: scientific eligibility uncertain', ['in_domain', 'empirical', 'granularity']
    else:
        return {'status': 'eligible', 'label': None, 'rule': 'Scientific inclusion established', 'deciding': []}
    return {'status': 'uncertain' if label == 'DME' else 'already_included' if label == 'DAI' else 'ineligible',
            'label': label, 'rule': rule, 'deciding': deciding}


def derive_label(values, necessary):
    """Compose the separate checks without changing label precedence or DME review."""
    eligibility = assess_eligibility(values)
    if eligibility['label']:
        return eligibility['label'], eligibility['rule'], eligibility['deciding']
    v = values.get
    if v('data_exists') == 'no':
        return 'NA', 'R7: confirmed no usable data', ['data_exists']
    if v('data_exists') != 'yes':
        return 'DME', 'R6: data existence uncertain', ['data_exists', 'access']
    if not necessary_ok(necessary):
        return 'DME', 'R6b: required information not established', ['data_exists', 'access']
    if v('access') == 'public':
        return 'DE', 'R4: eligible data publicly accessible; extraction permitted', ['data_exists', 'access']
    if v('access') in ('on_request', 'unknown'):
        return 'DE-NEA', 'R5: data exist; contact needed for access', ['data_exists', 'access']
    return 'DME', 'R0: access not established', ['access']
