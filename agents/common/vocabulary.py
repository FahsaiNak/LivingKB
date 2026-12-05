"""KB field vocabulary shared by screening and action: canonical values and the exact term
in a quote that supports a value. Aliases come from the schema's ingestion_policy."""
import json
import re
from functools import lru_cache
from pathlib import Path

DEFAULT_SCHEMA = Path(__file__).resolve().parents[2] / 'KB/opkc/schema.json'


@lru_cache(maxsize=8)
def _load(path, mtime, size):
    return json.loads(Path(path).read_text())['ingestion_policy'].get('semantic_aliases', {})


def semantic_aliases(schema_path=None):
    """{field: {canonical value: [alias terms]}} from the KB schema (default: KB/opkc/schema.json), with the
    Pathogen vocabulary extended by the pathogen reference (KB/opkc/pathogens.json)."""
    path = Path(schema_path or DEFAULT_SCHEMA)
    stat = path.stat()
    return _with_reference(_load(str(path.resolve()), stat.st_mtime_ns, stat.st_size))


def _with_reference(aliases):
    from agents.common import pathogens
    extra = pathogens.vocabulary_aliases()
    if not extra:
        return aliases
    merged = dict(aliases)
    field = dict(merged.get('Pathogen') or {})
    for canonical, terms in extra.items():
        field[canonical] = list(dict.fromkeys([*(field.get(canonical) or []), *terms]))
    merged['Pathogen'] = field
    return merged


@lru_cache(maxsize=8)
def _load_conditional(path, mtime, size):
    policy = json.loads(Path(path).read_text())['ingestion_policy'].get('conditional_semantic_aliases', {})
    return {k: v for k, v in policy.items() if not k.startswith('_')}


