"""The five paper.md rules from the screening interface contract."""
from pathlib import Path
import pytest

from core.convert import jats_to_markdown, tidy_pdf_markdown
from core.validate import check_markdown, fidelity

DATA = Path(__file__).parent / "data"


def convert():
    return jats_to_markdown((DATA / "mini_jats.xml").read_bytes())


def headings(md):
    return [l[3:] for l in md.splitlines() if l.startswith("## ")]


def test_rule1_title_then_sections():
    c = convert()
    first = c.markdown.splitlines()[0]
    assert first == "# Daily viral load in a synthetic household cohort"
    assert headings(c.markdown)[:4] == ["Abstract", "Main text", "Methods", "Results"]
    assert "### Laboratory testing" in c.markdown  # nested sections stay inside their parent


def test_rule2_availability_is_its_own_section():
    md = convert().markdown
    assert "Data Availability" in headings(md)
    # A footnote that merely mentions "available" is not an availability statement.
    assert sum("availab" in h.lower() for h in headings(md)) == 1


def test_rule3_captions_and_tables_kept():
    md = convert().markdown
    assert "**Figure 1.** Viral load trajectories. Each line is one participant." in md
    assert "**Table 1.** Participant characteristics." in md
    assert "| Adults | 30 |" in md


def test_rule4_urls_plain_text():
    md = convert().markdown
    assert "our repository (https://github.com/example/cohort)" in md
    assert "](http" not in md


def test_rule5_verbatim_text():
    md = convert().markdown
    assert "Nasal swabs were collected daily and tested by RT-qPCR (see 1)." in md
    assert "Ct values were converted to log10 copies/mL with a standard curve." in md


def test_references_and_supplements():
    c = convert()
    assert c.reference_dois == ["10.1000/prior.1"]
    assert c.n_figures == 2
    assert headings(c.markdown)[-1] == "References"


def test_converted_markdown_passes_validation():
    c = convert()
    md = c.markdown + "\n" + "Padding sentence for the length check. " * 60
    abstract = ("Household cohorts with daily sampling are rare and valuable for kinetics. "
                "We measured viral RNA daily in 40 participants for 14 days after enrolment.")
    issues, fid = check_markdown(md, c.n_figures, reference_text=abstract)
    assert fid == 1.0
    assert [i for i in issues if i.severity == "error"] == []


def test_fidelity_catches_damaged_pdf_text():
    abstract = "We measured viral RNA daily in forty participants for fourteen days after enrolment."
    damaged = "We measured viral RNA daily in forty par- ticipants for fourteen days after enrol- ment."
    assert fidelity(damaged, abstract) == 0.0
    assert fidelity(abstract, abstract) == 1.0


def test_pdf_tidy_applies_contract_rules():
    raw = ("medRxiv preprint doi: x; this version posted 2020\n"
           "**Abstract**\n\nWe measured viral load in daily samp-\nles from patients.\n\n"
           "medRxiv preprint doi: x; this version posted 2020\n"
           "## 2. Methods\n\nSee [the repo](https://github.com/a/b).\n\n"
           "Fig. 2: Viral load over time.\n\n"
           "**Data availability:** Data are at https://zenodo.org/1.\n"
           "medRxiv preprint doi: x; this version posted 2020\n")
    md = tidy_pdf_markdown(raw, "A title")
    assert md.startswith("# A title\n")
    assert "## Abstract" in md and "## Methods" in md
    assert "## Data Availability" in md and "Data are at https://zenodo.org/1." in md
    assert "daily samples" in md                   # hyphenation re-joined
    assert "the repo (https://github.com/a/b)" in md
    assert "**Figure 2.** Viral load over time." in md
    assert "medRxiv preprint doi" not in md        # running header removed


def test_jats_availability_in_publisher_custom_metadata():
    xml = (DATA / "mini_jats.xml").read_bytes().replace(b"</article-meta>",
        b'<custom-meta-group><custom-meta><meta-name>Data Availability</meta-name>'
        b'<meta-value><p>Original measurements are deposited at https://zenodo.org/records/42.</p>'
        b'</meta-value></custom-meta></custom-meta-group></article-meta>')
    md = jats_to_markdown(xml).markdown
    assert "Original measurements are deposited at https://zenodo.org/records/42." in md
    assert "## Data Availability" in md


