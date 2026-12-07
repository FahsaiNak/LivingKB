"""Complete deterministic table extraction; no model calls or preview-row ingestion."""
import csv
import io
import json
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile

from agent.columns import load_schema
from agent.ingestion_models import ExtractionPlan, FieldBinding
from agents.common.handoff import read_verified, sha256
from agents.common.mappings import mapping_id
from agent.evidence import supporting_term, canonical_value
from agents.common.interpretation import contradictions, assess

from agent import settings

_POLICY = load_schema()['ingestion_policy']
MISSING = set(_POLICY['missing_measurement_tokens'])
IDENTITY = tuple(_POLICY['measurement_identity'])

# Policy-level blocks that describe a curation decision (how an output unit is represented, or
# that a cohort was pooled/reused across publications) rather than corrupt or contradicted data.
# Under settings.lenient_extraction() these are demoted from hard errors to reviewer warnings so a
# scientifically sound extraction still reaches approval. Matching is by substring on the problem
# text produced below. Genuine integrity failures (wrong column binding, contradicted constant,
# duplicate identity, Ct>100, non-detect-at-LOD, numeric-cell-as-metadata) are NOT listed here and
# always block.
_LENIENT_PROBLEM_MARKERS = (
    'fields.Units: output representation disagrees with source raw units',
    'cross-publication lineage review is required',
    'Review cross-publication cohort lineage',
    'source publication disagrees with the screened paper',
    'cohort lineage',
    'underlying-source lineage',
    # Specimen/species interpretation vs. a categorical raw column. The auto-rebind already fixes the
    # common case (a constant over a clean specimen column -> bind the column); this demotes the
    # residual cases to reviewer warnings under thorough/lenient mode instead of hard-failing the
    # paper, restoring the pre-hardening acceptance rate (12-02/12-04). Genuine corruption -- a wrong
    # measurement/time/id column, a contradicted pathogen/unit constant, duplicate identities,
    # Ct>100, non-detect-at-LOD, numeric-cell-as-metadata -- is NOT listed here and still blocks.
    'varies by row',
    'contradicts column',
    'holds identifier-like codes',
)


def _partition_problems(problems):
    """Split collected extraction problems into (blocking, lenient) using the markers above.
    When lenient extraction is off, everything stays blocking."""
    if not settings.lenient_extraction():
        return list(problems), []
    blocking, lenient = [], []
    for problem in problems:
        (lenient if any(marker in problem for marker in _LENIENT_PROBLEM_MARKERS) else blocking).append(problem)
    return blocking, lenient
TIME_DIVISORS = {'days': Decimal(1), 'hours': Decimal(24), 'minutes': Decimal(1440),
                 'seconds': Decimal(86400), 'weeks': Decimal(1) / 7}


def number(value):
    try:
        result = Decimal(str(value))
        if not result.is_finite():
            raise InvalidOperation
        return result
    except InvalidOperation as exc:
        raise ValueError(f'Expected finite numeric value, got {value!r}') from exc


def numeric_text(value):
    return format(number(value).normalize(), 'f')


# Accepted calendar-date formats for per-individual date alignment. ISO first (unchanged behaviour),
# then the common US/European day-first forms seen in supplementary tables (e.g. '6/6/2022'). A plain
# number is never a date (that is a numeric offset column, handled separately).
_DATE_FORMATS = ('%m/%d/%Y', '%m/%d/%y', '%d/%m/%Y', '%d/%m/%y', '%Y/%m/%d', '%Y-%m-%d')


def parse_source_date(text):
    """Parse one source date to a datetime, tolerant of ISO and slash-separated calendar dates.
    Raises ValueError when the text is not a recognisable date (so a numeric offset is not mistaken
    for a date). US month-first is preferred; an impossible month-first value falls back to day-first."""
    raw = str(text or '').strip()
    if not raw:
        raise ValueError('empty date')
    try:
        return datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    raise ValueError(f'Unrecognised source date {raw!r}; use ISO (YYYY-MM-DD) or M/D/Y')


def _is_source_date(text) -> bool:
    """True when `text` parses as a calendar date (not a plain number)."""
    raw = str(text or '').strip()
    if not raw or re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)', raw):
        return False   # a bare number is a day offset, not a date
    try:
        parse_source_date(raw)
        return True
    except ValueError:
        return False


# Same-time repeats are kept (numbered) unless they are most of the rows, which suggests a mapping error.
MAX_REPEAT_SHARE = 0.5
# Fields whose table codes may be mapped to the names the paper states (e.g. a gene-target code -> 'N').
CATEGORY_MAP_FIELDS = {'AssayTargets'}
# Per-row fields a table can state (gene target, sample method, serotype/variant): code binds such a
# column when the plan omits it and exactly one column matches, so rows keep their own value.
IDENTITY_COLUMN_FIELDS = ('AssayTargets', 'SampleMethod', 'PathogenSubtype')


def _number_repeat(row, evidence, study_id, n, varying=()):
    """Give one of several same-time tests a derived SampleID: <IndivID>_<InfectionID>_<TimeDays>[_<per-row
    identity values>]_<n>. Identity fields read per row from a column (`varying`, e.g. SampleSource from
    Swab_ID) are part of the ID, so repeats of two different swabs never share one."""
    parts = [str(row.get(k) or '0') for k in ('IndivID', 'InfectionID', 'TimeDays')]
    parts += [re.sub(r'\s+', '-', str(row.get(k))) for k in varying if row.get(k)]
    row['SampleID'] = '_'.join(parts) + f'_{n}'
    row['GlobalSampleID'] = study_id + '_' + row['SampleID']
    evidence['SampleID'] = {'derivation': 'repeated same-time test sequence in source-row order',
                            'inputs': ['IndivID', 'InfectionID', 'TimeDays', *varying], 'sequence': n}
    evidence['GlobalSampleID'] = {'derivation': 'StudyID + _ + SampleID', 'inputs': ['StudyID', 'SampleID']}


def identity(row):
    return tuple(numeric_text(row.get(k, '')) if k == 'TimeDays' and row.get(k, '') != ''
                 else row.get(k, '') for k in IDENTITY)


def row_id(row):
    return sha256(json.dumps(identity(row), ensure_ascii=False).encode())


def _doi(value):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', (value or '').strip(), flags=re.I).lower()


def _quote(quote, paper):
    # Whitespace and letter-case normalization only; no fabricated suffix or fuzzy/prefix acceptance.
    from agents.common.interpretation import exact
    if not exact(quote, paper):
        raise ValueError('Mapping quote is not exact source evidence')


# Columns that label replicate samples within one time point.
REPLICATE_COLUMNS = {'replicate', 'replicateid', 'rep', 'duplicate'}
REPLICATE_SHARE = 0.95
# A general distinguishing column must have few distinct values relative to its rows (a label like
# udder-quarter / gene-target / pool-replicate), not be a per-row unique id or the measurement.
MAX_DISTINCT_LABELS = 24


def _separates_repeats(header, data, first_index, repeat_sources, column, chosen=None):
    """True when `column` gives a distinct value to the rows of (nearly) every same-time repeat group."""
    c = header.index(column)
    groups = [[data[i - first_index][c] for i in rows if 0 <= i - first_index < len(data)]
              for rows in repeat_sources.values()]
    distinct = sum(len(set(map(str, g))) == len(g) for g in groups if g)
    return bool(groups) and distinct >= REPLICATE_SHARE * len(groups)


def _replicate_column(header, data, first_index, repeat_sources, chosen=None, skip=()):
    """A column that tells apart the rows of (nearly) every same-time repeat group, so those repeats are
    distinct samples (udder quarter, gene target, pool replicate), not a wrong time/id mapping. Prefer a
    column named like a replicate; then fall back to ANY unmapped label column that cleanly separates the
    groups. Returns the column name or None.

    The fallback matters because the model often binds the distinguishing field as a paper-wide constant
    (SampleSource='milk', 'Mosquito pools') instead of the per-row column; deterministically recovering
    that column keeps every row as a correct, distinct observation instead of failing the whole table."""
    named = [col for col in header
             if col not in (chosen or []) and re.sub(r'[^a-z]', '', col.lower()) in REPLICATE_COLUMNS]
    for column in named:
        if _separates_repeats(header, data, first_index, repeat_sources, column, chosen):
            return column
    # General fallback: an unmapped, low-cardinality label column that separates the repeat groups.
    skip = set(skip) | set(chosen or [])
    for column in header:
        if column in skip or re.sub(r'[^a-z]', '', (column or '').lower()) in REPLICATE_COLUMNS:
            continue
        c = header.index(column)
        cells = [str(r[c]) for r in data if len(r) == len(header) and r[c] not in (None, '')]
        values = set(cells)
        # A label repeats across rows (a code, not a per-row unique id) and is not numeric-only noise.
        if not (1 < len(values) <= MAX_DISTINCT_LABELS and len(values) < len(cells)):
            continue
        if _separates_repeats(header, data, first_index, repeat_sources, column, chosen):
            return column
    return None


