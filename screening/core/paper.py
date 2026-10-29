"""Load a processed paper (markdown) and split it into sections."""
import json
import re
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_paper(paper_id, fixtures=FIXTURES):
    meta = json.loads((fixtures / "papers.json").read_text())[paper_id]
    text = (fixtures / meta["file"]).read_text()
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
                         "–": "-", "—": "-", " ": " "})


def normalize(s):
    s = s.translate(_QUOTES).replace("**", "").casefold()
    return re.sub(r"\s+", " ", s).strip()


def quote_in_paper(quote, paper):
    """Verbatim check after whitespace/quote normalization (case-insensitive)."""
    q = normalize(quote).rstrip(".")
    return len(q) >= 12 and q in normalize(paper["text"])
