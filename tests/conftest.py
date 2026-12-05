"""Fixtures: PDFs generated on the fly, and fake backends.

Every PDF used by the tests is generated here, so the suite carries no
third-party document. Text is drawn from a fixed vocabulary with a seeded
generator, so each sentence is distinct and the runs of words that the order
check uses as anchors are unique.
"""
from __future__ import annotations

import random
from pathlib import Path

import pytest
from fpdf import FPDF

from kalamos.backends.base import Backend
from kalamos.reference import text_layer

VOCAB = ("analysis baseline cluster dataset effect factor gradient hypothesis "
         "inference journal kernel lattice measure network operator parameter "
         "quantity residual sample theorem uniform variance weight yield zenith "
         "accuracy benchmark compiler debugger encoder framework generator harness "
         "interval judgement keyword library module notation oracle protocol query "
         "runtime schema token utility vector workflow").split()


def sentences(n: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        words = [rng.choice(VOCAB) for _ in range(rng.randint(9, 14))]
        out.append(" ".join(words).capitalize() + ".")
    return out


def _pdf() -> FPDF:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    pdf.set_font("Helvetica", size=10)
    return pdf


def _header_footer(pdf: FPDF, number: int) -> None:
    pdf.set_font("Helvetica", size=8)
    pdf.set_xy(20, 10)
    pdf.cell(170, 5, "Proceedings of the Workshop on Generated Fixtures")
    pdf.set_xy(100, 285)
    pdf.cell(10, 5, str(number))
    pdf.set_font("Helvetica", size=10)


@pytest.fixture
def one_column(tmp_path: Path) -> Path:
    """Three pages of single-column prose with a running header and page numbers."""
    pdf = _pdf()
    for page in range(3):
        pdf.add_page()
        _header_footer(pdf, page + 1)
        pdf.set_xy(20, 25)
        pdf.multi_cell(170, 5, " ".join(sentences(14, seed=page)))
    path = tmp_path / "one_column.pdf"
    pdf.output(str(path))
    return path


@pytest.fixture
def two_column(tmp_path: Path) -> Path:
    """One page with two columns of distinct prose."""
    pdf = _pdf()
    pdf.add_page()
    pdf.set_xy(15, 20)
    pdf.multi_cell(85, 5, " ".join(sentences(12, seed=10)))
    pdf.set_xy(110, 20)
    pdf.multi_cell(85, 5, " ".join(sentences(12, seed=11)))
    path = tmp_path / "two_column.pdf"
    pdf.output(str(path))
    return path


@pytest.fixture
def with_figure(tmp_path: Path) -> Path:
    """Prose followed by a drawn chart whose labels are text in the PDF."""
    pdf = _pdf()
    pdf.add_page()
    pdf.set_xy(20, 20)
    pdf.multi_cell(170, 5, " ".join(sentences(10, seed=20)))
    pdf.rect(40, 150, 120, 70)
    for i, label in enumerate(["Responses 33,662 total", "Daily users 50.6 percent",
                               "Weekly users 17.9 percent"]):
        pdf.set_xy(45, 160 + 15 * i)
        pdf.cell(80, 5, label)
    path = tmp_path / "with_figure.pdf"
    pdf.output(str(path))
    return path


@pytest.fixture
def mixed(tmp_path: Path) -> Path:
    """A page of prose, a page with no text at all, and another page of prose."""
    pdf = _pdf()
    pdf.add_page()
    pdf.set_xy(20, 20)
    pdf.multi_cell(170, 5, " ".join(sentences(10, seed=30)))
    pdf.add_page()
    pdf.rect(30, 30, 150, 200)
    pdf.add_page()
    pdf.set_xy(20, 20)
    pdf.multi_cell(170, 5, " ".join(sentences(10, seed=31)))
    path = tmp_path / "mixed.pdf"
    pdf.output(str(path))
    return path


class FakeBackend(Backend):
    """A backend whose output is a function of the page's text layer."""

    extra = ""

    def __init__(self, name: str, fn, crash: bool = False):
        self.name = name
        self.fn = fn
        self.crash = crash
        self.calls: list[list[int]] = []

    @classmethod
    def available(cls) -> bool:
        return True

    def convert(self, pdf, pages):
        self.calls.append(list(pages))
        if self.crash:
            raise RuntimeError("model exploded")
        layer = text_layer(pdf)
        out = {}
        for p in pages:
            md = self.fn(p, layer[p - 1])
            if md is not None:
                out[p] = md
        return out


@pytest.fixture
def fake():
    return FakeBackend


@pytest.fixture
def reversed_stream(tmp_path: Path) -> Path:
    """Two columns whose content stream holds the RIGHT column first.

    Many PDF producers write text in an order unrelated to reading order. A
    checker that trusts stream order would call a correct conversion wrong.
    """
    pdf = _pdf()
    pdf.add_page()
    pdf.set_xy(110, 20)
    pdf.multi_cell(85, 5, " ".join(sentences(12, seed=41)))  # right column, drawn first
    pdf.set_xy(15, 20)
    pdf.multi_cell(85, 5, " ".join(sentences(12, seed=40)))  # left column, drawn second
    path = tmp_path / "reversed_stream.pdf"
    pdf.output(str(path))
    return path


def _lines_of(text: str, per_line: int = 5) -> list[str]:
    words = text.split()
    return [" ".join(words[i:i + per_line]) for i in range(0, len(words), per_line)]


@pytest.fixture
def margin_note(tmp_path: Path) -> Path:
    """Two columns plus a rotated note running up the left margin, as IEEE and
    arXiv add to every page. The column lines are stored in a shuffled order,
    as some producers write them, so only geometry gives the reading order."""
    pdf = _pdf()
    pdf.add_page()
    with pdf.rotation(90, 8, 250):
        pdf.set_xy(8, 250)
        pdf.cell(220, 4, "2023 IEEE International Conference on Software Testing and Validation")
    placed = []
    for x, seed in ((15, 70), (110, 71)):
        for row, line in enumerate(_lines_of(" ".join(sentences(14, seed=seed)))):
            placed.append((x, 20 + 5 * row, line))
    random.Random(7).shuffle(placed)
    for x, y, line in placed:
        pdf.set_xy(x, y)
        pdf.cell(85, 5, line)
    path = tmp_path / "margin_note.pdf"
    pdf.output(str(path))
    return path


@pytest.fixture
def gutter_clutter(tmp_path: Path) -> Path:
    """Two justified columns with a page number centred in the gutter beside
    the last lines and a full-width download stamp at the foot, as IEEE Xplore
    pages have. The number leaves no gap of gutter width on either side."""
    pdf = _pdf()
    pdf.add_page()
    pdf.set_xy(15, 20)
    pdf.multi_cell(85, 5, " ".join(sentences(30, seed=80)), align="J")
    bottom_left = pdf.get_y()
    pdf.set_xy(110, 20)
    pdf.multi_cell(85, 5, " ".join(sentences(30, seed=81)), align="J")
    last = min(bottom_left, pdf.get_y()) - 5
    pdf.set_xy(99, last)
    pdf.cell(12, 5, "430", align="C")
    pdf.set_xy(15, max(bottom_left, pdf.get_y()) + 12)
    pdf.cell(180, 5, "Authorized licensed use limited to: Some University. "
                     "Downloaded on May 1, 2026 from IEEE Xplore.")
    path = tmp_path / "gutter_clutter.pdf"
    pdf.output(str(path))
    return path
