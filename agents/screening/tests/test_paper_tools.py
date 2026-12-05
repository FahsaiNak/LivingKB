"""read_section resolves conventional section names; search_paper falls back to partial matches."""
from core.tools import ToolBox


TITLE = ("# Early humoral response\n\n**A. Author,** **B. Author**\n\n> 1 Institute of Pathogen Biology\n\n"
         "**_Background._** Antibody detection may complement qPCR.\n\n**_Methods._** Plasma was collected.")


def _box(sections, agent="reader"):
    paper = {"meta": {"doi": "10.0/x", "title": "Early humoral response"}, "sections": sections,
             "text": "\n\n".join(sections.values())}
    return ToolBox(paper, agent, 0)


def _read(box, name):
    return box.call("read_section", {"name": name})["result"]


def test_exact_section_name_still_wins():
    box = _box({"Title": TITLE, "Methods": "Serial samples were taken.", "Statistical methods": "t tests."})
    assert _read(box, "methods") == "Serial samples were taken."


def test_abstract_resolves_to_the_abstract_inside_title():
    box = _box({"Title": TITLE, "METHODS": "Serial samples were taken."})
    assert _read(box, "Abstract").startswith("**_Background._** Antibody detection")


def test_abstract_without_marker_returns_title():
    box = _box({"Title": "# A title\n\nSome unlabelled abstract text.", "METHODS": "x"})
    assert _read(box, "Abstract").startswith("# A title")


def test_name_resolves_to_the_one_section_containing_its_words():
    box = _box({"Title": TITLE, "MATERIALS AND METHODS": "Ferrets were inoculated.", "CONCLUSIONS": "Done."})
    assert _read(box, "METHODS") == "Ferrets were inoculated."
    assert _read(box, "Conclusion") == "Done."


def test_ambiguous_or_unknown_name_reports_sections():
    box = _box({"Title": TITLE, "Materials and methods": "a", "Statistical methods": "b"})
    for name in ("Methods", "Table 1"):
        result = _read(box, name)
        assert result["error"].startswith(f"no section '{name}'")
        assert result["sections"] == ["Title", "Materials and methods", "Statistical methods"]


def test_search_returns_full_matches_first():
    box = _box({"Title": TITLE, "Methods": "Two serial samples were taken 4 days apart. Serial work."})
    assert box.call("search_paper", {"query": "serial samples days"})["result"] == [
        {"section": "Methods", "sentence": "Two serial samples were taken 4 days apart."}]


def test_search_falls_back_to_sentences_sharing_most_words():
    box = _box({"Title": TITLE, "Methods": "Two serial samples were taken 4 days apart. Plasma samples were frozen."})
    result = box.call("search_paper", {"query": "IndivID TimeDays serial samples days"})["result"]
    assert "error" not in result
    assert result["partial_matches"][0]["sentence"] == "Two serial samples were taken 4 days apart."


def test_search_with_no_overlap_explains_how_to_search():
    box = _box({"Title": TITLE, "Methods": "Plasma was collected."})
    result = box.call("search_paper", {"query": "IndivID TimeDays BiomarkerQuantity"})["result"]
    assert result["error"].startswith("no match")
