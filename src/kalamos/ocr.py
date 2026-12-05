"""An independent OCR reading of pages that have no text layer.

A scanned page stores no text, so there is nothing to verify an engine against.
Tesseract reads the rendered page instead. It was chosen because none of the
engines uses it (docling uses RapidOCR or EasyOCR, marker uses surya, MinerU
uses PaddleOCR), so its errors are independent of theirs. An OCR reading can be
wrong, which is why a page checked against it is reported as cross-checked,
never as verified, and why its text is never pasted into an output.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pypdfium2 as pdfium

from .backends.external import QUIET_ENV, find, workdir

DPI = 300


def tesseract() -> str | None:
    return find("tesseract", "KALAMOS_TESSERACT")


def _write_pgm(page, path: Path, dpi: int) -> None:
    bitmap = page.render(scale=dpi / 72, grayscale=True)
    w, h, stride = bitmap.width, bitmap.height, bitmap.stride
    data = bytes(bitmap.buffer)
    with open(path, "wb") as f:
        f.write(b"P5\n%d %d\n255\n" % (w, h))
        for row in range(h):
            f.write(data[row * stride: row * stride + w])


def ocr_page(pdf: str | Path, page: int, language: str | None = None, dpi: int = DPI) -> str:
    """Text of one page (1-based) as Tesseract reads it."""
    program = tesseract()
    if program is None:
        raise FileNotFoundError("tesseract not found")
    language = language or os.environ.get("KALAMOS_OCR_LANG", "eng")
    doc = pdfium.PdfDocument(str(pdf))
    try:
        with workdir() as tmp:
            image = Path(tmp) / "page.pgm"
            _write_pgm(doc[page - 1], image, dpi)
            proc = subprocess.run([program, str(image), "stdout", "-l", language],
                                  capture_output=True, text=True,
                                  env={**os.environ, **QUIET_ENV})
    finally:
        doc.close()
    if proc.returncode != 0:
        raise RuntimeError("tesseract exited with %d: %s" % (proc.returncode, proc.stderr.strip()[-300:]))
    return proc.stdout
