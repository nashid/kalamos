"""A garbled text layer: the reference itself is wrong.

Broken ToUnicode maps put private-use or shifted codes in the text layer while
the page renders correctly. Every engine then "loses" text against a reference
that is junk, and the text-layer fallback wins with perfect coverage of its own
junk. These tests were written before kalamos could detect the case.
"""
import kalamos.backends.textlayer as textlayer_mod
import kalamos.pipeline as pipeline_mod
from conftest import sentences

from kalamos import convert
from kalamos.garble import garbled

PUA_PAGE = "".join(chr(0xE000 + (ord(c) % 200)) if c.isalpha() else c
                   for c in " ".join(sentences(10, seed=100)))
SHIFTED = "4HE QUICK 7EST SHOWS 4HAT 7HE MODEL 2UNS " * 6


def test_private_use_and_shifted_glyph_layers_are_garbled():
    assert garbled(PUA_PAGE)
    assert garbled(SHIFTED)


def test_clean_pages_are_not_garbled():
    prose = " ".join(sentences(20, seed=101))
    assert not garbled(prose)
    # Elsevier's hyphenation marker is a control character, not damage.
    assert not garbled(prose.replace("analysis", "anal\x02ysis"))
    # A reference list full of URLs and long consonant runs is normal.
    refs = ("[3] J. Smith. Strengths of tests. https://github.com/x/y "
            "https://doi.org/10.1145/3568813 http://www.acm.org/schmidt ") * 8
    assert not garbled(refs)
    # Found on clean pages of published papers, each once flagged as garbled:
    # model names, random identifiers, affiliation codes, a few control chars.
    names = prose + " RoBERTa and DeBERTa beat CoTCo; run eQMy xEWCLf vWDh aWUEr eVKe eFYf."
    assert not garbled(names)
    assert not garbled(prose + " Amsterdam 6ETH and 9LMU Munich.")
    assert not garbled(prose.replace(" the ", " th\x03e ", 3))


def test_real_ligature_damage_is_still_caught():
    damaged = ("The diFFerent eFFects were oFFered to oFFicial staFF who "
               "reFLected on the beneFIts and the deFInition of eFFort. ") * 4
    assert garbled(damaged)


def test_garbled_page_is_unverifiable_and_never_filled_from_the_text_layer(
        one_column, fake, monkeypatch):
    layers = [PUA_PAGE] * 3
    monkeypatch.setattr(pipeline_mod, "text_layer", lambda pdf: layers)
    monkeypatch.setattr(textlayer_mod, "text_layer", lambda pdf: layers)
    readable = " ".join(sentences(10, seed=102))
    ocr = fake("ocr", lambda p, ref: readable)
    doc = convert(one_column, backends=[ocr])
    rep = doc.report()
    assert [r.chosen.backend for r in doc.pages] == ["ocr"] * 3, rep
    assert all(r["status"] == "unverifiable" for r in rep["page_results"]), rep
    assert all(r.chosen.recovered == 0 for r in doc.pages)  # never paste junk back


def test_garbled_page_with_no_engine_is_reported_failed(one_column, monkeypatch):
    layers = [PUA_PAGE] * 3
    monkeypatch.setattr(pipeline_mod, "text_layer", lambda pdf: layers)
    monkeypatch.setattr(textlayer_mod, "text_layer", lambda pdf: layers)
    rep = convert(one_column, backends=["textlayer"]).report()
    assert rep["failed"] == 3, rep


SHIFTED_FIGURE_LINE = ",QVWUXFW&RGH7 3DVV#\x14\x03IRU\x03FRGH\x03JHQHUDWLRQ\x03RQ\x03+XPDQ(YDO"


def test_code_listings_are_not_garbled():
    code = "\n".join(["so.Plot(tips, \"total_bill\").add(so.Bars(alpha=.3), so.Hist(bins=4))",
                      ".scale(x=\"log\") if len(items) > 0 else print(\"empty\")"] * 6)
    assert not garbled(code)


def test_one_junk_figure_line_does_not_make_a_prose_page_garbled():
    """Seen on a real page: a figure with a font encoding shifted by three
    letters ("XQQDWXUDO" for "unnatural") inside a page of clean prose."""
    from kalamos.garble import garbled_lines
    page = "\n".join(sentences(30, seed=103)[:15] + [SHIFTED_FIGURE_LINE] + sentences(30, seed=103)[15:])
    assert not garbled(page)
    assert garbled_lines(page) == [SHIFTED_FIGURE_LINE]


def test_junk_lines_are_neither_required_nor_recovered(tmp_path, fake, monkeypatch, one_column):
    prose = [sentences(30, seed=104 + i) for i in range(3)]  # distinct pages
    layers = ["\n".join(t[:15] + [SHIFTED_FIGURE_LINE] + t[15:]) for t in prose]
    monkeypatch.setattr(pipeline_mod, "text_layer", lambda pdf: layers)
    clean = fake("engine", lambda p, ref: "\n".join(prose[p - 1]))
    doc = convert(one_column, backends=[clean])
    assert [r.chosen.backend for r in doc.pages] == ["engine"] * 3, doc.report()
    assert [r.status for r in doc.pages] == ["passed"] * 3  # checked, not waved through
    assert "QVWUXFW" not in doc.markdown()


def test_ordinary_short_lines_are_not_junk():
    """Lines from clean pages of the papers that were once dropped as junk."""
    from kalamos.garble import garbled_lines
    lines = ["Q&A pairs (6)", "V&V (37) REQ (30)", "Training (CSEE&T). IEEE, 134-143.",
             "Base Commit b6fbc76", "index 4f3eed2..2b74a8d 100644",
             "Disagreement:agreement average", "AT&T and R&D labs"]
    assert garbled_lines("\n".join(lines)) == []
    # While real junk is still caught.
    assert garbled_lines("XQQDWXUDO FRGH JHQHUDWLRQ") != []
