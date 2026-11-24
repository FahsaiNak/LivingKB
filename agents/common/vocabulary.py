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
    """{field: {canonical value: [alias terms]}} from the KB schema (default: KB/opkc/schema.json)."""
    path = Path(schema_path or DEFAULT_SCHEMA)
    stat = path.stat()
    return _load(str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def _text(value):
    return value.casefold().translate(str.maketrans({'–': '-', '−': '-', '‑': '-'}))


def _pattern(term):
    # A hyphen may be any dash, a space or absent: 'RT-qPCR' states 'RTqPCR' and 'RT qPCR' too.
    return r'(?<!\w)' + ''.join('[-–−‑ ]?' if c in '-–−‑' else re.escape(c) for c in term) + r'(?!\w)'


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
    return value


# Generic words for people ('participants', 'patients') state Human only when the same text does
# not describe animals: a veterinary study also has patients and participants.
GENERIC_HUMAN = {'participants', 'participant', 'patients', 'patient', 'volunteers', 'volunteer',
                 'persons', 'adults', 'children'}
ANIMAL_TERMS = re.compile(
    r'(?i)\b(?:animals?|cows?|cattle|calf|calves|bovine|heifers?|ferrets?|mice|mouse|murine|rats?|hamsters?|'
    r'guinea pigs?|macaques?|monkeys?|primates?|pigs?|swine|piglets?|sheep|goats?|horses?|equine|dogs?|canine|'
    r'cats?|feline|chickens?|poultry|ducks?|birds?|avian|bats?|mosquito(?:es)?|ticks?|deer|mink|camels?|'
    r'veterinar\w*|livestock|herds?|flocks?)\b')


def supporting_term(field, value, quote, aliases=None, context_text=''):
    """The text in `quote` that states `value` (or one of its aliases), or None.

    A generic people word supports IndivSpecies=Human only if neither the quote nor
    `context_text` (e.g. the cohort description) mentions animals."""
    values = (semantic_aliases() if aliases is None else aliases).get(field, {})
    for term in [value, *values.get(value, [])]:
        match = re.search(_pattern(term), quote, re.I)
        if not match:
            continue
        if field == 'IndivSpecies' and value == 'Human' and term.casefold() in GENERIC_HUMAN \
                and ANIMAL_TERMS.search(quote + ' ' + (context_text or '')):
            continue
        return quote[match.start():match.end()]
    return None
