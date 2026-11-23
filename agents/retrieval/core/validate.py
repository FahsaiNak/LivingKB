"""Deterministic checks on a converted paper before it is handed to screening.

`check_paper` returns a list of Issues. Errors block the hand-off (the agent
should try another route); warnings travel with the paper in meta.json so the
screener and the curator can see them.

The fidelity check uses the same text normalization as the screener's
quote check (screening/core/paper.py), so "fidelity" here predicts whether
the screener will be able to verify quotes from this markdown.
"""
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import jsonschema

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"  # agents/schemas: shared handoff contracts

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", "‐": "-", "‑": "-", " ": " "})


def normalize(s):
    """Same as screening/core/paper.py: quotes, dashes, bold markers, case, whitespace."""
    s = s.translate(_QUOTES).replace("**", "").casefold()
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class Issue:
    code: str        # which contract rule: R1..R5, SCHEMA, FIDELITY
    severity: str    # "error" or "warning"
    message: str

    def as_dict(self):
        return asdict(self)


def sentences(text, min_len=40):
    text = re.sub(r"\b(Introduction|Background|Methods|Results|Conclusions?|Findings|"
                  r"Interpretation|Objectives?|Funding|Aims?)\b(?=\s+[A-Z])", ".", text or "")  # structured-abstract labels
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", re.sub(r"\s+", " ", text))
    return [p.strip() for p in parts if len(p.strip()) >= min_len]


def _words(s):
    """Letters, digits and hyphens only, without spaces. The reference abstract comes from
    metadata, where spacing, punctuation, section labels and citation marks are formatted
    differently from the paper, so these are ignored. Text damaged by conversion still fails:
    a hyphenated line break ("par- ticipants") or merged columns do not match."""
    return re.sub(r"[^a-z0-9-]", "", normalize(s))


NEAR_MATCH = 0.9


