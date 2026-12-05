"""Attacks on the checker and the pipeline, each from a real failure mode.

These tests were written to fail against kalamos 0.1.0 as first drafted. Each
names the failure it guards against.
"""
from conftest import sentences

from kalamos import convert
from kalamos.checks import score_page

LEFT = " ".join(sentences(12, seed=40))
RIGHT = " ".join(sentences(12, seed=41))


# --- Recovery must not hide a backend that lost the page --------------------

def test_recovery_does_not_turn_a_lossy_backend_into_a_pass(one_column, fake):
    """A backend that drops half of every page must not be accepted just
    because recovery pasted the missing half back from the text layer; the next
    backend must get the page."""
    lossy = fake("lossy", lambda p, ref: ref[: len(ref) // 2])
    good = fake("good", lambda p, ref: ref)
    doc = convert(one_column, backends=[lossy, good])
    assert [r.chosen.backend for r in doc.pages] == ["good"] * 3
    assert good.calls == [[1, 2, 3]]


def test_a_backend_that_returns_only_a_heading_is_rejected(one_column, fake):
    empty = fake("empty", lambda p, ref: "# Page %d" % p)
    doc = convert(one_column, backends=[empty])
    assert all(r.chosen.backend != "empty" for r in doc.pages)


# --- Output that contains more than the page --------------------------------

def test_duplicated_content_fails(fake):
    """Converters sometimes emit a block twice (cross-page merge errors,
    repeated OCR passes). Full coverage must not hide that."""
    ref = " ".join(sentences(12, seed=50))
    s = score_page(1, ref, ref + "\n\n" + ref)
    assert not s.passed, s.as_dict()


def test_invented_text_fails():
    """LLM-assisted converters can add text that is not on the page."""
    ref = " ".join(sentences(10, seed=51))
    invented = " ".join(sentences(10, seed=52))
    s = score_page(1, ref, ref + "\n\n" + invented)
    assert not s.passed, s.as_dict()


def test_markdown_syntax_and_latex_are_not_counted_as_invented_text():
    ref = "The loss is computed over all samples in the batch and averaged per token " * 3
    md = "## Results\n\n| a | b |\n|---|---|\n\n" + ref + "\n\n$$\\frac{1}{n}\\sum_i x_i$$"
    assert score_page(1, ref, md).passed


# --- Scripts other than unaccented Latin ------------------------------------

def test_accented_words_are_compared_whole():
    ref = "Café naïve résumé façade élan déjà coöperate über Straße " * 4
    wrong = "Caf nave rsum faade lan dj coperate ber Strae " * 4
    assert score_page(1, ref, ref).passed
    assert not score_page(1, ref, wrong).passed


def test_non_latin_page_is_checked_not_waved_through():
    """A Cyrillic or Greek page whose conversion is garbage must fail, not be
    called unverifiable because the tokenizer sees no words."""
    ref = ("Метод оценивает качество тестов по доле обнаруженных мутантов "
           "и сравнивает результаты с базовой линией ") * 3
    garbage = "???? ???? ???? ????"
    s = score_page(1, ref, garbage)
    assert s.verifiable and not s.passed, s.as_dict()


# --- Reading order must not trust the PDF content stream --------------------

def test_correct_order_passes_when_the_stream_is_reversed(reversed_stream, fake):
    """The right column is stored first. A converter that reads left then right
    is correct and must pass."""
    correct = fake("correct", lambda p, ref: LEFT + "\n\n" + RIGHT)
    doc = convert(reversed_stream, backends=[correct])
    assert doc.pages[0].chosen.backend == "correct", doc.report()


def test_stream_order_fails_when_the_stream_is_reversed(reversed_stream, fake):
    """A converter that follows the stream (right column first) is wrong."""
    stream = fake("stream", lambda p, ref: RIGHT + "\n\n" + LEFT)
    doc = convert(reversed_stream, backends=[stream])
    attempt = doc.report()["page_results"][0]["attempts"][0]
    assert any("reading order" in p for p in attempt["problems"]), attempt


# --- Characters outside the Basic Multilingual Plane ------------------------

def test_math_italic_letters_survive_as_whole_characters():
    """Papers set variables in mathematical italic (U+1D707 for mu). pdfium
    reports such a character as two UTF-16 halves; the reference must rebuild
    the character, or every Greek variable vanishes from the check."""
    from kalamos.reference import decode_codes
    mu = 0x1D707
    hi, lo = 0xD800 + ((mu - 0x10000) >> 10), 0xDC00 + ((mu - 0x10000) & 0x3FF)
    assert decode_codes([0x61, hi, lo, 0x62]) == [(0, "a"), (1, chr(mu)), (3, "b")]
    assert decode_codes([0x61, mu, 0x62]) == [(0, "a"), (1, chr(mu)), (2, "b")]
    # A lone half is dropped, never passed on as a broken character.
    assert decode_codes([hi, 0x61]) == [(1, "a")]


# --- Text the reader never sees ----------------------------------------------

def test_text_outside_the_visible_page_is_not_part_of_the_reference(tmp_path):
    """Download stamps and printer headers are often placed outside the visible
    page area. No converter outputs them, so they must not count as words a
    converter lost."""
    from fpdf import FPDF
    from kalamos.reference import text_layer

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    pdf.set_xy(20, 20)
    pdf.multi_cell(170, 5, " ".join(sentences(6, seed=60)))
    pdf.set_xy(215, 100)  # beyond the right edge of the 210 mm page
    pdf.cell(40, 5, "Authorized licensed use limited to Somewhere")
    path = tmp_path / "stamp.pdf"
    pdf.output(str(path))
    page = text_layer(path)[0]
    assert "Authorized" not in page and "Somewhere" not in page
    assert sentences(6, seed=60)[0].split()[0] in page


# --- Reading order with a rotated margin note ---------------------------------

def test_rotated_margin_text_does_not_scramble_the_columns(margin_note):
    """A rotated note spanning the page height once merged every line into one
    band, which was then sorted by left edge alone and came out scrambled."""
    from kalamos.checks import order
    from kalamos.reference import text_layer
    from kalamos.text import tokens

    ref = tokens(text_layer(margin_note)[0])
    expected = tokens(" ".join(sentences(14, seed=70)) + " " + " ".join(sentences(14, seed=71)))
    assert order(expected, ref) > 0.95


def test_page_number_and_stamp_in_the_gutter_do_not_merge_the_columns():
    """Geometry measured from page 1 of an IEEE Xplore paper: columns justified
    to x = 49..300 and 312..563, the page number "430" stored as its own box
    filling the gutter beside the last line of the right column, and a stamp
    running across the foot. Either box crossing the gutter once stopped the
    column split, and the two columns were read line by line across."""
    from kalamos.reference import Box, reading_order

    left = [Box(49, 700 - 10 * i, 300, 708 - 10 * i, "L%d" % i) for i in range(60)]
    right = [Box(312, 700 - 10 * i, 563, 708 - 10 * i, "R%d" % i) for i in range(66)]
    number = Box(300, 38, 312, 43, "430")
    stamp = Box(43, 20, 566, 27, "Authorized licensed use limited to")
    order = [b.text for b in reading_order(left + right + [number, stamp])]
    body = [t for t in order if t[0] in "LR"]
    assert body == [b.text for b in left] + [b.text for b in right]
    assert order[-1] == stamp.text


# --- Hyphenation markers that PDF producers leave in the text ---------------

def test_hyphenation_markers_inside_words_are_joined():
    """Elsevier PDFs leave U+0002 where a word was hyphenated ("li\\x02braries"),
    other producers a soft hyphen or U+FFFE. Converters print the whole word,
    so the reference must not split it."""
    from kalamos.text import tokens
    for marker in ("\x02", "­", "￾"):
        assert tokens("digital li%sbraries" % marker) == ["digital", "libraries"]
        assert tokens("li%s\nbraries" % marker) == ["libraries"]


# --- Running headers and page numbers ------------------------------------------

def test_dropping_running_headers_and_page_numbers_is_not_a_loss(tmp_path, fake):
    """Converters remove running headers, footers and page numbers on purpose.
    On a page with little body text those words weigh enough to fail the
    coverage check unless the checker discounts them too."""
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    header = "Information and Software Technology 53 (2011) 625-637 Zhang et al."
    bodies = [" ".join(sentences(2, seed=90 + i)) for i in range(4)]
    for i, body in enumerate(bodies):
        pdf.add_page()
        pdf.set_font("Helvetica", size=8)
        pdf.set_xy(20, 10)
        pdf.cell(170, 5, header)
        pdf.set_xy(100, 285)
        pdf.cell(10, 5, str(625 + i))
        pdf.set_font("Helvetica", size=10)
        pdf.set_xy(20, 30)
        pdf.multi_cell(170, 5, body)
    path = tmp_path / "headers.pdf"
    pdf.output(str(path))

    body_only = fake("engine", lambda p, ref: bodies[p - 1])
    doc = convert(path, backends=[body_only])
    assert [r.chosen.backend for r in doc.pages] == ["engine"] * 4, doc.report()
