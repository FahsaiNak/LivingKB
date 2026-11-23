"""Turn a fetched paper (JATS XML or PDF) into the markdown the screener expects.

The screening contract asks for:
  1. '# Title' on the first line, then '## Section' headings
  2. the data-availability statement as its own '##' section with "availability" in the heading
  3. figure and table captions kept as text ('**Figure 2.** ...')
  4. URLs as plain text, not hidden behind link text
  5. text copied verbatim (no summarizing, no reflowed sentences)

JATS XML (the structured full text that PMC, Europe PMC and bioRxiv publish) is
converted deterministically and is the preferred route. PDFs are a fallback:
pymupdf4llm extracts the text, then `tidy_pdf_markdown` repairs what it can.
"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

XLINK = "{http://www.w3.org/1999/xlink}href"
SKIP_INLINE = {"fig", "table-wrap", "supplementary-material", "fig-group", "table-wrap-group"}


@dataclass
class Converted:
    markdown: str
    title: str
    route: str                                   # "jats" or "pdf"
    n_figures: int = 0                           # figures/tables seen in the source
    supplements: list = field(default_factory=list)  # supplementary file hrefs
    reference_dois: list = field(default_factory=list)
    source_url: str = ""                         # the URL actually used (PDF route)
    source_version: str = ""                     # explicit author-manuscript provenance
    source_doi: str = ""


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _ws(s):
    return re.sub(r"\s+", " ", s).strip()


def text_of(el, skip=SKIP_INLINE, sep=""):
    """Visible text of `el`, skipping nested figures/tables, with links as plain URLs."""
    parts = []

    def walk(e):
        tag = _local(e.tag)
        if tag in skip:
            return
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                parts.append(c.tail)
        if tag in ("ext-link", "uri"):
            href = e.get(XLINK) or ""
            shown = "".join(e.itertext())
            if href.startswith("http") and href not in shown:
                parts.append(f" ({href})")
        if sep:
            parts.append(sep)

    walk(el)
    return _ws("".join(parts))


def _title(el):
    t = el.find("title")
    return text_of(t) if t is not None else ""


def _is_availability(el):
    kind = (el.get("sec-type") or el.get("notes-type") or "").lower()
    return "availab" in kind or "availab" in _title(el).lower()


def _caption(el):
    """'**Figure 1.** caption' for a <fig> or <table-wrap>, plus a simple table if present."""
    label = text_of(el.find("label")) if el.find("label") is not None else ""
    cap = el.find("caption")
    cap_text = text_of(cap, sep=" ") if cap is not None else ""
    if not label:
        label = "Table" if _local(el.tag) == "table-wrap" else "Figure"
    lines = [f"**{label.rstrip('.')}.** {cap_text}".rstrip()]
    table = el.find(".//table")
    if table is not None:
        rows = [[text_of(c) for c in tr if _local(c.tag) in ("td", "th")]
                for tr in table.iter() if _local(tr.tag) == "tr"]
        rows = [r for r in rows if r]
        if rows:
            width = max(len(r) for r in rows)
            rows = [r + [""] * (width - len(r)) for r in rows]
            lines.append("")
            lines.append("| " + " | ".join(rows[0]) + " |")
            lines.append("|" + "---|" * width)
            lines += ["| " + " | ".join(c.replace("|", "/") for c in r) + " |" for r in rows[1:]]
    for foot in el.iter():
        if _local(foot.tag) == "table-wrap-foot":
            lines.append("")
            lines.append(text_of(foot, sep=" "))
    return "\n".join(lines)


class _JatsWriter:
    def __init__(self):
        self.out = []            # markdown blocks
        self.availability = []   # availability sections, emitted as their own '##' at the end
        self.n_figures = 0
        self.supplements = []
        self.emitted_floats = set()

    def block(self, s):
        if s:
            self.out.append(s)

    def floats(self, el):
        """Figures, tables and supplements nested anywhere under `el` (not inside another float)."""
        for c in el:
            tag = _local(c.tag)
            if tag in ("fig", "table-wrap", "supplementary-material"):
                if c in self.emitted_floats:
                    continue
                self.emitted_floats.add(c)
            if tag in ("fig", "table-wrap"):
                self.n_figures += 1
                self.block(_caption(c))
            elif tag == "supplementary-material":
                href = c.get(XLINK) or next((m.get(XLINK) for m in c.iter()
                                             if _local(m.tag) == "media" and m.get(XLINK)), None)
                if href:
                    self.supplements.append(href)
                cap = text_of(c, skip=set(), sep=" ")
                self.block(f"**Supplementary material.** {cap}" + (f" (file: {href})" if href else ""))
            elif tag in ("p", "sec", "fig-group", "table-wrap-group", "list", "list-item", "boxed-text"):
                self.floats(c)

    def section(self, sec, level):
        if (sec.get("sec-type") or "") in ("ref-list", "history", "kwd-group"):
            return  # references are rendered once at the end; the rest is metadata
        if _is_availability(sec):
            self.availability.append(sec)
            return
        title = _title(sec)
        if title:
            self.block("#" * min(level, 4) + " " + title)
        self.content(sec, level)

    def content(self, el, level):
        for c in el:
            tag = _local(c.tag)
            if tag == "sec":
                self.section(c, level + 1)
            elif tag == "p":
                self.block(text_of(c))
                self.floats(c)
            elif tag in ("list",):
                for item in c.iter():
                    if _local(item.tag) == "list-item":
                        self.block("- " + text_of(item))
            elif tag in ("fig", "table-wrap", "supplementary-material", "fig-group",
                         "table-wrap-group"):
                self.floats(_wrap(c))
            elif tag in ("disp-quote", "boxed-text", "statement"):
                self.content(c, level)


def _wrap(el):
    holder = ET.Element("holder")
    holder.append(el)
    return holder


def jats_to_markdown(xml_bytes):
    root = ET.fromstring(xml_bytes)
    if _local(root.tag) == "pmc-articleset":  # NCBI efetch wraps the article
        root = next(c for c in root if _local(c.tag) == "article")
    meta = root.find(".//article-meta")
    title_el = meta.find(".//article-title") if meta is not None else None
    title = text_of(title_el) if title_el is not None else "Untitled"

    w = _JatsWriter()
    w.block(f"# {title}")

    abstracts = [a for a in (meta.findall("abstract") if meta is not None else [])
                 if a.get("abstract-type") in (None, "", "abstract", "summary", "structured")]
    if abstracts:
        w.block("## Abstract")
        for a in abstracts:
            for c in a:
                if _local(c.tag) == "sec":
                    label = f"**{_title(c)}.** " if _title(c) else ""
                    w.block(label + " ".join(text_of(p) for p in c.findall("p")))
                elif _local(c.tag) == "p":
                    w.block(text_of(c))
            w.floats(a)

    body = root.find("body")
    if body is not None:
        first = next((c for c in body if _local(c.tag) in ("p", "sec")), None)
        if first is not None and _local(first.tag) == "p":
            w.block("## Main text")  # text before the first heading (e.g. Nature letters)
        w.content(body, 1)

    back = root.find("back")
    refs = [r for r in root.iter() if _local(r.tag) == "ref"]  # Europe PMC puts back matter in <body>
    if back is not None:
        for c in back.iter():
            tag = _local(c.tag)
            if tag in ("sec", "notes") and _is_availability(c) and c not in w.availability:
                w.availability.append(c)
            elif tag == "fn" and re.match(r"(data|code)\b[\w\s,]{0,30}availab", text_of(c), re.I):
                w.availability.append(c)
        for c in back:
            tag = _local(c.tag)
            if tag == "ack":
                w.block("## Acknowledgements")
                w.content(c, 2)
            elif tag == "sec" and not _is_availability(c):
                w.section(c, 2)
            elif tag in ("app-group",):
                for app in c:
                    w.section(app, 2)
            elif tag == "fig" or tag == "table-wrap" or tag == "supplementary-material":
                w.floats(_wrap(c))

    # Supplements listed in article-meta (bioRxiv puts them there).
    if meta is not None:
        for s in meta.iter():
            if _local(s.tag) == "supplementary-material":
                w.floats(_wrap(s))

    # JATS also permits detached floats and figures inside appendix wrappers.
    # Preserve any not reached by the section traversal, once per source element.
    for node in root.iter():
        if _local(node.tag) in ("fig", "table-wrap", "supplementary-material"):
            w.floats(_wrap(node))

    if meta is not None:
        for custom in meta.findall(".//custom-meta"):
            name = custom.find("meta-name")
            value = custom.find("meta-value")
            if name is not None and value is not None and "availab" in text_of(name).lower():
                section = ET.Element("sec")
                ET.SubElement(section, "title").text = text_of(name)
                ET.SubElement(section, "p").text = text_of(value)
                w.availability.append(section)

    seen = set()
    for sec in w.availability:
        paras = [p for p in sec.iter() if _local(p.tag) == "p"]
        body_text = " ".join(text_of(p) for p in paras) or text_of(sec)
        if any(body_text in s or s in body_text for s in seen):  # PMC often repeats the statement under "Associated Data"
            continue
        seen.add(body_text)
        heading = _title(sec) or "Data availability"
        if "availab" not in heading.lower():
            heading = "Data availability"
        w.block(f"## {heading}")
        if paras:
            for p in paras:
                w.block(text_of(p))
        else:
            w.block(text_of(sec))

    ref_dois = []
    if refs:
        w.block("## References")
        for i, r in enumerate(refs, 1):
            cit = next((c for c in r if _local(c.tag) in
                        ("mixed-citation", "element-citation", "citation", "nlm-citation")), r)
            sep = " " if _local(cit.tag) == "element-citation" else ""
            w.block(f"{i}. {text_of(cit, sep=sep)}")
            for pid in r.iter():
                if _local(pid.tag) == "pub-id" and pid.get("pub-id-type") == "doi" and pid.text:
                    ref_dois.append(pid.text.strip().lower())
                elif _local(pid.tag) == "ext-link" and pid.get("ext-link-type") == "doi":
                    ref_dois.append((pid.get(XLINK) or "").strip().lower())

    md = "\n\n".join(w.out) + "\n"
    manuscript = meta is not None and any(e.get('pub-id-type') in
        {'manuscript', 'manuscript-id', 'nihmsid'} for e in meta.findall('article-id'))
    source_doi = next((text_of(e).strip().lower() for e in meta.findall('article-id')
                      if e.get('pub-id-type') == 'doi'), '') if meta is not None else ''
    return Converted(markdown=md, title=title, route="jats", n_figures=sum(_local(e.tag) in ("fig", "table-wrap") for e in root.iter()),
                     supplements=w.supplements, reference_dois=ref_dois,
                     source_version='author_manuscript' if manuscript else '', source_doi=source_doi)


# ------------------------------------------------------------------ PDF route

_HEADING_WORDS = r"(abstract|summary|introduction|background|methods?|materials and methods|" \
                 r"results|discussion|conclusions?|acknowledge?ments?|references|" \
                 r"(data|code)( and (code|data))?( and materials)? availability|" \
                 r"availability of data( and materials)?|supplementary (materials?|information)|" \
                 r"funding|author contributions|competing interests|ethics)"


def tidy_pdf_markdown(md, title):
    """Bring pymupdf4llm output in line with the contract as far as text allows."""
    md = re.sub(r"</?(sup|sub|mark|span|b|i|u|br)\b[^>]*>", "", md.replace("\r", ""))  # inline HTML
    lines = md.split("\n")

    # Manuscripts with line numbers come out as '- 12 text': strip the numbers.
    numbered = [ln for ln in lines if re.match(r"^\s*-?\s*\d{1,4}(\s|$)", ln)]
    if len(numbered) > 0.3 * max(1, sum(1 for ln in lines if ln.strip())):
        lines = [re.sub(r"^\s*-?\s*\d{1,4}(\s+|$)", "", ln) for ln in lines]

    # Drop running headers/footers: identical lines repeated on many pages.
    counts = {}
    for ln in lines:
        key = _ws(ln)
        if len(key) > 15:
            counts[key] = counts.get(key, 0) + 1
    lines = [ln for ln in lines if counts.get(_ws(ln), 0) < 3]

    out = []
    for ln in lines:
        s = ln.strip()
        if s in ("-----", "---") or re.fullmatch(r"\d{1,3}", s):  # page breaks, page numbers
            continue
        plain = _ws(re.sub(r"[#*_]", " ", s))
        # Known section names (bold, heading or numbered) become '##'.
        m = re.fullmatch(r"(\d+\.?\s*)?" + _HEADING_WORDS + r"[.:]?", plain, flags=re.I)
        if m and len(plain) < 60:
            out.append("## " + re.sub(r"^\d+\.?\s*", "", plain).rstrip(".:"))
            continue
        # 'Data availability: text...' run into a paragraph -> its own section.
        m = re.match(r"^\**(data (and code )?availability( statement)?)\**[.:]\**\s*(.+)", s, re.I)
        if m:
            out += ["## " + m.group(1).title(), "", m.group(4)]
            continue
        if s.startswith("#"):          # other headings found by font size: keep as ###
            out.append("### " + plain)
            continue
        # Caption labels in bold: 'Figure 2.' / 'Fig. 2:' / 'Table 1'
        s = re.sub(r"^\**(Fig(?:ure)?\.?|Table|Supplementary (?:Figure|Table))\s*(S?\d+)[.:|]?\**\s*",
                   lambda m: f"**{'Figure' if m.group(1).lower().startswith('fig') else m.group(1)} "
                             f"{m.group(2)}.** ", s)
        out.append(s)

    text = "\n".join(out)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)",           # rule 4: links -> plain URLs
                  lambda m: m.group(2) if m.group(1) in m.group(2) else f"{m.group(1)} ({m.group(2)})",
                  text)
    text = re.sub(r"([a-z])-\n([a-z])", r"\1\2", text)          # rule 5: re-join hyphenated words
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return f"# {title}\n\n" + text + "\n"


def pdf_to_markdown(pdf_path, title):
    import pymupdf4llm  # heavy import; only needed on the PDF route

    raw = pymupdf4llm.to_markdown(str(pdf_path), show_progress=False)
    if len(raw.strip()) < 500:
        # Scanned PDFs with an invisible OCR text layer: pymupdf4llm skips that text,
        # but plain text extraction keeps it (layout-free; still validated as usual).
        import pymupdf
        with pymupdf.open(pdf_path) as pdf:
            text_layer = "\n\n".join(page.get_text() for page in pdf)
        if len(text_layer.strip()) > len(raw.strip()):
            raw = text_layer
    md = tidy_pdf_markdown(raw, title)
    n_fig = len(set(re.findall(r"\*\*(?:Figure|Table) S?\d+\.\*\*", md)))
    return Converted(markdown=md, title=title, route="pdf", n_figures=n_fig)