def conditional_aliases(schema_path=None):
    """{field: {canonical: {'terms': [...], 'requires': {other field: [allowed values]}}}}: aliases that
    state a value only when the other bound fields allow it ('qPCR' states RT-qPCR for an RNA virus)."""
    path = Path(schema_path or DEFAULT_SCHEMA)
    stat = path.stat()
    return _load_conditional(str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def _conditional_terms(field, value, bound):
    rule = conditional_aliases().get(field, {}).get(value)
    if not rule or not bound:
        return []
    for other, allowed in (rule.get('requires') or {}).items():
        if other == 'genome':   # the bound Pathogen's genome type, from the pathogen reference
            from agents.common import pathogens
            actual = pathogens.genome(bound.get('Pathogen'))
        else:
            actual = bound.get(other)
        if _text(str(actual or '')) not in {_text(a) for a in allowed}:
            return []
    return list(rule.get('terms') or [])


def _text(value):
    """A term for comparison: case and dash variants ignored; 'log-10' is 'log10' and ' per ' is '/'."""
    text = value.casefold().translate(str.maketrans({'–': '-', '−': '-', '‑': '-'}))
    text = re.sub(r'log\s*-?\s*10', 'log10', text)
    return re.sub(r'\s*/\s*|\s+per\s+', '/', text)


def _pattern(term):
    # A hyphen may be any dash, a space, absent, or a PDF line-break artifact of a dash followed by a
    # space ('RT- PCR'): so a term hyphen matches zero or more dash/space separators. 'RT-qPCR' states
    # 'RTqPCR', 'RT qPCR' and 'RT- PCR' too.
    # A term ending in a letter also matches its plural: 'nasopharyngeal swab' states 'nasopharyngeal swabs'.
    plural = '(?:s|es)?' if term[-1:].isalpha() else ''
    return r'(?<!\w)' + ''.join('[-–−‑ ]*' if c in '-–−‑' else re.escape(c) for c in term) + plural + r'(?!\w)'


def canonical_value(field, value, aliases=None):
    """The schema's canonical spelling of a value ('cycle threshold' -> 'Ct'); unknown values unchanged."""
    values = (semantic_aliases() if aliases is None else aliases).get(field, {})
    # 'Ct (cycle threshold)': also try the text before and inside the parentheses.
    parts = re.fullmatch(r'\s*(.+?)\s*\((.+)\)\s*', value or '')
    # 'Ct/Cq': also try each side of a slash between short alternatives.
    slashed = [x.strip() for x in (value or '').split('/')] if re.fullmatch(r'\s*\w{1,12}\s*/\s*\w{1,12}\s*', value or '') else []
    for candidate in [value, *(parts.groups() if parts else ()), *slashed]:
        for canonical, terms in values.items():
            if _text(candidate) in {_text(t) for t in [canonical, *terms]}:
                return canonical
    if field in CONTAINED_FIELDS and isinstance(value, str):
        # 'SARS-CoV-2 viral load' names one KB biomarker plus the pathogen: use that biomarker.
        contained = {canonical for canonical, terms in values.items()
                     if any(re.search(_pattern(t), value, re.I) for t in [canonical, *terms])}
        if len(contained) == 1:
            return contained.pop()
    return value


# Fields whose value may wrap one KB term in extra words: 'SARS-CoV-2 viral load' (Biomarker), or a list of
# serotypes of one pathogen, 'DENV-1, DENV-2, DENV-3, DENV-4' (Pathogen; the serotype goes in PathogenSubtype).
CONTAINED_FIELDS = {'Biomarker', 'Pathogen'}
# A negation in the few words before a term denies it: 'research not involving human subjects'.
_NEGATION = re.compile(r'(?i)(?:\b(?:not|no|non|without|never|neither|nor|except|excluding)\b|\bnon-)\W*(?:\w+\W+){0,2}$')
NEGATION_WINDOW = 3


def negated(text, start):
    """True when a negation word is among the NEGATION_WINDOW words before position `start`."""
    before = ' '.join(re.findall(r'[\w-]+|\S', text[:start])[-NEGATION_WINDOW - 1:])
    return bool(_NEGATION.search(before + ' '))


# Generic words for people ('participants', 'patients') state Human only when the same text does
# not describe animals: a veterinary study also has patients and participants.
GENERIC_HUMAN = {'participants', 'participant', 'patients', 'patient', 'volunteers', 'volunteer',
                 'persons', 'adults', 'children'}
ANIMAL_TERMS = re.compile(
    r'(?i)\b(?:animals?|cows?|cattle|calf|calves|bovine|heifers?|ferrets?|mice|mouse|murine|rats?|hamsters?|'
    r'guinea pigs?|macaques?|monkeys?|primates?|pigs?|swine|piglets?|sheep|goats?|horses?|equine|dogs?|canine|'
    r'cats?|feline|chickens?|poultry|ducks?|birds?|avian|bats?|mosquito(?:es)?|ticks?|deer|mink|camels?|'
    r'veterinar\w*|livestock|herds?|flocks?)\b')


def canonical_from_quote(field, quote, aliases=None, context_text='', bound=None):
    """The single canonical value the `quote` actually supports for `field`, or None when the quote
    supports none or more than one. Used to recover a mis-stated constant: a model that writes
    Units='copies/mL' whose quote says 'genome equivalents per ml' can be corrected to the value the
    evidence names, instead of being rejected for inventing a value. Ambiguity (several canonical
    values present) returns None so the caller leaves the binding for the model/verifier to resolve."""
    values = (semantic_aliases() if aliases is None else aliases).get(field, {})
    supported = [canonical for canonical in values
                 if supporting_term(field, canonical, quote, aliases, context_text=context_text, bound=bound)]
    return supported[0] if len(supported) == 1 else None


def supporting_term(field, value, quote, aliases=None, context_text='', bound=None):
    """The text in `quote` that states `value` (or one of its aliases), or None.

    A generic people word supports IndivSpecies=Human only if neither the quote nor
    `context_text` (e.g. the cohort description) mentions animals. `bound` ({field: value} of the
    other bindings) enables conditional aliases such as 'qPCR' for RT-qPCR on an RNA virus."""
    values = (semantic_aliases() if aliases is None else aliases).get(field, {})
    for term in [value, *values.get(value, []), *_conditional_terms(field, value, bound)]:
        # The first mention that is not denied ('not involving human subjects' does not state Human).
        match = next((m for m in re.finditer(_pattern(term), quote, re.I) if not negated(quote, m.start())), None)
        if not match:
            continue
        if field == 'IndivSpecies' and value == 'Human' and term.casefold() in GENERIC_HUMAN \
                and ANIMAL_TERMS.search(quote + ' ' + (context_text or '')):
            continue
        return quote[match.start():match.end()]
    return None
