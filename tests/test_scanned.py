"""Scanned pages: no text layer, so the check falls back to an independent OCR
reading (Tesseract). Written to fail first."""
import shutil
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from fpdf import FPDF

from kalamos import convert
from kalamos.reference import text_layer

from conftest import _pdf, sentences

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None,
                                     reason="tesseract not installed")
PROSE = [sentences(12, seed=500 + i) for i in range(2)]


def _scan(src: Path, dst: Path, dpi: int = 200) -> Path:
    """Render every page of src to an image and wrap the images in a new PDF
    with no text layer, as a scanner would."""
    doc = pdfium.PdfDocument(str(src))
    out = FPDF(format="A4")
    for i in range(len(doc)):
        img = doc[i].render(scale=dpi / 72, grayscale=True).to_pil()
        png = dst.with_suffix(".%d.png" % i)
        img.save(png)
        out.add_page()
        out.image(str(png), x=0, y=0, w=210, h=297)
    out.output(str(dst))
    return dst


def _typeset(path: Path, pages) -> Path:
    pdf = _pdf()
    pdf.set_font("Helvetica", size=12)
    for text in pages:
        pdf.add_page()
        pdf.set_xy(20, 25)
        pdf.multi_cell(170, 7, " ".join(text))
    pdf.output(str(path))
    return path


@pytest.fixture
def scanned(tmp_path):
    return _scan(_typeset(tmp_path / "typed.pdf", PROSE), tmp_path / "scanned.pdf")


def test_fixture_has_no_text_layer(scanned):
    assert all(len(t.split()) < 5 for t in text_layer(scanned))


@needs_tesseract
def test_a_scanned_page_with_half_its_text_dropped_fails(scanned, fake):
    lossy = fake("engine", lambda p, ref: " ".join(PROSE[p - 1][:6]))
    doc = convert(scanned, backends=[lossy])
    assert [r.status for r in doc.pages] == ["failed", "failed"], doc.report()


@needs_tesseract
def test_invented_text_on_a_scanned_page_fails(scanned, fake):
    liar = fake("engine", lambda p, ref: " ".join(sentences(12, seed=900 + p)))
    doc = convert(scanned, backends=[liar])
    assert [r.status for r in doc.pages] == ["failed", "failed"], doc.report()


@needs_tesseract
def test_a_faithful_scanned_page_is_cross_checked_not_verified(scanned, fake):
    good = fake("engine", lambda p, ref: " ".join(PROSE[p - 1]))
    doc = convert(scanned, backends=[good])
    rep = doc.report()
    assert [r.status for r in doc.pages] == ["cross-checked"] * 2, rep
    assert rep["passed"] == 0 and rep["cross_checked"] == 2
    assert {p["reference"] for p in rep["page_results"]} == {"ocr"}


@needs_tesseract
def test_ocr_text_is_never_pasted_into_the_output(scanned, fake):
    lossy = fake("engine", lambda p, ref: " ".join(PROSE[p - 1][:6]))
    doc = convert(scanned, backends=[lossy])
    assert "recovered" not in doc.markdown()
    assert PROSE[0][-1] not in doc.markdown()


def test_without_tesseract_a_scanned_page_says_why_it_is_unverifiable(scanned, fake, monkeypatch):
    monkeypatch.setenv("KALAMOS_TESSERACT", "/nonexistent/tesseract")
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)
    good = fake("engine", lambda p, ref: " ".join(PROSE[p - 1]))
    doc = convert(scanned, backends=[good])
    assert [r.status for r in doc.pages] == ["unverifiable"] * 2
    notes = " ".join(n for p in doc.report()["page_results"] for n in p.get("notes", []))
    assert "tesseract" in notes.lower()


def test_pages_with_a_text_layer_are_never_sent_to_ocr(one_column, fake, monkeypatch):
    import kalamos.ocr as ocr

    def boom(*a, **k):
        raise AssertionError("OCR ran on a page that has a text layer")
    monkeypatch.setattr(ocr, "ocr_page", boom)
    doc = convert(one_column, backends=["textlayer"])
    assert {p["reference"] for p in doc.report()["page_results"]} == {"text layer"}


