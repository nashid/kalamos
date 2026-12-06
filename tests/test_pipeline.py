"""End-to-end tests of the pipeline on generated PDFs, with fake backends."""
import json

import pytest

from kalamos import Thresholds, convert
from kalamos.backends import REGISTRY
from kalamos.backends.base import Backend
from kalamos.recover import MARKER
from kalamos.reference import text_layer
from kalamos.text import tokens


def words(text):
    return set(tokens(text, markdown=True))


def test_text_layer_alone_converts_every_page(one_column):
    doc = convert(one_column, backends=["textlayer"])
    rep = doc.report()
    assert rep["pages"] == 3 and rep["passed"] == 3 and rep["failed"] == 0
    md = doc.markdown()
    for page in text_layer(one_column):
        assert words(page) <= words(md)
    assert "<!-- page 1 -->" in md and "<!-- page 3 -->" in md
    assert "<!-- page" not in doc.markdown(page_markers=False)


def test_good_first_backend_settles_every_page(one_column, fake):
    good = fake("good", lambda p, ref: "# Page %d\n\n%s" % (p, ref))
    doc = convert(one_column, backends=[good])
    assert [r.chosen.backend for r in doc.pages] == ["good"] * 3
    assert good.calls == [[1, 2, 3]]


def test_failing_pages_fall_back_to_the_next_backend_only(one_column, fake):
    # The first backend loses half of page 2; only page 2 should be retried.
    def lossy(p, ref):
        return ref[: len(ref) // 2] if p == 2 else ref
    first = fake("first", lossy)
    second = fake("second", lambda p, ref: ref)
    doc = convert(one_column, backends=[first, second], recover=False)
    assert second.calls == [[2]]
    assert [r.chosen.backend for r in doc.pages] == ["first", "second", "first"]
    page2 = doc.report()["page_results"][1]
    assert [a["backend"] for a in page2["attempts"]] == ["first", "second"]
    assert not page2["attempts"][0]["passed"] and page2["attempts"][1]["passed"]


def test_crashing_backend_does_not_lose_the_document(one_column, fake):
    boom = fake("boom", None, crash=True)
    doc = convert(one_column, backends=[boom])
    assert all(r.chosen.backend == "textlayer" for r in doc.pages)
    first = doc.report()["page_results"][0]["attempts"][0]
    assert first["backend"] == "boom" and "model exploded" in first["error"]


def test_page_missing_from_output_goes_to_the_next_backend(one_column, fake):
    gappy = fake("gappy", lambda p, ref: None if p == 3 else ref)
    doc = convert(one_column, backends=[gappy])
    assert [r.chosen.backend for r in doc.pages] == ["gappy", "gappy", "textlayer"]


def test_interleaved_columns_are_caught_and_replaced(two_column, fake):
    def across(p, ref):
        # Read straight across: alternate lines of the two halves.
        lines = [l for l in ref.splitlines() if l.strip()]
        half = len(lines) // 2
        mixed = [x for pair in zip(lines[:half], lines[half:]) for x in pair]
        return "\n".join(mixed)
    bad = fake("across", across)
    doc = convert(two_column, backends=[bad])
    attempt = doc.report()["page_results"][0]["attempts"][0]
    assert any("reading order" in p for p in attempt["problems"])
    assert doc.pages[0].chosen.backend == "textlayer"


def test_dropped_figure_text_is_recovered(with_figure, fake):
    def no_figure(p, ref):
        return "\n".join(l for l in ref.splitlines()
                         if not any(k in l for k in ("Responses", "Daily", "Weekly")))
    eng = fake("engine", no_figure)
    doc = convert(with_figure, backends=[eng])
    page = doc.pages[0]
    assert page.chosen.backend == "engine" and page.chosen.recovered == 3
    md = doc.markdown()
    assert MARKER in md and "33,662" in md and "50.6" in md
    assert doc.report()["page_results"][0]["attempts"][0]["recovered_lines"] == 3
    # The engine lost numbers, so it did not pass; the report must say the
    # page was completed from the text layer, not that it passed.
    assert page.status == "recovered" and doc.report()["recovered"] == 1


def test_a_changed_value_is_never_recovered(with_figure, fake):
    """Recovery appends lost lines; it cannot undo a changed value, so the
    page falls back to the text layer."""
    eng = fake("engine", lambda p, ref: ref.replace("50.6", "56.0"))
    doc = convert(with_figure, backends=[eng])
    assert doc.pages[0].chosen.backend == "textlayer"
    assert "56.0" not in doc.markdown()


def test_a_clean_pass_beats_an_earlier_recovered_attempt(with_figure, fake):
    def no_figure(p, ref):
        return "\n".join(l for l in ref.splitlines() if "Responses" not in l)
    lossy = fake("lossy", no_figure)
    clean = fake("clean", lambda p, ref: ref)
    doc = convert(with_figure, backends=[lossy, clean])
    assert doc.pages[0].chosen.backend == "clean" and doc.pages[0].status == "passed"


def test_recovery_can_be_switched_off(with_figure, fake):
    def no_figure(p, ref):
        return "\n".join(l for l in ref.splitlines() if "Responses" not in l)
    doc = convert(with_figure, backends=[fake("engine", no_figure)], recover=False)
    assert MARKER not in doc.markdown()


def test_running_headers_and_page_numbers_are_not_recovered(one_column, fake):
    def body_only(p, ref):
        return "\n".join(l for l in ref.splitlines()[1:] if not l.strip().isdigit())
    doc = convert(one_column, backends=[fake("engine", body_only)])
    assert "Proceedings of the Workshop" not in doc.markdown()
    assert all(r.chosen.recovered == 0 for r in doc.pages)


def test_page_without_text_is_unverifiable(mixed, fake):
    eng = fake("engine", lambda p, ref: ref if ref.strip() else "<!-- image -->")
    rep = convert(mixed, backends=[eng]).report()
    assert [r["status"] for r in rep["page_results"]] == ["passed", "unverifiable", "passed"]
    assert rep["unverifiable"] == 1


def test_best_attempt_is_kept_when_every_backend_fails(one_column, fake):
    a = fake("a", lambda p, ref: ref[: len(ref) // 3])
    b = fake("b", lambda p, ref: ref[: len(ref) // 2])
    strict = Thresholds(min_coverage=1.01)  # nothing can pass
    doc = convert(one_column, backends=[a, b], thresholds=strict, recover=False)
    assert all(r.status == "failed" for r in doc.pages)
    # The text layer has the highest coverage, so it is chosen.
    assert all(r.chosen.backend == "textlayer" for r in doc.pages)


def test_page_subset(one_column):
    doc = convert(one_column, backends=["textlayer"], pages=[2, 3])
    assert [r.page for r in doc.pages] == [2, 3]
    with pytest.raises(ValueError):
        convert(one_column, backends=["textlayer"], pages=[9])


def test_unknown_backend_is_an_error(one_column):
    with pytest.raises(ValueError, match="unknown backend"):
        convert(one_column, backends=["nope"])


def test_unavailable_backend_is_skipped_and_reported(one_column):
    class Missing(Backend):
        name, extra = "missing", "missing"

        @classmethod
        def available(cls):
            return False

        def convert(self, pdf, pages):
            raise AssertionError("must not run")

    doc = convert(one_column, backends=["missing"], registry={**REGISTRY, "missing": Missing})
    assert "missing" in doc.report()["backends_skipped"]
    assert all(r.chosen.backend == "textlayer" for r in doc.pages)


def test_report_is_json_serialisable_and_written(one_column, tmp_path):
    doc = convert(one_column, backends=["textlayer"])
    out = tmp_path / "r.json"
    doc.write_report(out)
    rep = json.loads(out.read_text())
    assert rep["pdf"] == "one_column.pdf" and rep["backends_used"] == {"textlayer": 3}


def test_a_passed_page_gets_no_recovered_text(tmp_path, fake):
    """Seen on olmOCR-Bench: a page that passes has every number and most words,
    and the lines still missing were running heads, figure labels and formula
    fragments that the engine left out on purpose; appending them damaged it."""
    from fpdf import FPDF
    from conftest import sentences
    pdf = FPDF(format="A4"); pdf.set_auto_page_break(False); pdf.set_font("Helvetica", size=10)
    pdf.add_page(); pdf.set_xy(20, 20)
    pdf.multi_cell(170, 5, " ".join(sentences(14, seed=41)))
    pdf.set_xy(20, 150); pdf.cell(170, 5, "Strategic Management Journal Elgar Online access")
    path = tmp_path / "label.pdf"; pdf.output(str(path))
    eng = fake("engine", lambda p, ref: "\n".join(l for l in ref.splitlines() if "Elgar" not in l))
    doc = convert(path, backends=[eng])
    page = doc.pages[0]
    assert page.status == "passed" and page.chosen.backend == "engine"
    assert MARKER not in doc.markdown() and page.chosen.recovered == 0
