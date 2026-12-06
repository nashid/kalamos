"""Running headers, footers and page numbers are not content. Engines that drop
them are right, so the reference must not require them and recovery must not
put them back. Written to fail first; the last tests guard against removing
real content near the page edges."""
from pathlib import Path

from fpdf import FPDF

from kalamos import convert
from kalamos.reference import text_layer
from kalamos.text import tokens
from conftest import sentences


def _pdf():
    pdf = FPDF(format="A4"); pdf.set_auto_page_break(False); pdf.set_font("Helvetica", size=10)
    return pdf


def _save(pdf, tmp_path, name):
    p = tmp_path / name; pdf.output(str(p)); return p


def test_running_header_and_page_number_leave_the_reference(one_column):
    for page in text_layer(one_column):
        assert "Proceedings" not in page
        assert not any(line.strip().isdigit() for line in page.splitlines())
        assert len(tokens(page)) > 100


def test_a_small_header_on_a_single_page_is_dropped(tmp_path):
    pdf = _pdf(); pdf.add_page()
    pdf.set_font("Helvetica", size=7); pdf.set_xy(20, 8); pdf.cell(170, 4, "Journal of Generated Fixtures, vol. 12")
    pdf.set_font("Helvetica", size=10); pdf.set_xy(20, 30); pdf.multi_cell(170, 5, " ".join(sentences(12, seed=3)))
    pdf.set_font("Helvetica", size=7); pdf.set_xy(100, 287); pdf.cell(10, 4, "17")
    page = text_layer(_save(pdf, tmp_path, "single.pdf"))[0]
    assert "Journal" not in page and "17" not in page.split()


def test_a_large_title_at_the_top_is_kept(tmp_path):
    pdf = _pdf(); pdf.add_page()
    pdf.set_font("Helvetica", size=18); pdf.set_xy(20, 12); pdf.cell(170, 8, "Gradient Lattice Theorem")
    pdf.set_font("Helvetica", size=10); pdf.set_xy(20, 30); pdf.multi_cell(170, 5, " ".join(sentences(12, seed=4)))
    assert "Gradient Lattice Theorem" in text_layer(_save(pdf, tmp_path, "title.pdf"))[0]


def test_a_paragraph_running_to_the_bottom_margin_is_kept(tmp_path):
    pdf = _pdf(); pdf.add_page()
    pdf.set_xy(20, 200); pdf.multi_cell(170, 5, " ".join(sentences(16, seed=5)))
    page = text_layer(_save(pdf, tmp_path, "bottom.pdf"))[0]
    last = sentences(16, seed=5)[-1].split()[-1].rstrip(".")
    assert last in page


def test_a_final_table_row_of_numbers_is_kept(tmp_path):
    pdf = _pdf(); pdf.add_page()
    pdf.set_xy(20, 30); pdf.multi_cell(170, 5, " ".join(sentences(8, seed=6)))
    for i, y in enumerate(range(262, 286, 6)):
        pdf.set_xy(20, y); pdf.cell(170, 5, "Model %d    %d.5    %d.25" % (i, 80 + i, 60 + i))
    page = text_layer(_save(pdf, tmp_path, "table.pdf"))[0]
    assert "83.5" in page and "63.25" in page


def test_a_header_in_body_size_repeated_on_every_page_is_dropped(tmp_path):
    pdf = _pdf()
    for k in range(4):
        pdf.add_page()
        pdf.set_xy(20, 12); pdf.cell(170, 5, "Draft manuscript under review")
        pdf.set_xy(20, 30); pdf.multi_cell(170, 5, " ".join(sentences(12, seed=20 + k)))
    for page in text_layer(_save(pdf, tmp_path, "repeat.pdf")):
        assert "manuscript" not in page


def test_an_engine_that_drops_the_header_passes_without_recovery(one_column, fake):
    body = fake("body", lambda p, ref: "\n".join(l for l in ref.splitlines()))
    doc = convert(one_column, backends=[body])
    assert all(r.status == "passed" for r in doc.pages)
    assert "Proceedings" not in doc.markdown()