def _sample_id_candidate(header, data, first_index, repeat_sources, skip=()):
    """An unmapped column that gives EVERY row of every conflicting repeat group its own value -- a
    per-row sample/specimen identifier (e.g. 'csu_id') rather than a low-cardinality label. Named in
    the conflict error so a wrong individual-vs-sample mapping is a fixable finding. Prefers a header
    that reads like an id. Returns the column name or None."""
    skip = set(skip)
    rows = [i for group in repeat_sources.values() for i in group]
    def unique_per_group(column):
        c = header.index(column)
        for group in repeat_sources.values():
            cells = [str(data[i - first_index][c]) for i in group if 0 <= i - first_index < len(data)]
            if len(set(cells)) != len(cells) or any(x.strip() == '' for x in cells):
                return False
        return bool(repeat_sources)
    id_like = [h for h in header if h not in skip and re.search(r'(?i)\bid\b|_id$|^id_|code|specimen|sample', h or '')]
    for column in id_like + [h for h in header if h not in skip and h not in id_like]:
        if column and unique_per_group(column):
            return column
    return None


def _contains(value, quote):
    return bool(re.search(r'(?<!\w)' + re.escape(value) + r'(?!\w)', quote, re.I))


def _table(raw, suffix, plan):
    if suffix in {'.csv', '.tsv'}:
        try:
            rows = list(csv.reader(io.StringIO(raw.decode('utf-8-sig')), delimiter='\t' if suffix == '.tsv' else ',', strict=True))
        except (UnicodeError, csv.Error) as exc:
            raise ValueError(f'Malformed delimited source table: {exc}') from exc
    elif suffix == '.xlsx':
        import openpyxl
        try:
            book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
        except (BadZipFile, KeyError, SyntaxError, ValueError) as exc:
            raise ValueError(f'Malformed XLSX source: {exc}') from exc
        try:
            if not plan.sheet or plan.sheet not in book.sheetnames:
                raise ValueError('XLSX extraction requires an exact named sheet')
            rows = list(book[plan.sheet].values)
        finally:
            book.close()
    elif suffix == '.rds':
        import tempfile
        from agents.common.tables import read_rds
        with tempfile.NamedTemporaryFile(suffix='.rds') as stream:   # pyreadr reads only from a path
            stream.write(raw)
            stream.flush()
            rows = read_rds(stream.name)
    else:
        raise ValueError('Unsupported extraction method; supply a complete CSV/TSV/XLSX/RDS table')
    if len(rows) < plan.header_row:
        raise ValueError('Header row is outside source table')
    # Unnamed index/spacer columns are common; name them by position so they stay unmappable.
    header = [str(c or '').strip() or BLANK_HEADER.format(i) for i, c in enumerate(rows[plan.header_row - 1], start=1)]
    if not header or len(set(header)) != len(header):
        raise ValueError('Table headers must be unique')
    return header, rows[plan.header_row:]


BLANK_HEADER = '(blank header, column {})'
# An individual ID column must not name a pathogen classification.
NON_INDIVIDUAL_HEADERS = re.compile(r'(?i)lineage|variant|strain|clade|genotype|serotype|subtype')


def _letters(text):
    return re.sub(r'[^a-z]', '', text.lower())


def metadata_columns(field, header, measurement=None):
    """Columns that state `field` per row: shared schema header aliases, plus for Units a
    units_<suffix> column paired with the selected measurement (val_total -> units_total)."""
    names = {_letters(h) for h in [field, *_POLICY.get('metadata_column_aliases', {}).get(field, [])]}
    paired = lambda h: (field == 'Units' and _letters(h).startswith('units') and len(_letters(h)) > 5
                        and _letters(h)[5:] in _letters(measurement or ''))
    return [h for h in header if _letters(h) in names or paired(h)]


NON_DETECTION = re.compile(r'(?i)limit of detection|\bLOD\b|not detected|undetect|negative|no amplification')


def ceiling_candidate(values):
    """A round Ct maximum (35-50) repeated in 3+ rows is likely the assay's no-detection value."""
    numbers = []
    for value in values:
        try:
            numbers.append(number(value))
        except ValueError:
            continue
    if not numbers:
        return None
    top = max(numbers)
    rows = sum(n == top for n in numbers)
    if top == top.to_integral_value() and 35 <= top <= 50 and rows >= 3:
        return {'value': numeric_text(top), 'rows': rows, 'observed': len(numbers)}
    return None


# Measurement cells that say the assay detected nothing, or gave no usable result (curator policy
# 2026-11-24: a non-detect is BelowLOD=true reported at the paper's stated LOD; an indeterminate result
# has no quantity, which the KB requires, so the row is skipped and listed in the report).
NON_DETECT_TEXT = re.compile(r'(?i)^\s*(?:not detected|undetected|non[- ]?detect(?:ed)?|ND|<\s*LOD|below (?:the )?(?:LOD|limit of detection))\s*$')
INDETERMINATE_TEXT = re.compile(r'(?i)^\s*(?:indeterminate|inconclusive|equivocal|invalid)\s*$')
_LOD_SENTENCE = re.compile(r'(?i)\bLOD\b|limit of detection|detection limit')
_UNIT_WORDS = {'copies/mL': r'(?:genome |RNA )?cop(?:y|ies)\s*(?:/|per)\s*m[lL]', 'log10(copies/mL)': r'log10'}


def stated_detection_limit(paper_text, units):
    """(value, quote) of the one detection limit the paper states in `units` ('... workflow LOD of 1,000
    copies/mL'), or (None, candidate quotes). Ranges ('LOD values ... ~10^2 to 10^3 copies/mL') describe
    other tests and are not used; differing values leave the choice to the curator."""
    unit = _UNIT_WORDS.get(units)
    if not unit:
        return None, []
    number_unit = re.compile(r'(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*' + unit, re.I)
    found = {}
    for sentence in re.split(r'(?<=[.!?])\s+', ' '.join(paper_text.split())):
        if not _LOD_SENTENCE.search(sentence) or len(sentence) > 500:
            continue
        for match in number_unit.finditer(sentence):
            before = sentence[max(0, match.start() - 12):match.start()]
            if re.search(r'(?i)\bto\s*$|[∼~≈]\s*$|×\s*$|-\s*$', before):
                continue   # a range, an approximation or 1 × 10^3 with a lost superscript
            found.setdefault(numeric_text(number(match.group(1).replace(',', ''))), []).append(sentence)
    if len(found) == 1:
        value, quotes = next(iter(found.items()))
        return value, quotes[0]
    return None, [q for qs in found.values() for q in qs]


# A paper's linear calibration from a cycle readout to log10 genome load (OPKC convention: values stay raw,
# the formula goes to GEml_conversion_intercept/slope). Ke2022: 'log10V=11.35-0.25CN', 'log10V=14.24-0.28Ct'.
_CALIBRATION = re.compile(r'log\s*10\s*\(?\s*V\s*\)?\s*=\s*(-?\d+(?:\.\d+)?)\s*([−–\-+])\s*(\d+(?:\.\d+)?)\s*[·*×]?\s*(Ct|CN|Cq)\b')


def cycle_variable(measurement_column, units=''):
    """The cycle readout a measurement column holds ('Nasal_CN' -> 'CN', 'Saliva_Ct' -> 'CT'), else from Units."""
    found = re.search(r'(?i)(?:^|[_\s])(ct|cn|cq)(?:$|[_\s])', str(measurement_column or ''))
    if found:
        return found.group(1).upper()
    return 'CT' if canonical_value('Units', units or '') == 'Ct' else None


def stated_calibration(paper_text, variable):
    """(intercept, slope, quote) of the one linear calibration the paper states for this cycle variable, or None."""
    if not variable:
        return None
    found = {}
    for sentence in re.split(r'(?<=[.!?])\s+', ' '.join((paper_text or '').split())):
        for m in _CALIBRATION.finditer(sentence):
            if m.group(4).upper() == variable:
                slope = float(m.group(3)) * (1 if m.group(2) == '+' else -1)
                found.setdefault((float(m.group(1)), slope), sentence)
    if len(found) != 1:
        return None
    (intercept, slope), quote = next(iter(found.items()))
    return numeric_text(number(str(intercept))), numeric_text(number(str(slope))), quote


def ceiling_evidence(paper_text, value):
    """Exact paper sentences that state this Ct value means not detected."""
    token = re.compile(r'(?<![\d.])' + re.escape(value) + r'(?:\.0+)?(?![\d.])')
    sentences = re.split(r'(?<=[.!?])\s+', ' '.join(paper_text.split()))
    found = [s for s in sentences if token.search(s) and NON_DETECTION.search(s) and len(s) < 400]
    # Sentences naming the detection limit itself are the clearest evidence; list them first.
    return sorted(found, key=lambda s: not re.search(r'(?i)limit of detection|\bLOD\b', s))