def _near_match(sentence, md, taken=()):
    """Similarity of the sentence to the stretch of md it aligns with (characters in order).

    The metadata abstract can be worded slightly differently from the printed one
    ('approximately 6 h' vs '6 h', '>or=120' vs '120'); such sentences still score high.
    Conversion damage still fails: a hyphen the conversion inserted inside the text
    ('par- ticipants') scores 0, as does text already matched exactly by another sentence
    (taken spans), so a dropped sentence cannot borrow its neighbour.
    """
    import difflib
    anchor = difflib.SequenceMatcher(None, md, sentence, autojunk=False).find_longest_match(
        0, len(md), 0, len(sentence))
    if anchor.size < 12:
        return 0.0
    start = max(0, anchor.a - anchor.b - len(sentence) // 5)
    window = md[start:anchor.a - anchor.b + len(sentence) + len(sentence) // 5]
    blocks = [b for b in difflib.SequenceMatcher(None, sentence, window, autojunk=False).get_matching_blocks() if b.size]
    if not blocks:
        return 0.0
    lo, hi = start + blocks[0].b, start + blocks[-1].b + blocks[-1].size
    if any(a < hi and lo < b for a, b in taken):
        return 0.0
    inserted = ''.join(window[x.b + x.size:y.b] for x, y in zip(blocks, blocks[1:]))
    if '~' in inserted:          # line-break hyphenation damage inside the sentence
        return 0.0
    matched = sum(b.size for b in blocks)
    return 2 * matched / (len(sentence) + hi - lo)   # extra text inside the stretch counts against it


def fidelity_detail(markdown, reference_text):
    """(exact, near, total): reference sentences found verbatim, found as near matches, compared."""
    refs = [_words(s) for s in sentences(reference_text)]
    md = _words(markdown)
    taken = [(i, i + len(w)) for w in refs if (i := md.find(w)) >= 0]
    exact = len(taken)
    # Line-break hyphenation damage ('par- ticipants') is marked '~' so near matching can tell it
    # from real hyphens ('non-statistically', 'RT-PCR'), which print and metadata often differ on.
    marked = re.sub(r"[^a-z0-9~-]", "", normalize(re.sub(r"(?<=[A-Za-z])- +(?=[a-z])", "~", markdown)))
    near = sum(1 for w in refs if w not in md and _near_match(w, marked, taken) >= NEAR_MATCH)
    return exact, near, len(refs)


def fidelity(markdown, reference_text):
    """Share of the reference's sentences that survive in markdown, verbatim or as near matches.

    The reference is independent text for the same paper, normally the abstract
    from Europe PMC metadata. Returns None when there is nothing to compare.
    """
    exact, near, total = fidelity_detail(markdown, reference_text)
    return round((exact + near) / total, 3) if total else None


def check_markdown(md, n_figures=0, reference_text=None, min_fidelity=0.9):
    issues = []
    lines = md.splitlines()
    if not lines or not lines[0].startswith("# ") or len(lines[0]) < 4:
        issues.append(Issue("R1", "error", "first line must be '# Title'"))
    headings = [l[3:].strip() for l in lines if l.startswith("## ")]
    if len(headings) < 2:
        # Short formats (reports, perspectives, old journals, book chapters) have no standard
        # section names; the converter's other headings then stand in, apart from title repeats.
        title = normalize(lines[0][2:]) if lines and lines[0].startswith("# ") else ""
        other = [l.lstrip("#").strip() for l in lines[1:] if re.match(r"#{3,6} ", l)]
        other = [h for h in other if normalize(h).rstrip(".") != title.rstrip(".")]
        if len(headings) + len(other) < 2:
            issues.append(Issue("R1", "error", f"only {len(headings)} '## ' section headings"))
        else:
            issues.append(Issue("R1_UNSTRUCTURED", "warning",
                                f"{len(headings)} standard '## ' sections; accepted with "
                                f"{len(other)} other headings (short-format paper?)"))
    if len(md) < 2000:
        issues.append(Issue("R1", "error", f"text is only {len(md)} characters; probably not full text"))
    if not any("availab" in h.lower() for h in headings):
        issues.append(Issue("R2", "warning", "no '## ...availability...' section; the paper may "
                                             "not have one, or conversion missed it"))
    n_caps = len(re.findall(
        r"^\*\*(?:(?:Extended Data|Supplementary) |Appendix(?: \d+)?[\s—–-]+)?"
        r"(?:Figure|Fig\.?|Table)\b[^*]*\*\*", md, flags=re.M | re.I))
    if n_caps < n_figures:
        issues.append(Issue("R3", "error", f"source has {n_figures} figures/tables but only {n_caps} captions survived"))
    if re.search(r"\[[^\]]+\]\(https?://", md):
        issues.append(Issue("R4", "error", "markdown links found; URLs should be plain text"))
    broken = len(re.findall(r"\b[a-z]{2,}- [a-z]{2,}\b", md))
    if broken > 20:
        issues.append(Issue("R5", "warning", f"{broken} possible broken hyphenations ('cop- ies')"))
    exact, near, total = fidelity_detail(md, reference_text) if reference_text else (0, 0, 0)
    fid = round((exact + near) / total, 3) if total else None
    if near and fid >= min_fidelity:
        issues.append(Issue("FIDELITY_APPROXIMATE", "warning",
                            f"{near} of {total} abstract sentences match only approximately "
                            "(reference abstract worded differently, or minor conversion damage)"))
    if fid is not None and fid < min_fidelity:
        issues.append(Issue("FIDELITY", "error",
                            f"only {fid:.0%} of abstract sentences survive verbatim; the "
                            "screener will reject quotes from damaged text"))
    if fid is None:
        issues.append(Issue("FIDELITY_UNVERIFIED", "warning", "no usable independent abstract; fidelity unverified"))
    return issues, fid


def check_meta(meta):
    schema = json.loads((SCHEMA_DIR / "paper_meta.schema.json").read_text())
    try:
        jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(meta)
        return []
    except jsonschema.ValidationError as e:
        return [Issue("SCHEMA", "error", f"meta.json: {e.message}")]


def has_errors(issues):
    return any(i.severity == "error" for i in issues)