@needs_tesseract
def test_mixed_document_uses_the_right_reference_per_page(tmp_path, fake):
    typed = _typeset(tmp_path / "a.pdf", [PROSE[0]])
    scan = _scan(_typeset(tmp_path / "b.pdf", [PROSE[1]]), tmp_path / "b_scan.pdf")
    merged = pdfium.PdfDocument.new()
    for src in (typed, scan):
        merged.import_pages(pdfium.PdfDocument(str(src)))
    path = tmp_path / "mixed.pdf"
    merged.save(str(path))
    good = fake("engine", lambda p, ref: " ".join(PROSE[p - 1]))
    rep = convert(path, backends=[good]).report()
    assert [p["reference"] for p in rep["page_results"]] == ["text layer", "ocr"]
    assert [p["status"] for p in rep["page_results"]] == ["passed", "cross-checked"]


def _ocred_scan(tmp_path):
    from fpdf.enums import TextMode
    img_pdf = _scan(_typeset(tmp_path / "t.pdf", [PROSE[0]]), tmp_path / "img.pdf")
    png = img_pdf.with_suffix(".0.png")
    pdf = _pdf()
    pdf.add_page()
    pdf.image(str(png), x=0, y=0, w=210, h=297)
    pdf.set_font("Helvetica", size=12)
    pdf.text_mode = TextMode.INVISIBLE
    pdf.set_xy(20, 25)
    pdf.multi_cell(170, 7, " ".join(PROSE[0]))
    path = tmp_path / "ocred_scan.pdf"
    pdf.output(str(path))
    return path


def test_an_invisible_ocr_layer_from_a_scanner_is_not_treated_as_a_true_text_layer(tmp_path, fake):
    """Scanner software lays invisible OCR text over the page image. That text
    is an OCR reading, so a page checked against it is cross-checked at best."""
    path = _ocred_scan(tmp_path)
    assert len(text_layer(path)[0].split()) > 50  # the invisible layer is there
    good = fake("engine", lambda p, ref: " ".join(PROSE[0]))
    rep = convert(path, backends=[good]).report()
    assert rep["page_results"][0]["reference"] == "embedded ocr"
    assert rep["page_results"][0]["status"] == "cross-checked"


def test_an_embedded_ocr_layer_never_checks_itself(tmp_path):
    """The text layer backend returns the embedded OCR text, which matches its
    own reference perfectly. That match proves nothing."""
    rep = convert(_ocred_scan(tmp_path), backends=[]).report()
    assert rep["page_results"][0]["chosen"] == "textlayer"
    assert rep["page_results"][0]["status"] == "unverifiable"


def test_a_typeset_page_with_invisible_text_in_a_figure_keeps_its_text_layer(tmp_path):
    """Seen in a real paper: a figure carries hundreds of small invisible text
    objects while the body text, typeset and visible, is fewer objects."""
    from fpdf.enums import TextMode
    img_pdf = _scan(_typeset(tmp_path / "t.pdf", [PROSE[1][:2]]), tmp_path / "fig.pdf", dpi=40)
    pdf = _pdf()
    pdf.add_page()
    pdf.set_xy(20, 20)
    pdf.multi_cell(170, 5, " ".join(PROSE[0]))
    pdf.image(str(img_pdf.with_suffix(".0.png")), x=60, y=200, w=60, h=60)
    pdf.set_font("Helvetica", size=4)
    pdf.text_mode = TextMode.INVISIBLE
    for i, word in enumerate(" ".join(PROSE[1]).split()[:120]):
        pdf.text(62 + (i % 6) * 9, 205 + (i // 6) * 2.5, word)
    path = tmp_path / "figure_with_invisible_text.pdf"
    pdf.output(str(path))
    rep = convert(path, backends=[]).report()
    assert rep["page_results"][0]["reference"] == "text layer"


def test_a_digit_misread_by_ocr_does_not_fail_a_correct_engine(scanned, fake, monkeypatch):
    """OCR misreads digits (0.85 as 0.86). Against an OCR reference a number
    mismatch is as likely the reference's error as the engine's."""
    import kalamos.ocr as ocr
    monkeypatch.setattr(ocr, "tesseract", lambda: "tesseract")
    monkeypatch.setattr(ocr, "ocr_page", lambda pdf, p, **k: " ".join(PROSE[p - 1]) + " accuracy 0.86")
    good = fake("engine", lambda p, ref: " ".join(PROSE[p - 1]) + " accuracy 0.85")
    doc = convert(scanned, backends=[good])
    assert [r.status for r in doc.pages] == ["cross-checked"] * 2, doc.report()