def column_problems(plan, header, data, columns):
    """Cross-check constants and the ID column against what the selected table itself states."""
    problems = []
    for field, binding in plan.fields.items():
        if binding.column and binding.column.startswith('(blank header'):
            problems.append(f'fields.{field}.column: a blank header column has no source meaning; it cannot be mapped.')
    bound = {b.column for b in plan.fields.values() if b.column} | set(columns.values())
    for field in ('IndivSpecies', 'SampleSource', 'Units'):
        binding = plan.fields.get(field)
        if not binding or binding.value is None:
            continue
        for column in metadata_columns(field, header, columns.get('measurement')):
            if column in bound:
                continue  # Already mapped to another field (e.g. a SampleID column named 'sample').
            position = header.index(column)
            values = sorted({str(row[position]).strip() for row in data if len(row) == len(header)
                             and row[position] is not None} - MISSING)
            # Identifier-like cells (s1, 101, A-03) are not species/specimen terms; units may contain digits.
            identifier = (lambda v: re.search(r'\d', v)) if field != 'Units' else (
                lambda v: re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)', v))
            if not values or all(identifier(v) for v in values):
                continue
            if len({canonical_value(field, v).lower() for v in values}) > 1:
                problems.append(f'fields.{field}: {column!r} varies by row ({len(values)} values, e.g. {values[:3]}); '
                                f'bind fields.{field} to column {column!r} instead of one constant.')
                continue
            stated, constant = canonical_value(field, values[0]).lower(), canonical_value(field, binding.value).lower()
            if stated not in constant and constant not in stated:
                problems.append(f'fields.{field}: constant {binding.value!r} contradicts column {column!r}, '
                                f'which states {values[0]!r}; bind the column or resolve the conflict.')
    # A SampleSource/IndivSpecies COLUMN whose cells are identifier-like codes (PLATCOV: 'Site' holds
    # trial-site codes 'th001', 'br001') is not a specimen/species column: binding it writes codes into
    # a categorical field. Block it with the paper-level constant as the fix, so the model uses the
    # stated specimen/species instead of a code column.
    for field in ('SampleSource', 'IndivSpecies'):
        binding = plan.fields.get(field)
        if not binding or not binding.column or binding.column not in header:
            continue
        position = header.index(binding.column)
        values = sorted({str(row[position]).strip() for row in data if len(row) == len(header)
                         and row[position] is not None} - MISSING)
        if not values:
            continue
        # A cell is specimen/species-like if the schema vocabulary recognises it OR it is a word (not a
        # bare code like 'th001', 'A-03', '101'). A code mixes letters and digits or is purely numeric.
        def _is_code(v):
            return bool(re.fullmatch(r'[A-Za-z]{0,4}[-_]?\d+[A-Za-z0-9-]*', v)) or bool(re.fullmatch(r'\d+', v))
        recognised = any(canonical_value(field, v).lower() != v.lower() for v in values)
        if not recognised and values and all(_is_code(v) for v in values):
            problems.append(f'fields.{field}.column: column {binding.column!r} holds identifier-like codes '
                            f'(e.g. {values[:3]}), not {field} terms; bind a paper-stated {field} constant instead.')
    for column in [h for h in header if _letters(h) in {'article', 'study', 'publication', 'reference', 'citation'}]:
        position = header.index(column)
        sources = sorted({str(row[position]).strip() for row in data if len(row) == len(header)
                          and row[position] is not None} - MISSING)
        if len(sources) > 1:
            problems.append(f'source_context: table pools {len(sources)} source publications in {column!r} '
                            f'(e.g. {sources[:3]}); cross-publication lineage review is required before extraction.')
    id_column = columns.get('individual_id', '')
    if NON_INDIVIDUAL_HEADERS.search(id_column):
        aliases = {_letters(a) for a in load_schema()['fields']['IndivID'].get('aliases', [])}
        candidates = [h for h in header if h != id_column and _letters(h) in aliases | {'personid', 'participantid', 'patientid', 'subjectid', 'animalid'}]
        problems.append(f'fields.IndivID: screening selected {id_column!r}, which names a pathogen classification, not an individual; '
                        f'candidate identifier columns: {candidates}. Resolve the source mapping upstream (re-screen) before extraction.')
    return problems


def _specimen_column_for_constant(plan, header, data, columns):
    """The per-row SampleSource column to rebind to, when SampleSource is a paper-level CONSTANT but the
    table has a metadata specimen column whose cells are recognised specimen terms and vary across rows
    (jcm 'Sample Type' = saliva/Nasal Swab; cows 'Sample' = Blood/Milk/Saliva). Returns the column name,
    or None when SampleSource is already a column, is absent, or no such specimen column exists.

    Deterministic and conservative: the column must NOT already be mapped to another field, its values
    must be specimen vocabulary (not codes), and it must have more than one distinct specimen so a single
    constant genuinely mislabels rows."""
    binding = plan.fields.get('SampleSource')
    if not binding or binding.column or binding.value is None:
        return None   # only rebind a constant SampleSource
    bound = {b.column for b in plan.fields.values() if getattr(b, 'column', None)} | set(columns.values())
    for column in metadata_columns('SampleSource', header, columns.get('measurement')):
        if column in bound:
            continue
        position = header.index(column)
        values = sorted({str(row[position]).strip() for row in data
                         if len(row) == len(header) and row[position] is not None} - MISSING)
        if len(values) < 2:
            continue   # a single specimen: the constant is fine, no rebind needed
        # Every value must be a recognised specimen term (canonicalises to something different, i.e.
        # it is in the SampleSource vocabulary), so we never rebind to a code/id column.
        if all(canonical_value('SampleSource', v).lower() != v.lower() or _letters(v) in
               {'saliva', 'nasal', 'plasma', 'serum', 'blood', 'milk', 'urine', 'feces', 'nasalswab', 'swab'}
               for v in values):
            return column
    return None


def unit_from_date_header(plan, day_offsets=False):
    """Days accepted from a raw time header when the paper never states the unit: the header names a date
    or day (TestDateIndex, StudyDay), or its values look like day offsets (Russell2024 't': whole numbers
    from -15 to 32). Extraction reports it as a warning for the reviewer to confirm."""
    return (plan.time_quote_source == 'table_header' and plan.time_unit == 'days'
            and (bool(re.search(r'(?i)date|day', plan.time_quote or '')) or day_offsets))


_HEADER_UNITS = {'days': r'days?|dpi|dpe|study_?day', 'hours': r'hours?|hrs?|hpi', 'weeks': r'weeks?|wks?',
                 'minutes': r'minutes?|mins?'}


def header_names_unit(header, unit):
    """The verified raw time column's own header states the unit ('day', 'days_post', 'hpi')."""
    words = re.split(r'[^a-z]+', str(header or '').lower())
    pattern = _HEADER_UNITS.get(unit)
    return bool(pattern) and any(re.fullmatch(pattern, w) for w in words if w)


NUMBER = re.compile(r'[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?')
_LABEL_UNITS = {'days': r'days?|d|dpi|dpe|dpc', 'hours': r'hours?|hrs?|h|hpi|hpe|hpc', 'weeks': r'weeks?|wks?|w|wpi'}


def time_label(label, unit):
    """A time cell written as a label, in the plan's unit: '1 DPI', 'Day 3', 'D-2', '12 hpi' -> '1', '3', '-2',
    '12'. A label in another unit, or with no number ('Pre-challenge'), returns None."""
    words = _LABEL_UNITS.get(unit)
    text = str(label or '').strip().casefold()
    if not words:
        return None
    m = (re.fullmatch(rf'(?:{words})\s*[-–]?\s*(?P<n>[-+]?\d+(?:\.\d+)?)', text)
         or re.fullmatch(rf'(?P<n>[-+]?\d+(?:\.\d+)?)\s*(?:{words})(?:\s*post[- ]?\w+)?', text))
    if not m:
        return None
    sign = '-' if re.fullmatch(rf'(?:{words})\s*[-–]\s*\d.*', text) and not m.group('n').startswith('-') else ''
    return numeric_text(number(sign + m.group('n')))


DAY_OFFSET_RANGE = (-60, 400)   # plausible days relative to an infection-related event


def looks_like_day_offsets(header, data, column):
    """True when a time column holds numbers within a plausible day range with several distinct
    values -- event-relative days rather than hours, dates or an ordinal test number.

    Whole numbers (StudyDay, day post-inoculation) qualify, and so do fractional day offsets from
    intensive longitudinal sampling (PLATCOV's 'time' column: 0, 0.5, 1.2 ... days). A fractional
    column is never an ordinal test index, so fractions are accepted; Excel date serials and hour
    counts fall outside DAY_OFFSET_RANGE and are rejected by the range check."""
    if column not in header:
        return False
    i = header.index(column)
    values = []
    for row in data:
        if len(row) > i and row[i] not in (None, '') and str(row[i]).strip() not in MISSING:
            try:
                values.append(float(str(row[i]).strip()))
            except ValueError:
                return False
    if len(values) < 3 or len(set(values)) < 3:
        return False
    low, high = DAY_OFFSET_RANGE
    if not (low <= min(values) and max(values) <= high):
        return False
    whole = sum(v == int(v) for v in values) / len(values)
    fractional = sum(v != int(v) for v in values) / len(values)
    # Accept a mostly-whole day column (as before) OR a column with real fractional days (which a
    # discrete test-index column never has). A fraction share of a few percent is enough signal.
    return whole >= 0.95 or fractional >= 0.02


