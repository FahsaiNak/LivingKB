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

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas"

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


def fidelity(markdown, reference_text):
    """Share of the reference's sentences found verbatim (after normalization) in markdown.

    The reference is independent text for the same paper, normally the abstract
    from Europe PMC metadata. Returns None when there is nothing to compare.
    """
    refs = sentences(reference_text)
    if not refs:
        return None
    md = _words(markdown)
    found = sum(_words(s) in md for s in refs)
    return round(found / len(refs), 3)


def check_markdown(md, n_figures=0, reference_text=None, min_fidelity=0.9):
    issues = []
    lines = md.splitlines()
    if not lines or not lines[0].startswith("# ") or len(lines[0]) < 4:
        issues.append(Issue("R1", "error", "first line must be '# Title'"))
    headings = [l[3:].strip() for l in lines if l.startswith("## ")]
    if len(headings) < 2:
        issues.append(Issue("R1", "error", f"only {len(headings)} '## ' section headings"))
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
    fid = fidelity(md, reference_text) if reference_text else None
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
