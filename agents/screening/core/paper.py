"""Load a processed paper (markdown) and split it into sections."""
import json
import hashlib
import os
import re
from pathlib import Path

# Offline paper set used when no inbox is given. Real runs always pass the inbox;
# only the tests set this (to tests/fixtures).
FIXTURES = None


def offline_fixtures():
    if FIXTURES is None:
        raise ValueError("no paper inbox given and no offline fixtures configured")
    return Path(FIXTURES)


def load_paper(paper_id, fixtures=None, verify=False):
    fixtures = Path(fixtures) if fixtures is not None else offline_fixtures()
    meta = json.loads((fixtures / "papers.json").read_text())[paper_id]
    path = (fixtures / meta["file"]).resolve()
    if verify:
        if not path.is_relative_to(Path(fixtures).resolve()):
            raise ValueError('paper path outside inbox')
        import jsonschema
        schema = json.loads((Path(__file__).resolve().parents[2] / 'schemas/paper_meta.schema.json').read_text())
        try:
            jsonschema.validate(meta, schema)
        except jsonschema.ValidationError as exc:
            raise ValueError('invalid paper metadata: ' + exc.message) from exc
        if meta['paper_id'] != paper_id:
            raise ValueError('paper ID does not match index key')
        body = path.read_bytes()
        if meta.get('content_hash') != 'sha256:' + hashlib.sha256(body).hexdigest():
            raise ValueError('paper content hash mismatch')
        # Human decisions and demo annotations are not inputs to real screening.
        allowed = set(schema['properties']) | {'file', 'meta', 'retrieval'}
        meta = {k:v for k,v in meta.items() if k in allowed}
        text = body.decode('utf-8')
    else:
        text = path.read_text()
    return {"id": paper_id, "meta": meta, "text": text, "sections": split_sections(text)}


def list_paper_ids(fixtures=None):
    fixtures = Path(fixtures) if fixtures is not None else offline_fixtures()
    return list(json.loads((fixtures / "papers.json").read_text()).keys())


def split_sections(text):
    sections, name, buf = {}, "Title", []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*)", line)
        if m:
            sections[name] = "\n".join(buf).strip()
            name, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    sections[name] = "\n".join(buf).strip()
    return {k: v for k, v in sections.items() if v}


_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", "‐": "-", "‑": "-", " ": " "})


def normalize(s):
    s = s.translate(_QUOTES).replace("**", "").casefold()
    return re.sub(r"\s+", " ", s).strip()


def quote_in_paper(quote, paper):
    """Verbatim check after whitespace/quote normalization (case-insensitive)."""
    q = normalize(quote).rstrip(".")
    return len(q) >= 12 and q in normalize(paper["text"])


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")


def _sentences(text):
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:#{1,6}\s+|[-*>]\s+|\d+\.\s+)", "", line).strip()
        if line:
            yield from (x.strip() for x in _SENTENCE_END.split(line) if x.strip())


def snap_quote(quote, paper, min_prefix=40, min_ratio=0.8):
    """The paper's own sentence that a paraphrased or spliced quote was taken from, or None.

    Models often copy the start of a sentence and then reword or join the rest (e.g. Ferguson 2006
    "...simulation6 to evaluate the potential impact" for "...simulation6 to examine intervention
    options"). Returning the real sentence means the verifier and Critic judge the paper's words,
    never the paraphrase. Requires a long shared opening or a near-identical sentence."""
    import difflib
    def key(text):  # PDF text breaks and drops hyphens ("single- center", "singlecenter")
        return re.sub(r"\s*-\s*", "", normalize(text)).rstrip(".")
    q = key(quote)
    if len(q) < 20:
        return None
    best, best_score = None, 0.0
    for raw in _sentences(paper["text"]):
        s = key(raw)
        prefix = len(os.path.commonprefix([q, s]))
        score = prefix / len(q) + 1.0 if prefix >= min(min_prefix, len(q)) and prefix >= 0.25 * len(q) else 0.0
        if not score:
            matcher = difflib.SequenceMatcher(None, q, s, autojunk=False)
            if matcher.real_quick_ratio() >= min_ratio and matcher.quick_ratio() >= min_ratio:
                score = matcher.ratio() if matcher.ratio() >= min_ratio else 0.0
        if score > best_score and quote_in_paper(raw, paper):
            best, best_score = raw.replace("**", ""), score
    return best