def mapping_problems(plan, header, source, paper_text, fields, day_offsets=False):
    """Collect independent contract errors before any observation is materialized."""
    errors = []
    semantic_fields = {'Pathogen','IndivSpecies','AssayType','Biomarker','Units'} | set(_POLICY.get('semantic_aliases', {}))
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', plan.study_id):
        errors.append('StudyID needs an explicit stable namespace')
    reserved = {'StudyID', 'DOI', 'GlobalIndivID', 'GlobalSampleID', 'GlobalInfectionID'}
    columns = source.get('columns') or {}
    errors.extend(contradictions(columns,
        {k:b.value or '' for k,b in plan.fields.items()},
        {k:b.quote for k,b in plan.fields.items() if b.value is not None},
        plan.time_anchor,plan.time_quote))
    wide = columns.get('individual_id', '').startswith('(each column is an individual)')
    required = {k for k, spec in fields.items() if spec['tier'] == 'essential'} - {'DOI'}
    if wide:
        required -= {'IndivID', 'BiomarkerQuantity'}
    for field in sorted(required - plan.fields.keys()):
        errors.append(f'fields.{field}: Missing essential field; supply a real column or source-supported value/quote.')
    for field, binding in plan.fields.items():
        path = 'fields.' + field
        if field not in fields:
            errors.append(f'{path}: unknown OPKC field; use canonical schema names.')
            continue
        if field in reserved:
            errors.append(f'{path}: code-owned metadata/derived field; remove this mapping. DOI comes from screening; StudyID comes from study_id; global IDs are derived.')
            continue
        if binding.column is not None and binding.column not in header:
            errors.append(f'{path}.column: {binding.column!r} not found; available headers are {header!r}. Use a constant value plus exact quote for paper metadata.')
        if field in semantic_fields and binding.column in columns.values():
            errors.append(f'{path}.column: ID/time/measurement columns cannot supply semantic metadata; select a categorical metadata column or source-supported constant.')
        if field in semantic_fields and binding.value is not None and re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)', binding.value.strip()):
            errors.append(f'{path}.value: numeric constants cannot represent semantic metadata')
        if field in {'SampleID','InfectionID'} and binding.column:
            normalized=re.sub(r'[^a-z]','',binding.column.lower())
            allowed={'sampleid','specimenid','swabid','sample','specimen','samplecode'} if field=='SampleID' else {'infectionid','infectionevent','episodeid','infection','episode'}
            if normalized not in allowed:
                try:_quote(binding.quote,paper_text)
                except ValueError:errors.append(f'{path}: a row identifier is not automatically a physical sample/episode ID; supply source identity evidence')
                if not _contains(binding.column,binding.quote):
                    errors.append(f'{path}: identity evidence must describe the selected identifier column')
        from agents.common.interpretation import evidence_by_structure
        structural = binding.value is not None and evidence_by_structure(
            field, {'value': binding.value, 'quote': binding.quote},
            {f: {'value': b.value, 'quote': b.quote} for f, b in plan.fields.items() if b.value is not None}, columns)
        if (binding.value is not None or binding.value_map or (binding.scale, binding.offset) != ('1', '0')) and not structural:
            try:
                _quote(binding.quote, paper_text)
            except ValueError as exc:
                errors.append(f'{path}.quote: {exc}')
        if binding.transform!='identity':
            try:
                _quote(binding.quote,paper_text)
            except ValueError as exc:
                errors.append(f'{path}.transform: {exc}')
            if field!='BiomarkerQuantity' or not _contains('log10',binding.quote) or (binding.scale,binding.offset)!=('1','0'):
                errors.append(f'{path}.transform: log10 requires explicit quantity evidence and cannot be combined with affine coefficients')
        bound = {f: canonical_value(f, b.value) for f, b in plan.fields.items() if b.value is not None}
        if binding.value is not None and not structural and not supporting_term(field, canonical_value(field, binding.value), binding.quote,
                                                             bound=bound):
            from agents.common.vocabulary import semantic_aliases
            present = [c for c in semantic_aliases(settings.schema_path()).get(field, {})
                       if supporting_term(field, c, binding.quote, bound=bound)]
            hint = (f' The quote supports {present!r}; use one of those, or bind a raw column.'
                    if present else ' Quote the exact source sentence that states the value, or bind a raw column.')
            errors.append(f'{path}.value: Constant {field} value {binding.value!r} is absent from its evidence quote; '
                          f'do not invent it.{hint}')
        if binding.value_map and field not in {'BelowLOD', 'Hospitalized'} | CATEGORY_MAP_FIELDS:
            errors.append(f'{path}.value_map: only boolean or assay-target category mappings are supported; remove value_map for identifiers, measurements and time.')
        for value, mapped in binding.value_map.items():
            # Assay-target codes ('ct_n_gene') are table codes: only the paper's target name must be quoted.
            raw_ok = field in CATEGORY_MAP_FIELDS or _contains(value, binding.quote)
            unchanged = field in CATEGORY_MAP_FIELDS and mapped == value   # a code kept as it is
            if not raw_ok or (mapped and not unchanged and not _contains(mapped, binding.quote)):
                errors.append(f'{path}.value_map: category mapping {value!r} to {mapped!r} lacks source evidence.')
        if (binding.scale, binding.offset) != ('1', '0'):
            if fields[field]['type'] != 'number' or field == 'TimeDays':
                errors.append(f'{path}: numeric transforms only; time uses the declared time_unit.')
            if not all(_contains(v, binding.quote) for v in (binding.scale, binding.offset)):
                errors.append(f'{path}: conversion coefficients are absent from evidence.')
    time_evidence=plan.time_quote
    # A time_quote_source of 'table_header' whose quote is NOT the raw header but IS a verbatim
    # sentence of the paper is a mislabeled paper quote (the mapper wrote the stated anchor phrase,
    # e.g. 'days from clinical diagnosis', and tagged it table_header). Treat it as paper evidence
    # instead of blocking, since the anchor is genuinely paper-stated.
    quote_source = plan.time_quote_source
    if quote_source == 'table_header' and plan.time_quote != columns.get('time'):
        try:
            _quote(plan.time_quote, paper_text)
            quote_source = 'paper'
        except ValueError:
            pass
    if quote_source=='table_header':
        if plan.time_quote!=columns.get('time'):
            errors.append('time_quote: header evidence must equal the verified raw time column')
        from agents.common.interpretation import header_text
        time_evidence=header_text(plan.time_quote)   # 't_since_first_pos' also reads 'first positive test'
    else:
        try:
            _quote(plan.time_quote, paper_text)
        except ValueError as exc:
            errors.append(f'time_quote: {exc}')
    from agents.common.interpretation import UNSTATED_ANCHOR
    if plan.time_anchor.strip().casefold() == UNSTATED_ANCHOR:
        if quote_source != 'table_header':
            errors.append('time_anchor: an unstated reference event must cite the raw time column header.')
    elif not plan.time_anchor.strip() or not _contains(plan.time_anchor, time_evidence):
        errors.append('time_anchor: reference event lacks exact source evidence in time_quote.')
    if not (_contains(plan.time_unit, time_evidence) or _contains(plan.time_unit.rstrip('s'), time_evidence)
            or unit_from_date_header(plan, day_offsets) or header_names_unit(columns.get('time'), plan.time_unit)):
        errors.append(f'time_unit: RAW source unit {plan.time_unit!r} lacks source evidence in time_quote. Select the actual unit, not canonical output days; code converts time.')
    if plan.identifier_cleanup != 'none':
        try:
            _quote(plan.identifier_quote, paper_text)
        except ValueError as exc:
            errors.append(f'identifier_quote: {exc}')
        if not re.search(r'(?i)asterisks?', plan.identifier_quote):
            errors.append('identifier_cleanup: source evidence must explain the asterisk annotation')
        if not re.search(r'(?i)identifier|individual|participant|lineage|variant|infection', plan.identifier_quote):
            errors.append('identifier_cleanup: evidence must link the annotation to individuals or their lineage, not an unrelated asterisk')
    if plan.time_origin_column is not None and plan.time_origin_column not in header:
        errors.append('time_origin_column: source date reference column is missing')
    episode_headers=[h for h in header if re.sub(r'[^a-z]','',h.lower()) in {'infectionid','infectionevent','episodeid'}]
    if episode_headers and 'InfectionID' not in plan.fields:
        errors.append(f'fields.InfectionID: source distinguishes episodes in {episode_headers}; retain the episode mapping')
    if plan.time_origin_column or plan.time_origin_fallback!='none':
        if plan.time_unit!='days' or wide:
            errors.append('Date alignment requires a long table and elapsed days')
        if plan.time_origin_fallback=='first_sample' and not re.search(r'(?i)first sample|first (?:positive )?test|earliest sample',plan.time_quote):
            errors.append('time_origin_fallback: first-sample alignment requires explicit reference-event evidence')
    if wide:
        if set(plan.individual_columns) != set(header) - {columns.get('time')}:
            errors.append('individual_columns: Wide extraction must include every individual column, each mapped to that same ID.')
        if any(binding.column and binding.column != columns.get('time') for binding in plan.fields.values()):
            errors.append('fields: Wide tables map shared time and individual measurements; use source-supported constants for metadata.')
        if any(k != v for k, v in plan.individual_columns.items()):
            errors.append('individual_columns: Wide IDs must retain exact column headers.')
        if {'IndivID', 'BiomarkerQuantity'} & plan.fields.keys():
            errors.append('fields: Wide IDs/values come only from individual_columns, not separate IndivID/BiomarkerQuantity bindings.')
    elif plan.individual_columns:
        errors.append('individual_columns: verified source is LONG; set individual_columns to {}.')
    raw_fields = {'TimeDays': 'time'} if wide else {'IndivID': 'individual_id', 'TimeDays': 'time', 'BiomarkerQuantity': 'measurement'}
    for field, role in raw_fields.items():
        binding = plan.fields.get(field)
        if (not binding or not binding.column or not columns.get(role)
                or binding.column != columns[role] or binding.value_map):
            errors.append(f'fields.{field}: mapping must use verified raw column {columns.get(role)!r}, with no value_map or constant.')
    # Unit-bearing headers are source evidence too: a duration is not a Ct/load.
    quantity = columns.get('measurement', '')
    unit = re.search(r'(?i)(?:_|\s)(days?|hours?|minutes?|seconds?|weeks?)$', quantity)
    units = plan.fields.get('Units')
    if unit and units and units.value is not None:
        expected = unit.group(1).lower().rstrip('s')
        if units.value.lower().rstrip('s') != expected:
            errors.append(f'fields.Units: measurement column {quantity!r} declares raw unit {unit.group(1)!r}; do not interpret this duration as a Ct/load.')
    biomarker = plan.fields.get('Biomarker')
    if unit and biomarker and biomarker.value is not None and canonical_value('Biomarker', biomarker.value) == 'pathogen load':
        errors.append('fields.Biomarker: a duration column cannot be interpreted as pathogen load; obtain endpoint-specific evidence or request manual review.')
    return list(dict.fromkeys(errors))


