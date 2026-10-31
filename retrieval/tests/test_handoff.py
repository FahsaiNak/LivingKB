"""Contract integration against frozen screening_agent cf071e4 loader and schema."""
import hashlib
import importlib.util
import json
from pathlib import Path

import jsonschema
import pytest

from core import retrieve, sources
from core.validate import check_markdown, has_errors
from test_agent import world, NEW_DOI

REFERENCE = Path(__file__).parent / "reference"


def test_partial_caption_loss_blocks_delivery():
    md = "# Title\n\n## Methods\n" + "Original text. " * 160 + "\n## Results\n**Figure 1.** Preserved caption.\n"
    issues, _ = check_markdown(md, n_figures=2)
    assert any(i.code == "R3" and i.severity == "error" for i in issues)


def test_intermediate_abstract_damage_blocks_delivery():
    sentences = [f"Participants in group {i} provided daily samples over fourteen days." for i in range(4)]
    md = "# Title\n\n## Abstract\n" + " ".join(sentences[:3]) + "\n## Methods\n" + "Other text. " * 200
    issues, fid = check_markdown(md, reference_text=" ".join(sentences))
    assert fid == .75
    assert has_errors(issues)


def test_no_reference_abstract_is_explicitly_unverified():
    issues, fid = check_markdown("# Title\n## Methods\n" + "Text. " * 400 + "\n## Results\n")
    assert fid is None
    assert any(i.code == "FIDELITY_UNVERIFIED" for i in issues)


def test_delivered_metadata_survives_actual_screening_loader(world):
    rep = retrieve.retrieve(world, NEW_DOI)
    assert rep["delivered"]
    pid = rep["paper_id"]
    meta_path = world.inbox / pid / f"{pid}.meta.json"
    meta = json.loads(meta_path.read_text())
    schema = json.loads((REFERENCE / "paper_meta.schema.json").read_text())
    jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(meta)
    assert json.loads((Path(__file__).parents[1] / "schemas/paper_meta.schema.json").read_text()) == schema
    data = (meta_path.parent / meta["paper_md"]).read_bytes()
    assert meta["content_hash"] == "sha256:" + hashlib.sha256(data).hexdigest()
    spec = importlib.util.spec_from_file_location("screening_reference", REFERENCE / "screening_paper.py")
    loader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loader)
    paper = loader.load_paper(pid, fixtures=world.inbox)
    assert paper["meta"]["content_hash"] == meta["content_hash"]
    assert paper["meta"]["supplement_urls"] == meta["supplement_urls"]
    assert paper["meta"]["retrieval"] == meta["retrieval"]
    assert "Data Availability" in paper["sections"]
    assert loader.quote_in_paper("We measured viral RNA daily in 40 participants for 14 days after enrolment.", paper)


def test_relative_supplement_link_kept(world, monkeypatch):
    xml = (Path(__file__).parent / "data/mini_jats.xml").read_bytes().replace(
        b"</body>", b'<supplementary-material xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="bin/supplement.csv"/></body>')
    xml = xml.replace(b"</body>", b"<sec><title>Discussion</title><p>" + b"Original text. " * 200 + b"</p></sec></body>")
    monkeypatch.setattr(sources, "epmc_fulltext_xml", lambda h, p: xml)
    rep = retrieve.retrieve(world, NEW_DOI)
    assert rep["delivered"]
    meta = json.loads((world.inbox / rep["paper_id"] / f"{rep['paper_id']}.meta.json").read_text())
    assert "https://pmc.ncbi.nlm.nih.gov/articles/PMC0000001/bin/supplement.csv" in meta["supplement_urls"]


def test_pmc_bare_attachment_name_resolves_under_bin(world, monkeypatch):
    xml = (Path(__file__).parent / "data/mini_jats.xml").read_bytes().replace(
        b"</body>", b'<supplementary-material xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="dataset.csv"/></body>')
    xml = xml.replace(b"</body>", b"<sec><title>Discussion</title><p>" + b"Original text. " * 200 + b"</p></sec></body>")
    monkeypatch.setattr(sources, "epmc_fulltext_xml", lambda h, p: xml)
    rep = retrieve.retrieve(world, NEW_DOI)
    assert rep["delivered"]
    meta = json.loads((world.inbox / rep["paper_id"] / f"{rep['paper_id']}.meta.json").read_text())
    assert "https://pmc.ncbi.nlm.nih.gov/articles/PMC0000001/bin/dataset.csv" in meta["supplement_urls"]


def test_same_doi_author_manuscript_is_labeled_as_such(world, monkeypatch):
    xml = (Path(__file__).parent/'data/mini_jats.xml').read_bytes().replace(
        b'</article-meta>', b'<article-id pub-id-type="manuscript-id">NIHMS42</article-id></article-meta>')
    xml = xml.replace(b'</body>', b'<sec><title>Discussion</title><p>' + b'Original text. '*200 + b'</p></sec></body>')
    monkeypatch.setattr(sources, 'epmc_fulltext_xml', lambda *a: xml)
    result = retrieve.retrieve(world, NEW_DOI)
    assert result['delivered']
    meta = json.loads((world.inbox/result['paper_id']/f"{result['paper_id']}.meta.json").read_text())
    assert meta['version'] == 'author_manuscript'
    assert any(w['code'] == 'AUTHOR_MANUSCRIPT' for w in meta['retrieval']['warnings'])
