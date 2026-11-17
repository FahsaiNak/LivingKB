"""Ranked evidence search for the OPKC required fields.

Every required field gets its own search over the paper's sentences: field-specific
patterns, a section preference (Methods/Results/Abstract up, background down) and
specificity (numbers with units, per-individual wording) decide the order. The best
candidates go to field reconciliation first; retries move on to the next-ranked ones.
No model calls: every candidate is an exact sentence with its section, so the
existing evidence checks still apply.
"""
import re

# field -> (strong patterns, weak patterns, preferred sections)
RULES = {
    'Pathogen': (
        r'SARS-?CoV-?2|influenza|\bH\d+N\d+\b|\bA/[\w ]+/\d+|coronavirus|respiratory syncytial|\bRSV\b|dengue|\bDENV|'
        r'\bHIV\b|ebola|zika|measles|norovirus|rhinovirus|West Nile|\bWNV\b|malaria|plasmodium|tuberculosis|hepatitis|'
        r'cytomegalovirus|\bCMV\b|mpox|monkeypox|chikungunya|yellow fever|rotavirus|adenovirus',
        r'\bvirus\b|viral|pathogen|bacteri|parasit|strain|serotype|variant',
        ('title', 'abstract', 'method')),
    'IndivSpecies': (
        r'\b(?:patients|participants|volunteers|adults|children|infants|neonates|subjects)\b.{0,60}\b(?:enrol|recruit|includ|inoculat|admit|aged)|'
        r'\b(?:ferrets?|mice|macaques?|hamsters?|cattle|cows?|pigs?|chickens?|ducks?|mosquito(?:es)?|ticks?|sandfl(?:y|ies)|'
        r'non-human primates?|rhesus)\b',
        r'\bhuman\b|\bpatients?\b|\bparticipants?\b|\banimals?\b|\bhosts?\b',
        ('method', 'abstract')),
    'AssayType': (
        r'RT-?q?PCR|\bqPCR\b|real-?time PCR|digital PCR|\bddPCR\b|plaque assay|TCID ?50|focus.forming|viral culture|'
        r'virus isolation|\bELISA\b|antigen test|lateral flow|next.generation sequencing|\bCt values?\b|\bCq\b',
        r'\bPCR\b|\bassay\b|\bcultur|\bquantif|\bmeasured\b|\btested\b',
        ('method', 'result')),
    'Units': (
        r'copies ?/ ?m[lL]|copies per|log ?10|TCID ?50 ?/ ?m[lL]|PFU ?/ ?m[lL]|FFU|genome equivalents|IU ?/ ?m[lL]|'
        r'cfu|\bCt\b|\bCq\b|cycle threshold',
        r'\bper m[lL]\b|\bconcentration\b|\btiter|\btitre',
        ('method', 'result')),
    'Biomarker': (
        r'viral load|viral RNA|viral titr?e|virus titr?e|viral shedding|virus shedding|genome copies|viraemia|viremia|'
        r'parasit(?:a)?emia|bacterial load|antigen (?:level|concentration)|\bCt values?\b',
        r'\bshedding\b|\bload\b|\bRNA\b|\btitr?e',
        ('method', 'result', 'abstract')),
    'BiomarkerQuantity': (
        r'\d[\d.,]*\s*(?:×\s*10\S*\s*)?(?:log ?10\s*)?(?:copies|TCID ?50|PFU|FFU|cfu|IU|genome)|'
        r'\bCt (?:values? )?(?:of |was |were |<|>|≤|≥)\s*\d|peak (?:viral )?(?:load|titr?e)s? (?:of|was|were)',
        r'\bmedian\b.{0,40}\d|\bmean\b.{0,40}\d|\bpeak\b',
        ('result',)),
    'TimeDays': (
        r'\bday 0\b|days? (?:after|post|since|from) (?:symptom onset|onset|inoculation|infection|enrol\w*|admission|'
        r'diagnosis|first positive|exposure|challenge|vaccination|randomi\w*)|\bdays post|\bDPI\b|\bdpi\b|'
        r'(?:daily|every day|each day)\b.{0,60}\b(?:sampl|swab|collect|measur|test)|on days? \d',
        r'\bdays?\b|\bhours? (?:after|post)|\bweeks? (?:after|post)|follow.?up|time ?points?',
        ('method', 'result')),
    'IndivID': (
        r'(?:participants?|patients?|subjects?|animals?|cases?|volunteers?)\s+(?:were\s+)?(?:identified|numbered|coded|labell?ed|assigned)|'
        r'unique (?:id|identifier|code|number|ear tag)|ear tags?|anonymi[sz]ed (?:id|code|identifier)|'
        r'study (?:id|number|code)s?\b|\b(?:Case|Patient|Participant|Subject|Animal) [A-Z]?\d+\b|\bP\d{1,3}\b|#\d+|'
        r'trap (?:id|site)s?|\bfor each (?:of the )?\d* ?(?:patients?|participants?|individuals?|animals?|ferrets?|cows?)',
        r'\beach (?:patient|participant|individual|animal|subject|ferret|cow)\b|\bindividual(?:ly)?\b|\bper (?:patient|participant|animal)\b',
        ('method', 'result')),
}
BACKGROUND = re.compile(r'(?i)^(?:\d+\.?\s*)?(?:introduction|background|discussion|references?|acknowledg|'
                        r'funding|competing|author contrib|conflicts? of interest|elife assessment|peer review)')
SKIP = re.compile(r'(?i)^(?:references?|bibliography|acknowledg\w*|funding|competing interests?|author contributions?)$')
MAX_SENTENCE = 260


def _sentences(paper):
    title = (paper.get('meta') or {}).get('title') or ''
    if title:
        yield 'Title', title
    for section, body in paper['sections'].items():
        if section.lower() == 'title' or SKIP.match(section.strip()):
            continue
        for part in re.split(r'(?<=[.!?])\s+(?=[A-Z(\d])|\n{2,}', body):
            text = ' '.join(part.split())
            if 25 <= len(text):
                yield section, text[:MAX_SENTENCE]


def score(field, section, text):
    strong, weak, preferred = RULES[field]
    hits = len(re.findall(strong, text, re.I))
    if not hits and not re.search(weak, text, re.I):
        return 0.0
    value = 3.0 * min(hits, 3) + (1.0 if re.search(weak, text, re.I) else 0.0)
    name = section.lower()
    if any(p in name for p in preferred):
        value += 2.0
    if BACKGROUND.match(name):
        value -= 3.0
    if re.search(r'\d', text) and field in ('BiomarkerQuantity', 'TimeDays', 'Units', 'IndivID'):
        value += 0.5
    return value


def search(paper, fields=None, offset=0, per_field=4):
    """{field: [{'section', 'quote', 'score'}, ...]} best first; offset skips earlier-tried candidates."""
    sentences = list(_sentences(paper))
    out = {}
    for field in RULES:
        ranked, seen = [], set()
        for section, text in sentences:
            value = score(field, section, text)
            if value > 0 and text not in seen:
                seen.add(text)
                ranked.append({'section': section, 'quote': text, 'score': round(value, 1)})
        ranked.sort(key=lambda h: -h['score'])
        start = offset if not fields or field in fields else 0
        out[field] = ranked[start:start + per_field] or ranked[:per_field]
    return out