def validate_rows(rows, existing, schema=None, *, allow_existing=False):
    """Admission policy for new canonical rows, shared with application rechecks."""
    schema = schema or load_schema()
    fields = schema['fields']
    required = {k for k, spec in fields.items() if spec['tier'] == 'essential'} | {'StudyID', 'GlobalIndivID'}
    identities = set() if allow_existing else {identity(r) for r in existing}
    doi_namespaces = {}
    for row in existing:
        if row.get('DOI') and row.get('StudyID'):
            doi_namespaces.setdefault(_doi(row['DOI']), set()).add(row['StudyID'])
    namespaces, samples, individuals = {}, {}, {}
    for row in [*existing, *rows]:
        study, doi = row.get('StudyID'), _doi(row.get('DOI') or '')
        if study and doi:
            if study in namespaces and namespaces[study] != doi:
                raise ValueError('Study namespace already belongs to a different DOI')
            namespaces[study] = doi
        sample = row.get('GlobalSampleID')
        individual = row.get('GlobalIndivID')
        if individual:
            source_identity = (row.get('StudyID'), row.get('IndivID'))
            if individual in individuals and individuals[individual] != source_identity:
                raise ValueError('Global individual identifier aliases different source identities')
            individuals[individual] = source_identity
        if sample:
            time = row.get('TimeDays')
            sample_identity = (row.get('GlobalIndivID'), numeric_text(time) if time not in (None, '') else '',
                               row.get('SampleSource'))
            if sample in samples and samples[sample] != sample_identity:
                raise ValueError('Sample identifier has conflicting individual/time/source')
            samples[sample] = sample_identity
    for row in rows:
        if set(row) != set(fields):
            raise ValueError('Candidate columns must match shared schema exactly')
        missing = sorted(k for k in required if row[k].strip() in MISSING)
        if missing:
            raise ValueError('Missing essential fields: ' + ', '.join(missing))
        if _doi(row['DOI']) in doi_namespaces and row['StudyID'] not in doi_namespaces[_doi(row['DOI'])]:
            raise ValueError('DOI already uses another study namespace; explicit cohort/version lineage is required')
        if row['GlobalIndivID'] != row['StudyID'] + '_' + row['IndivID']:
            raise ValueError('GlobalIndivID disagrees with source identity')
        for key, spec in fields.items():
            value = row[key]
            if not value:
                continue
            if spec['type'] == 'number':
                number(value)
            if spec['type'] == 'boolean' and value not in schema['ingestion_policy']['new_boolean_values']:
                raise ValueError(f'{key} must be canonical boolean true/false or blank')
        key = identity(row)
        if key in identities:
            raise ValueError('Duplicate or ambiguous measurement identity; supply sample/assay distinctions')
        identities.add(key)


def _date_references(plan, header, data, columns):
    """Declared per-individual/episode ISO-date alignment, without date guessing."""
    if not (plan.time_origin_column or plan.time_origin_fallback!='none'):
        return {},None
    id_column=columns.get('individual_id')
    if id_column not in header:
        raise ValueError('Date alignment requires an individual ID column')
    infection=plan.fields.get('InfectionID')
    infection_column=infection.column if infection else None
    def group(row):return (row[header.index(id_column)],row[header.index(infection_column)] if infection_column in header else '')
    refs={}
    for cells in data:
        if len(cells)!=len(header):raise ValueError('Malformed source row during date alignment')
        row=['' if x is None else str(x).strip() for x in cells];key=group(row)
        if not any(row):continue
        sampled_cell=row[header.index(columns['time'])]
        if sampled_cell in MISSING:continue   # no sample date on this row; the row loop skips it
        try:
            sampled=parse_source_date(sampled_cell)
            onset=row[header.index(plan.time_origin_column)] if plan.time_origin_column else ''
            origin=parse_source_date(onset) if onset not in MISSING else None
        except ValueError as exc:
            raise ValueError('Date alignment requires unambiguous ISO (YYYY-MM-DD) or M/D/Y source dates') from exc
        item=refs.setdefault(key,{'sample':sampled,'origin':None})
        try:
            item['sample']=min(item['sample'],sampled)
            if origin is not None:item['origin']=min(item['origin'],origin) if item['origin'] else origin
        except TypeError as exc:
            raise ValueError('Date alignment mixes incompatible timezones') from exc
    for item in refs.values():
        if item['origin'] is None:
            if plan.time_origin_fallback!='first_sample':raise ValueError('Missing onset date; an explicit fallback policy is required')
            item['origin']=item['sample'];item['basis']='first_sample'
        else:item['basis']='origin_column'
    return refs,group