def test_all_scientific_abstracts_and_their_captions_are_preserved():
    xml = b'''<article><front><article-meta><title-group><article-title>Study</article-title></title-group>
      <abstract abstract-type="structured"><sec><title>Results</title><p>Detailed scientific summary.</p>
        <fig><caption><p>Graphical summary caption.</p></caption></fig></sec></abstract>
      <abstract><p>Independent bibliographic abstract is preserved verbatim.</p></abstract>
      </article-meta></front><body><sec><title>Methods</title><p>Study methods.</p></sec></body></article>'''
    c = jats_to_markdown(xml)
    assert "Independent bibliographic abstract is preserved verbatim." in c.markdown
    assert "Graphical summary caption." in c.markdown
    from core.validate import check_markdown
    issues, _ = check_markdown(c.markdown, n_figures=c.n_figures)
    assert not any(i.code == "R3" for i in issues)


def test_inline_link_in_custom_availability_keeps_surrounding_sentence():
    xml = (DATA / "mini_jats.xml").read_bytes().replace(b"</article-meta>",
        b'<custom-meta-group><custom-meta><meta-name>Data Availability</meta-name>'
        b'<meta-value>Original individual-level data are deposited at '
        b'<ext-link xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="https://zenodo.org/records/42">our repository</ext-link>.'
        b'</meta-value></custom-meta></custom-meta-group></article-meta>')
    md = jats_to_markdown(xml).markdown
    assert "Original individual-level data are deposited at our repository (https://zenodo.org/records/42)." in md


@pytest.mark.parametrize('label', ['FIG 1', 'TABLE 1 |', 'Extended Data Fig. 1',
                                  'Appendix Table 1', 'Appendix 1—figure 1.'])
def test_preserved_publisher_caption_labels_count_toward_completeness(label):
    md = '# Study\n\n## Methods\n' + 'Original methods. ' * 150
    md += f'\n\n## Results\n**{label}** Original caption.\n'
    issues, _ = check_markdown(md, n_figures=1)
    assert not any(i.code == 'R3' for i in issues)
    # An unrelated bold label cannot substitute for a second missing caption.
    issues, _ = check_markdown(md + '\n**Results.** More prose.\n', n_figures=2)
    assert any(i.code == 'R3' and i.severity == 'error' for i in issues)


def test_jats_preserves_float_groups_and_appendix_captions_once():
    xml = b'''<article><front><article-meta><title-group><article-title>Study</article-title>
      </title-group></article-meta></front><body><sec><title>Results</title><p>Results.</p>
      <fig><label>Figure 1</label><caption><p>Main caption.</p></caption></fig></sec></body>
      <back><app-group><app><title>Appendix</title><sec><title>Extra results</title>
      <fig><label>Appendix Table 1</label><caption><p>Appendix caption.</p></caption></fig>
      </sec></app></app-group></back><floats-group><fig><label>Figure 2</label>
      <caption><p>Detached caption.</p></caption></fig></floats-group></article>'''
    c = jats_to_markdown(xml)
    assert c.n_figures == 3
    for caption in ['Main caption.', 'Appendix caption.', 'Detached caption.']:
        assert c.markdown.count(caption) == 1
    issues, _ = check_markdown(c.markdown, n_figures=3)
    assert not any(i.code == 'R3' for i in issues)


def test_fidelity_normalizes_typographic_hyphens_without_accepting_word_damage():
    reference = 'Individual non-household contacts were sampled daily for fourteen days.'
    assert fidelity(reference.replace('-', '\u2010'), reference) == 1.0
    assert fidelity(reference.replace('-', '\u2011'), reference) == 1.0
    assert fidelity(reference.replace('contacts', 'con- tacts'), reference) == 0.0


def test_pdf_with_only_invisible_ocr_text_falls_back_to_text_layer(tmp_path,monkeypatch):
    import pymupdf, pymupdf4llm
    from core.convert import pdf_to_markdown
    monkeypatch.setattr(pymupdf4llm,'to_markdown',lambda *a,**kw:'')   # as for the scanned 1980 IAI paper
    path=tmp_path/'scan.pdf'
    with pymupdf.open() as doc:
        for n in range(3):
            page=doc.new_page()
            y=50
            for line in (['RESULTS'] if n==1 else [])+[f'Volunteer {n}-{i} shed virus for {i} days after challenge.' for i in range(12)]:
                page.insert_text((40,y),line,fontsize=9,render_mode=3)   # invisible, as in OCR'd scans
                y+=14
        doc.save(path)
    md=pdf_to_markdown(path,'A scanned paper').markdown
    assert 'Volunteer 2-11 shed virus for 11 days' in md and '## RESULTS' in md
