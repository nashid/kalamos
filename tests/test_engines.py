"""Real layout engines on generated PDFs. Slow: run with ``pytest -m engines``.

Each test is skipped when its engine is not installed, so the suite runs on any
machine and checks whatever engines that machine has.
"""
import pytest

from kalamos import convert
from kalamos.backends import REGISTRY

pytestmark = pytest.mark.engines
ENGINES = ["docling", "marker", "mineru"]


def need(name):
    if not REGISTRY[name].available():
        pytest.skip("%s not installed" % name)


@pytest.mark.parametrize("engine", ENGINES)
def test_engine_passes_a_two_column_page(engine, two_column):
    need(engine)
    doc = convert(two_column, backends=[engine])
    page = doc.report()["page_results"][0]
    first = page["attempts"][0]
    assert first["backend"] == engine and "error" not in first, first
    assert page["status"] == "passed", page


@pytest.mark.parametrize("engine", ENGINES)
def test_engine_output_keeps_figure_labels(engine, with_figure):
    need(engine)
    md = convert(with_figure, backends=[engine]).markdown()
    for label in ("33,662", "50.6", "17.9"):
        assert label in md


@pytest.mark.parametrize("engine", ENGINES)
def test_engine_handles_a_page_with_no_text(engine, mixed):
    need(engine)
    rep = convert(mixed, backends=[engine]).report()
    assert rep["failed"] == 0, rep
