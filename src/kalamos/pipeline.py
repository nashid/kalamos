"""Convert a PDF page by page, verify every page and fall back when one fails.

For each backend in order of preference, the pages still pending are converted,
cleaned and scored against the text layer, and only then completed with any
text that the backend dropped. A
page that passes is settled; the rest go to the next backend. A page that no
backend passes takes the best attempt, ranked by coverage and then order, and is
marked as failed in the report. The text layer is the last resort, so every page
receives the words that its PDF stores.

A page with no text layer (a scan) is checked against an independent OCR
reading instead, when Tesseract is installed. Such a page can at best be
cross-checked, and nothing is recovered into it from the OCR reading.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

from . import __version__
from .backends import REGISTRY, Backend, BackendUnavailable
from .checks import PageScore, Thresholds, missing_numbers, score_page
from . import ocr
from .garble import garbled, without_garbled_lines
from .text import tokens
from .postprocess import clean
from .recover import append_recovered, body_text, missing_lines, repeated_lines
from .reference import embedded_ocr_pages, text_layer

DEFAULT_BACKENDS = ("mineru", "marker", "docling")


@dataclass
class Attempt:
    backend: str
    markdown: str = ""
    score: PageScore | None = None
    recovered: int = 0
    error: str | None = None
    #: The output lost numbers, and the recovered lines put every one back.
    repaired: bool = False

    def rank(self) -> tuple:
        """A clean pass by an engine first, then an engine output completed
        from the text layer, then the text layer itself, then failures."""
        s = self.score
        if s is None:
            return (0, -1.0, -1.0)
        if s.passed:
            tier = 1 if self.backend == "textlayer" else 3
        else:
            tier = 2 if self.repaired else 0
        return (tier, s.coverage if s.coverage is not None else 1.0,
                s.order if s.order is not None else 1.0)

    def as_dict(self) -> dict:
        d = {"backend": self.backend, "recovered_lines": self.recovered}
        if self.repaired:
            d["repaired"] = True
        if self.error:
            d["error"] = self.error
        if self.score is not None:
            d.update(self.score.as_dict())
        return d


@dataclass
class PageResult:
    page: int
    chosen: Attempt
    attempts: list[Attempt] = field(default_factory=list)
    reference: str = "text layer"  # or "embedded ocr", "ocr", "none"
    notes: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        s = self.chosen.score
        if self.chosen.repaired:
            return "recovered"
        if s is None or not s.passed:
            return "failed"
        if not s.verifiable:
            return "unverifiable"
        return "passed" if self.reference == "text layer" else "cross-checked"


@dataclass
class Document:
    pdf: Path
    pages: list[PageResult]
    skipped: dict[str, str] = field(default_factory=dict)

    def markdown(self, page_markers: bool = True) -> str:
        parts = []
        for r in self.pages:
            if page_markers:
                parts.append("<!-- page %d -->" % r.page)
            if r.chosen.markdown:
                parts.append(r.chosen.markdown)
        return "\n\n".join(parts) + "\n"

    def report(self) -> dict:
        status = [r.status for r in self.pages]
        used: dict[str, int] = {}
        for r in self.pages:
            used[r.chosen.backend] = used.get(r.chosen.backend, 0) + 1
        return {
            "kalamos": __version__,
            "pdf": self.pdf.name,
            "pages": len(self.pages),
            "passed": status.count("passed"),
            "cross_checked": status.count("cross-checked"),
            "recovered": status.count("recovered"),
            "unverifiable": status.count("unverifiable"),
            "failed": status.count("failed"),
            "backends_used": used,
            "backends_skipped": self.skipped,
            "page_results": [
                {"page": r.page, "status": r.status, "chosen": r.chosen.backend,
                 "reference": r.reference,
                 **({"notes": r.notes} if r.notes else {}),
                 "attempts": [a.as_dict() for a in r.attempts]}
                for r in self.pages],
        }

    def write_report(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.report(), indent=2) + "\n", encoding="utf-8")


def _attempt(name: str, md: str, page: int, reference: list[str], skip: set[str],
             thresholds: Thresholds, recover: bool, junk: bool = False,
             self_check: bool = False, check_numbers: bool = True) -> Attempt:
    md = clean(md)
    if self_check:
        # The output is the reference itself: a match would prove nothing.
        return Attempt(name, md, score_page(page, "", md, thresholds), 0)
    if junk:
        # The text layer is garbled: nothing to check against, nothing to
        # recover, and the text layer itself is no fallback.
        score = score_page(page, "", md, thresholds)
        if name == "textlayer":
            score.problems.append("text layer garbled and no engine read the page")
        elif not tokens(md, markdown=True):
            score.problems.append("empty output")
        elif garbled(md):
            score.problems.append("output garbled")
        return Attempt(name, md, score, 0)
    # The verdict is on the backend's own output. Recovered text is added only
    # afterwards, so it can never turn a lossy conversion into a pass.
    score = score_page(page, reference[page - 1], md, thresholds,
                       body=body_text(reference[page - 1], skip), check_numbers=check_numbers)
    # A page that passed holds every number and most words; the lines it still
    # lacks are mostly running heads and figure labels left out on purpose.
    lines = missing_lines(reference[page - 1], md, skip) if recover and not score.passed else []
    out = append_recovered(md, lines)
    a = Attempt(name, out, score, len(lines))
    numeric_only = score.problems and all(p.startswith("numbers lost") for p in score.problems)
    if lines and numeric_only and not missing_numbers(body_text(reference[page - 1], skip), out):
        a.repaired = True
    return a


def convert(pdf: str | Path, backends: Iterable[str | Backend] = DEFAULT_BACKENDS,
            thresholds: Thresholds = Thresholds(), recover: bool = True,
            pages: Iterable[int] | None = None,
            registry: Mapping[str, type[Backend]] = REGISTRY) -> Document:
    pdf = Path(pdf)
    raw_layer = text_layer(pdf)
    junk = {i + 1 for i, t in enumerate(raw_layer) if garbled(t)}
    # Junk lines (a figure with a broken font, say) are neither required from
    # an engine nor recovered into its output.
    reference = [t if i + 1 in junk else without_garbled_lines(t)
                 for i, t in enumerate(raw_layer)]
    if pages is not None:
        wanted = sorted(set(pages))
        if not wanted:
            raise ValueError("no pages requested")
    else:
        wanted = list(range(1, len(reference) + 1))
    if any(p < 1 or p > len(reference) for p in wanted):
        raise ValueError("page out of range 1 to %d" % len(reference))
    source = {p: "text layer" for p in wanted}
    notes: dict[int, list[str]] = {p: [] for p in wanted}
    embedded = embedded_ocr_pages(pdf)
    for p in wanted:
        if embedded[p - 1] and p not in junk:
            source[p] = "embedded ocr"
            notes[p].append("the text layer is an invisible OCR reading laid over a scan")
            continue
        if p in junk or len(tokens(reference[p - 1])) >= thresholds.min_reference_words:
            continue
        if ocr.tesseract() is None:
            source[p] = "none"
            notes[p].append("no text layer; install tesseract to cross-check this page")
            continue
        try:
            read = without_garbled_lines(ocr.ocr_page(pdf, p))
        except Exception as exc:
            source[p] = "none"
            notes[p].append("no text layer and OCR failed: %s" % exc)
            continue
        if len(tokens(read)) >= thresholds.min_reference_words:
            reference[p - 1] = read
            source[p] = "ocr"
        else:
            source[p] = "none"
    skip = repeated_lines(reference)
    attempts: dict[int, list[Attempt]] = {p: [] for p in wanted}
    pending = list(wanted)
    skipped: dict[str, str] = {}

    chain: list[Backend] = []
    for b in list(backends) + ["textlayer"]:
        if isinstance(b, Backend):
            chain.append(b)
            continue
        if b not in registry:
            raise ValueError("unknown backend %r; known: %s" % (b, ", ".join(sorted(registry))))
        if b == "textlayer" and any(getattr(c, "name", "") == "textlayer" for c in chain):
            continue
        cls = registry[b]
        if not cls.available():
            skipped[b] = "not installed (pip install 'kalamos[%s]')" % cls.extra if cls.extra else "not available"
            continue
        chain.append(cls())

    for backend in chain:
        if not pending:
            break
        try:
            out = backend.convert(pdf, pending)
        except BackendUnavailable as exc:
            skipped[backend.name] = str(exc)
            continue
        except Exception as exc:  # a backend crash must not lose the document
            for p in pending:
                attempts[p].append(Attempt(backend.name, error="%s: %s" % (type(exc).__name__, exc)))
            continue
        still = []
        for p in pending:
            if p not in out:
                attempts[p].append(Attempt(backend.name, error="no output for page"))
                still.append(p)
                continue
            a = _attempt(backend.name, out[p], p, reference, skip, thresholds,
                         recover and source[p] == "text layer", junk=p in junk,
                         self_check=backend.name == "textlayer" and source[p] == "embedded ocr",
                         # OCR misreads digits, so numbers are checked only
                         # against a typeset text layer.
                         check_numbers=source[p] == "text layer")
            attempts[p].append(a)
            if not (a.score and a.score.passed):
                still.append(p)
        pending = still

    results = []
    for p in wanted:
        tried = attempts[p]
        best = max(tried, key=Attempt.rank) if tried else Attempt("none", error="no backend ran")
        results.append(PageResult(p, best, tried, source[p], notes[p]))
    return Document(pdf, results, skipped)
