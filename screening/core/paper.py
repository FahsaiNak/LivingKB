"""Load a processed paper (markdown) and split it into sections."""
import json
import hashlib
import re
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_paper(paper_id, fixtures=FIXTURES, verify=False):
    meta = json.loads((fixtures / "papers.json").read_text())[paper_id]
    path = (fixtures / meta["file"]).resolve()
    if verify:
        if not path.is_relative_to(Path(fixtures).resolve()):
            raise ValueError('paper path outside inbox')
        import jsonschema
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/paper_meta.schema.json').read_text())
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


def list_paper_ids(fixtures=FIXTURES):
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
