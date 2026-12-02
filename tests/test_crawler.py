import frontier_crawler as fc
import pytest


@pytest.mark.parametrize("text,expected", [
    ("Effects were seen (Fig. 1). Further work is needed.", ["Effects were seen (Fig. 1).", "Further work is needed."]),
    ("As shown by Smith et al. Further work is needed.", ["As shown by Smith et al. Further work is needed."]),
    ("We used e.g. drug A. 12 patients were excluded.", ["We used e.g. drug A.", "12 patients were excluded."]),
    ("Patients got drug A. The effect remains unclear.", ["Patients got drug A.", "The effect remains unclear."]),
    # documented limit: a name initial is treated as a sentence end
    ("J. Smith agreed.", ["J.", "Smith agreed."]),
    ("See Eq. 2 and Ref. 4. Done!", ["See Eq. 2 and Ref. 4.", "Done!"]),
    ("One sentence only", ["One sentence only"]),
])
def test_split_sentences(text, expected):
    assert fc.split_sentences(text) == expected


XML = """<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>111</PMID><Article>
<ArticleTitle>Test <i>title</i></ArticleTitle><Abstract>
<AbstractText Label="BACKGROUND">Background text. Little is known about X.</AbstractText>
<AbstractText Label="CONCLUSIONS">We found Y. Further research is needed to confirm Z.</AbstractText>
</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""


def test_parse_keeps_section_labels_and_numbers_across_sections():
    art = fc.parse_articles(XML)[0]
    assert art["title"] == "Test title"
    assert [lab for lab, _ in art["sections"]] == ["BACKGROUND", "CONCLUSIONS"]
    hits = fc.find_gap_sentences(art["sections"])
    assert [(n, lab) for n, lab, _ in hits] == [(2, "BACKGROUND"), (4, "CONCLUSIONS")]
    assert fc.section_location(4, "CONCLUSIONS") == "Abstract, CONCLUSIONS section, sentence 4"
    assert fc.section_location(3, "") == "Abstract, sentence 3"


def test_mailto_is_passed_to_openalex(monkeypatch):
    seen = {}

    def fake(ident, retrieved, mailto):
        seen["mailto"] = mailto
        return {"area": {"domain": "Health Sciences", "field": "Medicine", "subfield": "Dermatology",
                         "assigned_by": "openalex"}, "related_areas": ["T"],
                "document": {"identifier": ident, "title": "t", "year": 2025, "licence": "CC-BY", "retrieved": retrieved}}

    monkeypatch.setattr(fc, "context_from_openalex", fake)
    art = fc.parse_articles(XML)[0]
    d = fc.make_draft(art, 4, "CONCLUSIONS", "s", "derm", "tester", "2026-12-02", "me@example.org")
    assert seen["mailto"] == "me@example.org"
    assert d["context"]["section"] == "Abstract, CONCLUSIONS section, sentence 4"


def test_failed_openalex_draft_lists_fields_to_fill(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("offline")

    monkeypatch.setattr(fc, "context_from_openalex", boom)
    d = fc.make_draft(fc.parse_articles(XML)[0], 2, "BACKGROUND", "s", "derm", "tester", "2026-12-02", "me@example.org")
    missing = fc.unfilled_fields(d)
    for field in ("question", "statement", "context.abstract", "context.area.domain", "context.area.field",
                  "context.area.subfield", "context.related_areas", "context.document.year"):
        assert field in missing
