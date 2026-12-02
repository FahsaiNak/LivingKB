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


# A trap/site followed over time with quantitative per-pool values is OPKC's unit for vectors.
ELIGIBLE_GRANULARITY = {'individual_longitudinal', 'pooled_vector'}


def assess_eligibility(values):
    """Scientific eligibility does not depend on compatibility, KB coverage or access."""
    v = values.get
    if v('in_domain') == 'no':
        label, rule, deciding = 'NA', 'R1: not in domain', ['in_domain']
    elif v('granularity') in ('aggregate', 'individual_single_timepoint'):
        label, rule, deciding = 'NA', 'R1b: no individual longitudinal kinetics', ['granularity']
    elif v('empirical') == 'model_only':
        label, rule, deciding = 'MO', 'R2: modeling only', ['empirical']
    elif v('in_domain') != 'yes' or v('empirical') not in {'new_data', 'reuses_others'} or v('granularity') not in ELIGIBLE_GRANULARITY:
        label, rule, deciding = 'DME', 'R0: scientific eligibility uncertain', ['in_domain', 'empirical', 'granularity']
    else:
        rule = ('Scientific inclusion established (pooled vector surveillance)' if v('granularity') == 'pooled_vector'
                else 'Scientific inclusion established')
        return {'status': 'eligible', 'label': None, 'rule': rule, 'deciding': []}
    return {'status': 'uncertain' if label == 'DME' else 'ineligible',
            'label': label, 'rule': rule, 'deciding': deciding}


def derive_label(values, necessary, coverage=None):
    """Compose scientific, coverage, compatibility and access checks. Verified, Critic-confirmed complete
    KB coverage (DAI) outranks a scientific exclusion: the KB holding the paper's data is the stronger fact."""
    if (coverage is not None and coverage.get('status') == 'all' and coverage.get('verified')
            and coverage.get('critic_confirmed') and coverage.get('additional_data') == 'no'):
        return 'DAI', 'R3: relevant data verified as already included', ['kb_relation']
    eligibility = assess_eligibility(values)
    if eligibility['label']:
        return eligibility['label'], eligibility['rule'], eligibility['deciding']
    v = values.get
    creation = coverage is not None and coverage.get('mode')=='creation' and coverage.get('status')=='not_assessed' and coverage.get('reason')=='no_kb_index_provided'
    if coverage is not None and not creation:
        status = coverage.get('status')
        if not coverage.get('verified') or status not in {'all','partial','none'}:
            return 'DME', 'R0: database coverage unresolved', ['kb_relation']
        if status == 'all':
            if coverage.get('critic_confirmed') and coverage.get('additional_data')=='no':
                return 'DAI', 'R3: relevant data verified as already included', ['kb_relation']
            return 'DME', 'R0: database coverage lacks Critic confirmation', ['kb_relation']
        if status == 'partial' and coverage.get('additional_data') != 'yes':
            return 'DME', 'R0: additional data after partial overlap unresolved', ['kb_relation']
    elif coverage is None and (v('kb_relation') not in (None, 'new') or v('empirical') == 'reuses_others'):
        return 'DME', 'R0: source-data coverage not assessed', ['kb_relation']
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