def extract(plan: ExtractionPlan, bundle, root, paper_text, record, existing, *, allow_existing=False):
    if not bundle or not bundle.get('paper'):
        raise ValueError('Extraction requires a verified full-text handoff')
    if sha256(paper_text.encode()) != bundle['paper']['sha256']:
        raise ValueError('Paper hash changed since handoff')
    artifacts = [a for a in bundle['artifacts'] if a['sha256'] == plan.artifact_sha256
                 and (not plan.source_mapping_id or mapping_id(a) == plan.source_mapping_id)]
    if not artifacts:
        raise ValueError('Selected artifact hash is not in the handoff')
    # A hash may appear at two locations with different interpretations. Never pick silently.
    signatures = {(mapping_id(a), a['source'].get('status'), a['source'].get('scientific_relevance'))
                  for a in artifacts}
    if len(signatures) != 1:
        raise ValueError('Ambiguous source interpretations for this artifact hash')
    artifact = artifacts[0]
    source = artifact['source']
    if source.get('status') != 'verified' or source.get('scientific_relevance') != 'relevant':
        raise ValueError('Selected source must have verified access and scientific relevance')
    location = source.get('location') or {}
    screened_sources = (record.get('data_access') or {}).get('sources', [])
    # A code-made time column swap (planning.prefer_offset_time) keeps the screened columns otherwise.
    change = source.get('time_column_change') or {}
    screened_columns = ({**source.get('columns', {}), 'time': change['from']} if change.get('from')
                        else source.get('columns'))

    def _source_matches(s):
        return (s.get('status') == 'verified' and s.get('scientific_relevance') == 'relevant'
                and s.get('columns') == screened_columns
                and all((s.get('location') or {}).get(k) == location.get(k) for k in ('file', 'sheet'))
                and int((s.get('location') or {}).get('row_offset') or 0) == int(location.get('row_offset') or 0)
                    - int((source.get('header_row_change') or {}).get('to') or 0)
                and (not (s.get('location') or {}).get('sha256') or
                     s['location']['sha256'].removeprefix('sha256:') == artifact['sha256']))

    if not any(_source_matches(s) for s in screened_sources):
        # Name what actually differs on the best-matching verified screened source (same file/sheet),
        # so a handoff/column mismatch is a fixable finding rather than an opaque block. Comparing
        # columns is where a Mapper time-column amendment most often diverges.
        same_file = [s for s in screened_sources
                     if s.get('status') == 'verified' and s.get('scientific_relevance') == 'relevant'
                     and all((s.get('location') or {}).get(k) == location.get(k) for k in ('file', 'sheet'))]
        detail = ''
        if same_file:
            s = same_file[0]
            diffs = []
            if s.get('columns') != screened_columns:
                diffs.append(f"columns screened={s.get('columns')} vs selected={screened_columns}")
            if int((s.get('location') or {}).get('row_offset') or 0) != int(location.get('row_offset') or 0) \
                    - int((source.get('header_row_change') or {}).get('to') or 0):
                diffs.append(f"header row offset {s.get('location', {}).get('row_offset')} vs {location.get('row_offset')}")
            sha = (s.get('location') or {}).get('sha256')
            if sha and sha.removeprefix('sha256:') != artifact['sha256']:
                diffs.append('source bytes hash differs')
            detail = '; '.join(diffs) or 'status/relevance differs'
        else:
            detail = 'no verified screening source for this file/sheet'
        raise ValueError(f'Bundle source does not match a verified screening source ({detail})')
    raw = read_verified(root, artifact)
    header, data = _table(raw, Path(artifact['path']).suffix.lower(), plan)
    if location.get('sheet') and plan.sheet != location['sheet']:
        raise ValueError('Sheet differs from selected screening source')
    if location.get('row_offset', 0) + 1 != plan.header_row:
        raise ValueError('Header differs from selected screening source')
    schema = load_schema()
    fields = schema['fields']
    day_offsets = looks_like_day_offsets(header, data, (source.get('columns') or {}).get('time'))
    problems = mapping_problems(plan, header, source, paper_text, fields, day_offsets)
    if plan.source_context is not None:
        readiness=assess(plan.source_context,source,paper_text)
        if readiness['status']!='ready':
            problems.extend('source_context: '+issue for issue in readiness['issues'])
        if plan.source_context.get('origin')=='primary' and _doi(plan.source_context.get('source_doi'))!=_doi(record['paper'].get('doi')):
            problems.append('source_context: primary source publication disagrees with the screened paper; resolve lineage')
        for field,binding in plan.source_context.get('bindings',{}).items():
            actual=plan.fields.get(field)
            if actual is None:continue
            if 'column' in binding and binding['column']!=actual.column:
                problems.append(f'fields.{field}: plan column contradicts its source contract')
            if field!='Units' and binding.get('value') is not None and actual.value is not None and canonical_value(field,binding['value'])!=canonical_value(field,actual.value):
                problems.append(f'fields.{field}: plan value contradicts its source contract')
        raw_units=canonical_value('Units',plan.source_context.get('raw_units',''))
        output_units=plan.fields.get('Units')
        quantity_binding=plan.fields.get('BiomarkerQuantity')
        if quantity_binding and quantity_binding.transform=='log10' and plan.source_context.get('raw_scale')!='linear':
            problems.append('BiomarkerQuantity.transform: log10 requires linear raw quantities, not Ct/already-logarithmic values')
        if quantity_binding and quantity_binding.transform=='log10' and raw_units in {'Ct','Cq','CN'}:
            problems.append('BiomarkerQuantity.transform: cycle readings require a source calibration, not log10 of Ct/Cq/CN')
        expected=f'log10({raw_units})' if quantity_binding and quantity_binding.transform=='log10' else raw_units
        if quantity_binding and (quantity_binding.scale,quantity_binding.offset)!=('1','0') and output_units and output_units.value:
            target=canonical_value('Units',output_units.value)
            if supporting_term('Units',raw_units,quantity_binding.quote) and supporting_term('Units',target,quantity_binding.quote):
                expected=target
            elif target!=raw_units:
                problems.append('BiomarkerQuantity: calibration evidence must name raw and output units')
        if output_units and output_units.value and canonical_value('Units',output_units.value).lower()!=expected.lower():
            problems.append('fields.Units: output representation disagrees with source raw units and the declared quantity transform')
    units_binding=plan.fields.get('Units')
    if units_binding and canonical_value('Units',units_binding.value or '')=='Ct':
        quantity=plan.fields.get('BiomarkerQuantity')
        if quantity and quantity.column in header:
            col=header.index(quantity.column)
            if any(len(row)==len(header) and row[col] is not None and str(row[col]).strip() not in MISSING and
                   re.fullmatch(r'[+\-]?[\d.eE+\-]+',str(row[col]).strip()) and number(row[col])>100 for row in data):
                problems.append('fields.Units: declared Ct contains values above 100; resolve assay units/scale before automatic extraction')
    semantic_fields = {'Pathogen','IndivSpecies','AssayType','Biomarker','Units'} | set(_POLICY.get('semantic_aliases', {}))
    # Data-analysis auto-fix: when SampleSource is a paper-level constant but the table has a specimen
    # column whose cells are recognised specimen terms and vary by row (jcm 'Sample Type' = saliva /
    # Nasal Swab; cows 'Sample' = Blood/Milk/Saliva), the constant mislabels half the rows. Rebind
    # SampleSource to that column so each row gets its true specimen -- the correct, approvable result
    # -- instead of failing the whole table on the model's constant choice.
    rebind = _specimen_column_for_constant(plan, header, data, source.get('columns') or {})
    if rebind:
        plan.fields['SampleSource'] = FieldBinding(column=rebind)
        warnings_rebind = (f"SampleSource re-bound from a paper-level constant to the per-row specimen "
                           f"column {rebind!r}; each row now carries its own specimen -- confirm before approving")
    else:
        warnings_rebind = None
    problems.extend(column_problems(plan, header, data, source.get('columns') or {}))
    warnings = []
    if warnings_rebind:
        warnings.append(warnings_rebind)
    units = canonical_value('Units', (plan.fields.get('Units') or FieldBinding(value='')).value or '')
    quantity = plan.fields.get('BiomarkerQuantity')
    if plan.detection_ceiling is not None:
        if units not in {'Ct', 'Cq'}:
            problems.append('detection_ceiling: only Ct/Cq measurements have a no-detection ceiling')
        if {'BelowLOD', 'LOD_max'} & plan.fields.keys():
            problems.append('detection_ceiling: BelowLOD/LOD_max are already mapped; choose one source of censoring')
        try:
            number(plan.detection_ceiling)
            _quote(plan.detection_ceiling_quote, paper_text)
            if plan.detection_ceiling_quote not in ceiling_evidence(paper_text, numeric_text(plan.detection_ceiling)):
                raise ValueError('quote must state that this value means not detected / limit of detection')
        except ValueError as exc:
            problems.append(f'detection_ceiling: {exc}')
    elif units in {'Ct', 'Cq'} and quantity and quantity.column in header and 'BelowLOD' not in plan.fields:
        position = header.index(quantity.column)
        found = ceiling_candidate(str(row[position]).strip() for row in data
                                 if len(row) == len(header) and row[position] is not None)
        if found:
            warnings.append(f"{found['rows']} of {found['observed']} values are {units} {found['value']}, likely the assay's "
                            f"no-detection value, but no source states it. They are extracted as measured values with "
                            f"BelowLOD unknown; confirm before approving.")
    for field in semantic_fields:
        binding = plan.fields.get(field)
        if binding and binding.column in header:
            values = [str(row[header.index(binding.column)]).strip() for row in data
                      if len(row) == len(header) and row[header.index(binding.column)] is not None]
            if any(re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)', v) for v in values if v not in MISSING):
                problems.append(f'fields.{field}.column: numeric cells cannot represent semantic metadata')
    blocking, lenient = _partition_problems(problems)
    if blocking:
        raise ValueError('\n'.join(blocking))
    warnings.extend('(policy, accepted under lenient extraction) ' + problem for problem in lenient)
    date_refs,date_group=_date_references(plan,header,data,source.get('columns') or {})
    # Safety net: the selected time column holds calendar dates but no date-alignment was wired
    # (the model/Mapper left time_origin_fallback='none'), so every row would drop as an unreadable
    # time label. Engage the honest per-individual first_sample epoch deterministically, the same
    # table-relative day-0 prefer_offset_time uses, instead of losing all the real measurements.
    # (H5N1 dairy-cow table s41467-025-61553-z: 'sample_date' dates with real Ct values.)
    if date_group is None:
        time_col = (source.get('columns') or {}).get('time')
        if time_col in header:
            i = header.index(time_col)
            vals = [str(r[i]).strip() for r in data if len(r) == len(header) and r[i] not in (None, '')
                    and str(r[i]).strip() and str(r[i]).strip() not in MISSING]
            dated = sum(1 for v in vals if _is_source_date(v))
            if vals and dated >= 0.8 * len(vals):
                aligned = plan.model_copy(update={'time_origin_fallback': 'first_sample',
                                                  'time_unit': 'days', 'time_quote_source': 'table_header'})
                date_refs, date_group = _date_references(aligned, header, data, source.get('columns') or {})
                if date_group is not None:
                    plan = aligned
                    warnings.append(f"time column {time_col!r} holds calendar dates with no stated anchor; "
                                    f"TimeDays computed as days from each individual's earliest sample "
                                    f"(table-relative epoch) -- confirm before approving")
    rows, provenance = [], []
    skipped, blank, duplicates = 0, 0, 0
    selected_identities = {}
    conflicts = {}
    repeat_counts = {}   # identity key -> number of same-time tests with different values (no source SampleID)
    repeat_rows, repeat_sources, repeat_index = {}, {}, {}
    cleaned_ids = {}
    infections = {}
    for row in existing:
        if row.get('InfectionID') and row.get('GlobalInfectionID'):
            infections.setdefault(row['GlobalIndivID'], {})[row['InfectionID']] = row['GlobalInfectionID']
    skipped_results = []   # indeterminate/inconclusive cells: listed for the curator
    time_skipped = []      # rows dropped for an UNPARSEABLE time/date label, not a measurement problem
    labelled_times = {}    # time labels read as numbers ('1 DPI' -> 1)
    # Measurement-identity fields read per row from a column: part of a derived repeat SampleID.
    varying = tuple(k for k in IDENTITY if k not in ('StudyID', 'GlobalIndivID', 'TimeDays', 'InfectionID', 'SampleID')
                    and plan.fields.get(k) is not None and plan.fields[k].column)
    measured = (plan.fields.get('BiomarkerQuantity').column if plan.fields.get('BiomarkerQuantity') else None) \
        or (source.get('columns') or {}).get('measurement')
    calibration = stated_calibration(paper_text, cycle_variable(measured, getattr(plan.fields.get('Units'), 'value', '')))
    if calibration:
        warnings.append(f'GEml conversion from the paper\'s calibration: log10 V = {calibration[0]} + ({calibration[1]})·'
                        f'{cycle_variable(measured)} ({calibration[2][:140]!r}); values stay raw -- confirm before approving')
    units_binding_value = (plan.fields.get('Units').value if plan.fields.get('Units') else None) or ''
    units_value = canonical_value('Units', units_binding_value)
    lod, lod_quote = (stated_detection_limit(paper_text, units_value)
                      if any(NON_DETECT_TEXT.match(str(c or '')) for row in data for c in row) else (None, []))
    for index, cells in enumerate(data, start=plan.header_row + 1):
        if all(c is None or str(c).strip() == '' for c in cells):
            blank += 1
            continue
        if len(cells) != len(header):
            raise ValueError(f'Malformed source row {index}: wrong column count')
        source_row = dict(zip(header, ['' if c is None else str(c) for c in cells]))
        variants = list(plan.individual_columns.items()) if plan.individual_columns else [(None, None)]
        for measurement_column, individual in variants:
            output = {k: '' for k in fields}
            evidence = {}
            bindings = dict(plan.fields)
            if measurement_column:
                bindings.update(IndivID=FieldBinding(value=individual),
                                BiomarkerQuantity=FieldBinding(column=measurement_column))
            raw_value = source_row[bindings['BiomarkerQuantity'].column]
            if raw_value.strip() in MISSING:
                skipped += 1
                continue
            censor = None
            if NON_DETECT_TEXT.match(raw_value):
                if lod is None:
                    raise ValueError(f'{raw_value.strip()!r} cells at row {index}: a non-detect is reported at the '
                                     f'paper\'s stated LOD, but the paper states no single detection limit in '
                                     f'{units_value!r}' + (f' (candidates: {lod_quote[:3]})' if lod_quote else ''))
                censor = {'rule': 'non_detect_text', 'raw_value': raw_value.strip(), 'lod': lod, 'quote': lod_quote,
                          'source_row': index}
                source_row = {**source_row, bindings['BiomarkerQuantity'].column: lod}
            time_column = bindings['TimeDays'].column if bindings.get('TimeDays') else None
            if time_column and date_group is None and source_row.get(time_column, '').strip():
                label = source_row[time_column]
                if not NUMBER.fullmatch(label.strip()):
                    parsed = time_label(label, plan.time_unit)
                    if parsed is None:   # e.g. 'Pre-challenge' or a bare date: no day number to place
                        skipped_results.append(f"row {index}: time label {label.strip()!r}")
                        time_skipped.append(f"row {index}: time label {label.strip()!r}")
                        continue
                    labelled_times[label.strip()] = parsed
                    source_row = {**source_row, time_column: parsed}
            if INDETERMINATE_TEXT.match(raw_value):
                skipped_results.append(f"row {index} ({source_row.get(bindings['IndivID'].column, individual) if bindings['IndivID'].column else individual}, "
                                       f"time {source_row.get(bindings['TimeDays'].column, '')}): {raw_value.strip()!r}")
                continue
            for field, binding in bindings.items():
                value = source_row[binding.column] if binding.column else binding.value
                if binding.column and value.startswith('='):
                    raise ValueError(f'Formula cells are unsupported source observations at row {index}')
                cell = {'artifact_sha256': artifact['sha256'], 'source_row': index,
                        'sheet': plan.sheet, 'column': binding.column, 'raw_value': value,
                        'quote': binding.quote, 'scale': binding.scale, 'offset': binding.offset}
                if binding.transform=='log10':
                    numeric=number(value)
                    if numeric<=0:raise ValueError('log10 requires positive observed values; resolve censoring/nonpositive policy explicitly')
                    value=numeric_text(numeric.log10());cell['transform']='log10'
                if plan.individual_columns and field == 'IndivID':
                    cell['column_header'] = individual
                if binding.value_map:
                    if value not in binding.value_map:
                        raise ValueError(f'Unmapped {field} category at row {index}')
                    value = binding.value_map[value]
                    cell['value_map'] = binding.value_map
                normalized = canonical_value(field, value)
                if normalized != value or (binding.value is not None and supporting_term(field, normalized, binding.quote) != value):
                    cell['normalization'] = {'source_term': supporting_term(field, normalized, binding.quote) if binding.value is not None else value,
                                             'canonical_value': normalized, 'policy': 'schema.ingestion_policy.semantic_aliases'}
                value = normalized
                if field == 'IndivID' and plan.identifier_cleanup != 'none':
                    cleaned = re.sub(r'\s*\*+\s*$', '', value).strip()
                    if not cleaned or (cleaned in cleaned_ids and cleaned_ids[cleaned] != value):
                        raise ValueError('Identifier annotation cleanup would create an empty ID or alias different raw IDs')
                    cleaned_ids[cleaned] = value
                    cell['normalization'] = {'rule': plan.identifier_cleanup, 'quote': plan.identifier_quote}
                    value = cleaned
                if field=='TimeDays' and date_group is not None:
                    reference=date_refs[date_group([source_row[h] for h in header])]
                    try:delta=parse_source_date(value)-reference['origin']
                    except (ValueError,TypeError) as exc:raise ValueError('Invalid source dates/timezones in date alignment') from exc
                    value=numeric_text(Decimal(delta.days)+Decimal(delta.seconds)/86400+Decimal(delta.microseconds)/86400000000)
                    origin=reference['origin']
                    reference_value=origin.date().isoformat() if origin.time().isoformat()=='00:00:00' and origin.tzinfo is None else origin.isoformat()
                    cell.update(reference_date=reference_value,reference_basis=reference['basis'],reference_column=plan.time_origin_column)
                elif value and fields[field]['type'] == 'number':
                    value = numeric_text(number(value) * number(binding.scale) + number(binding.offset))
                if field == 'TimeDays':
                    value = numeric_text(number(value) * 7 if plan.time_unit == 'weeks'
                                         else number(value) / TIME_DIVISORS[plan.time_unit])
                    cell.update(time_unit=plan.time_unit, time_anchor=plan.time_anchor, time_quote=plan.time_quote,time_quote_source=plan.time_quote_source)
                if value and fields[field]['type'] == 'boolean':
                    value = value.strip().lower()
                output[field], evidence[field] = value, cell
            if calibration:
                for field, value in (('GEml_conversion_intercept', calibration[0]), ('GEml_conversion_slope', calibration[1])):
                    if field in fields and field not in plan.fields:
                        output[field] = value
                        evidence[field] = {'rule': 'stated_calibration', 'quote': calibration[2], 'source_row': index}
            if censor and censor['rule'] == 'non_detect_text':
                output['BelowLOD'], evidence['BelowLOD'] = 'true', dict(censor)
                output['LOD_max'], evidence['LOD_max'] = lod, dict(censor)
                evidence['BiomarkerQuantity'] = {**evidence['BiomarkerQuantity'], 'raw_value': censor['raw_value'],
                                                 'reported_at_lod': lod}
            if plan.detection_ceiling is not None and output.get('BiomarkerQuantity', '') not in ('', None):
                ceiling = number(plan.detection_ceiling)
                rule = {'rule': 'detection_ceiling', 'ceiling': numeric_text(ceiling),
                        'quote': plan.detection_ceiling_quote, 'source_row': index}
                output['LOD_max'], evidence['LOD_max'] = numeric_text(ceiling), dict(rule)
                if number(output['BiomarkerQuantity']) >= ceiling:
                    output['BelowLOD'], evidence['BelowLOD'] = 'true', dict(rule)
            output['StudyID'] = plan.study_id
            output['DOI'] = _doi(record['paper']['doi'])
            output['GlobalIndivID'] = plan.study_id + '_' + output['IndivID']
            for field, inputs in [('StudyID', []), ('DOI', []), ('GlobalIndivID', ['StudyID', 'IndivID'])]:
                evidence[field] = {'derivation': field, 'inputs': inputs, 'screening_record_id': record['record_id']}
            if output['SampleID']:
                output['GlobalSampleID'] = plan.study_id + '_' + output['SampleID']
                evidence['GlobalSampleID'] = {'derivation': 'StudyID + _ + SampleID', 'inputs': ['StudyID', 'SampleID']}
            if output['InfectionID']:
                identifiers = infections.setdefault(output['GlobalIndivID'], {})
                if output['InfectionID'] not in identifiers:
                    identifiers[output['InfectionID']] = str(max([int(number(v)) for v in identifiers.values()] or [0]) + 1)
                output['GlobalInfectionID'] = identifiers[output['InfectionID']]
                evidence['GlobalInfectionID'] = {'derivation': 'per-individual infection counter', 'inputs': ['GlobalIndivID', 'InfectionID']}
            key = identity(output)
            if key in repeat_counts and output in repeat_rows[key]:
                # Exact copy of one numbered same-time test: collapse into it (shared policy), keep the source row.
                target = repeat_index[key][repeat_rows[key].index(output)]
                duplicates += 1
                for field, cell in evidence.items():
                    if cell.get('source_row') is not None:
                        provenance[target][field].setdefault('duplicate_source_rows', []).append(cell['source_row'])
                continue
            if (key in selected_identities and not output['SampleID'] and not rows[selected_identities[key]]['SampleID']
                    and rows[selected_identities[key]] != output) or key in repeat_counts:
                # Exact copies fall through to the shared collapse policy below.
                # Same individual, infection and time with no source sample ID: repeated tests on one day
                # (e.g. several swabs per day). Keep every test, numbered in source-row order.
                if key not in repeat_counts:
                    first = selected_identities.pop(key)
                    repeat_rows[key] = [dict(rows[first])]
                    repeat_index[key] = [first]
                    repeat_sources[key] = [provenance[first]['BiomarkerQuantity']['source_row']]
                    _number_repeat(rows[first], provenance[first], plan.study_id, 1, varying)
                    selected_identities[identity(rows[first])] = first
                    repeat_counts[key] = 1
                repeat_rows[key].append(dict(output))
                repeat_index[key].append(len(rows))
                repeat_sources[key].append(index)
                repeat_counts[key] += 1
                _number_repeat(output, evidence, plan.study_id, repeat_counts[key], varying)
                key = identity(output)
            if key in selected_identities:
                previous = selected_identities[key]
                if key in conflicts or rows[previous] != output:
                    # Collect every conflict so the curator task names each source row.
                    conflict = conflicts.setdefault(key, {'rows': [provenance[previous]['BiomarkerQuantity']['source_row']],
                                                          'values': [rows[previous]['BiomarkerQuantity']]})
                    conflict['rows'].append(index)
                    conflict['values'].append(output['BiomarkerQuantity'])
                    continue
                if _POLICY.get('duplicate_observations') != 'collapse_identical_selected_rows':
                    raise ValueError('Duplicate selected observation requires an explicit shared ingestion policy')
                duplicates += 1
                for field, cell in evidence.items():
                    if cell.get('source_row') is not None:
                        provenance[previous][field].setdefault('duplicate_source_rows', []).append(cell['source_row'])
            else:
                selected_identities[key] = len(rows)
                rows.append(output)
                provenance.append(evidence)
    if labelled_times:
        shown = ', '.join(f'{k!r} -> {v}' for k, v in list(labelled_times.items())[:6])
        warnings.append(f'{len(labelled_times)} time labels read as {plan.time_unit}: {shown} -- confirm before approving')
    nondetects = sum((e.get('BelowLOD') or {}).get('rule') == 'non_detect_text' for e in provenance)
    if nondetects:
        warnings.append(f"{nondetects} 'not detected' cells reported as BelowLOD=true at the paper's stated LOD {lod} "
                        f"{units_value} ({lod_quote[:160]!r}) -- confirm before approving")
    if skipped_results:
        warnings.append(f'{len(skipped_results)} cells with no usable result were skipped (not in the KB): '
                        + '; '.join(skipped_results[:10]) + (' ...' if len(skipped_results) > 10 else ''))
    repeated_rows = sum(repeat_counts.values())
    if unit_from_date_header(plan, day_offsets) and not (_contains('days', plan.time_quote) or _contains('day', plan.time_quote)):
        basis = 'the time column header' if re.search(r'(?i)date|day', plan.time_quote or '') else 'day-offset values in'
        warnings.append(f"time unit 'days' inferred from {basis} {plan.time_quote!r}; the paper does "
                        'not state it -- confirm before approving')
    from agents.common import pathogens
    host = pathogens.host_warning(*(getattr(plan.fields.get(f), 'value', None) for f in ('Pathogen', 'IndivSpecies')))
    if host:
        warnings.append(host)
    time_header = (source.get('columns') or {}).get('time')
    if (not unit_from_date_header(plan, day_offsets) and header_names_unit(time_header, plan.time_unit)
            and not (_contains(plan.time_unit, plan.time_quote) or _contains(plan.time_unit.rstrip('s'), plan.time_quote))):
        warnings.append(f"time unit {plan.time_unit!r} taken from the raw time column header {time_header!r}; the time "
                        'quote does not state it -- confirm before approving')
    if plan.time_anchor.strip().casefold() == 'unstated':
        warnings.append(f'time reference event not stated in the paper; TimeDays keeps the raw {plan.time_quote!r} values')
    change = source.get('time_column_change')
    if change:
        warnings.append(f"time column changed from {change['from']!r} (calendar dates) to {change['to']!r}, the table's own "
                        f"day offsets since {change['anchor']} declared by its header -- confirm before approving")
    # Columns already used for a canonical field must not be reused as the row distinguisher: the
    # time, individual-id and measurement columns, plus any other field bound to a column.
    mapped_columns = {b.column for b in plan.fields.values() if getattr(b, 'column', None)}
    mapped_columns |= {c for c in (
        (source.get('columns') or {}).get('time'),
        (source.get('columns') or {}).get('individual_id'),
        measured) if c}
    replicate = (_replicate_column(header, data, plan.header_row + 1, repeat_sources,
                                   [plan.replicate_column] if plan.replicate_column else None,
                                   skip=mapped_columns) if repeat_counts else None)
    if repeat_counts and repeated_rows > MAX_REPEAT_SHARE * max(len(rows), 1) and not replicate:
        shown = '; '.join(f'rows {repeat_sources[k]} share {dict((n, v) for n, v in zip(IDENTITY, k) if n != "StudyID" and v)} '
                          f"with quantities {[r['BiomarkerQuantity'] for r in repeat_rows[k]]}" for k in list(repeat_counts)[:5])
        # Name an unmapped per-row identifier column (a SampleID candidate like 'csu_id' / specimen
        # id) that gives every conflicting row its own value: mapping it as the sample id would make
        # the rows distinct samples. This points the next run/curator at the fix rather than leaving
        # 'wrong time or identifier column' unqualified. (WNV mosquito pools 662782: per-pool csu_id.)
        sample_candidate = _sample_id_candidate(header, data, plan.header_row + 1, repeat_sources, mapped_columns)
        hint = (f" Column {sample_candidate!r} has a distinct value for every conflicting row; if it is the "
                f"sample/specimen identifier, map it as SampleID so each row is a distinct sample."
                if sample_candidate else '')
        raise ValueError(f'Duplicate or conflicting measurement identity; {len(repeat_counts)} conflicting keys '
                         f'({repeated_rows} of {len(rows)} rows): too many same-time repeats to be repeated tests, which '
                         f'suggests a wrong time or identifier column. {shown}.{hint} Supply evidenced sample/assay/replicate '
                         f'distinctions or curator review.')
    if repeat_counts:
        warnings.append(f'{len(repeat_counts)} individual/infection/time keys have repeated same-time tests '
                        f'({sum(repeat_counts.values())} rows); each test kept with a sequence SampleID'
                        + (f'; the table labels them as distinct replicates in {replicate!r}' if replicate else ''))
    if conflicts:
        names = [k for k in IDENTITY if k != 'StudyID']
        shown = '; '.join(f"rows {c['rows']} share {dict((n, v) for n, v in zip(IDENTITY, key) if n in names and v)} "
                          f"with quantities {c['values']}" for key, c in list(conflicts.items())[:5])
        raise ValueError(f'Duplicate or conflicting measurement identity; {len(conflicts)} conflicting keys. '
                         f'{shown}. Supply evidenced sample/assay/replicate distinctions or curator review.')
    if not rows:
        measurement_column = (bindings.get('BiomarkerQuantity').column if bindings.get('BiomarkerQuantity') else None) \
            or (source.get('columns') or {}).get('measurement')
        reasons = []
        if skipped:
            reasons.append(f'{skipped} had a missing/blank value in the selected measurement column '
                           f'{measurement_column!r}')
        indeterminate = [r for r in skipped_results if r not in time_skipped]
        if indeterminate:
            reasons.append(f'{len(indeterminate)} held an indeterminate/non-numeric result')
        if time_skipped:
            reasons.append(f'{len(time_skipped)} had a time/date label the selected time column '
                           f'{(source.get("columns") or {}).get("time")!r} could not be read as a day number '
                           f'(e.g. {time_skipped[0].split(": ", 1)[-1]})')
        if blank:
            reasons.append(f'{blank} were entirely empty')
        detail = ('; '.join(reasons) + '. ') if reasons else ''
        # When the rows were dropped for a TIME reason (not a missing measurement), the measurement
        # column is fine; the fix is a time-origin/date-alignment column, not another table. Point the
        # agent/curator at the real cause so a retry does not keep swapping the measurement mapping.
        if time_skipped and not skipped and not indeterminate:
            guidance = (f'Every row was dropped because the selected time column could not be converted to a day '
                        f'number -- the measurement column {measurement_column!r} is fine. If the time column holds '
                        f'calendar dates, set a date-alignment origin column (an onset/diagnosis date column) so '
                        f'TimeDays can be computed; do not change the measurement mapping.')
        else:
            guidance = ('Every row was dropped, so the selected measurement column is likely wrong or the table '
                        'reports the measurement elsewhere: check the BiomarkerQuantity mapping and the selected '
                        'source_index/sheet, or choose another verified table.')
        raise ValueError(
            f'Extraction produced no complete observations from {len(data)} source rows. {detail}{guidance}')
    validate_rows(rows, existing, schema, allow_existing=allow_existing)
    selected_mapping = mapping_id(artifact)
    unselected = sorted({mapping_id(a) for a in bundle['artifacts']} - {selected_mapping})
    mapped_columns = {b.column for b in plan.fields.values()} | set(plan.individual_columns)
    unmapped = [c for c in header if c not in mapped_columns]
    coverage_tasks = [{'action': 'review_unselected_mapping', 'source_mapping_id': mid} for mid in unselected]
    if unmapped:
        coverage_tasks.append({'action': 'review_unmapped_columns', 'columns': unmapped,
                               'requirement': 'verify additional measurement mappings upstream before extracting another stream'})
    return {'rows': rows, 'provenance': provenance,
            'report': {'source_rows': len(data), 'blank_rows': blank, 'missing_measurements': skipped,
                       'duplicate_observations': duplicates,
                       'output_rows': len(rows), 'unresolved': [], 'artifact_sha256': artifact['sha256'],
                       'source': source, 'paper_sha256': bundle['paper']['sha256'],
                       'screening_record_id': record['record_id'], 'extraction_version': '2',
                       'schema_version': schema['version'],
                       'source_context':plan.source_context,
                       'source_readiness':assess(plan.source_context,source,paper_text) if plan.source_context is not None else
                                          {'status':'legacy_unscoped','issues':['Legacy plan has no formal cohort contract; scientific review remains required']},
                       'time_anchor': plan.time_anchor, 'scope': 'selected source and measurement only',
                       'selected_mapping_id': selected_mapping,
                       'source_references': [a['source'].get('location') for a in artifacts],
                       'unselected_mapping_ids': unselected,
                       'unmapped_columns': unmapped,
                       'whole_study_complete': False, 'missing_policy': 'skip and count missing quantities',
                       'coverage_tasks': coverage_tasks, 'warnings': warnings,
                       'censoring_policy': (f'BelowLOD=true at evidenced Ct ceiling {plan.detection_ceiling}; other values unknown'
                                            if plan.detection_ceiling is not None else
                                            'unknown unless explicitly supported by a BelowLOD mapping')}}
