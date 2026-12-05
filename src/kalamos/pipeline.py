"""Convert a PDF page by page, verify every page and fall back when one fails.

For each backend in order of preference, the pages still pending are converted,
cleaned and scored against the text layer, and only then completed with any
text that the backend dropped. A
page that passes is settled; the rest go to the next backend. A page that no
backend passes takes the best attempt, ranked by coverage and then order, and is
marked as failed in the report. The text layer is the last resort, so every page
receives the words that its PDF stores.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

from . import __version__
from .backends import REGISTRY, Backend, BackendUnavailable
from .checks import PageScore, Thresholds, score_page
from .garble import garbled, without_garbled_lines
from .text import tokens
from .postprocess import clean
from .recover import append_recovered, body_text, missing_lines, repeated_lines
from .reference import text_layer

DEFAULT_BACKENDS = ("docling", "marker", "mineru")


@dataclass
class Attempt:
    backend: str
    markdown: str = ""
    score: PageScore | None = None
    recovered: int = 0
    error: str | None = None

    def rank(self) -> tuple:
        s = self.score
        if s is None:
            return (0, -1.0, -1.0)
        return (int(s.passed), s.coverage if s.coverage is not None else 1.0,
                s.order if s.order is not None else 1.0)

    def as_dict(self) -> dict:
        d = {"backend": self.backend, "recovered_lines": self.recovered}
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

    @property
    def status(self) -> str:
        s = self.chosen.score
        if s is None or not s.passed:
            return "failed"
        return "passed" if s.verifiable else "unverifiable"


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
            "unverifiable": status.count("unverifiable"),
            "failed": status.count("failed"),
            "backends_used": used,
            "backends_skipped": self.skipped,
            "page_results": [
                {"page": r.page, "status": r.status, "chosen": r.chosen.backend,
                 "attempts": [a.as_dict() for a in r.attempts]}
                for r in self.pages],
        }

    def write_report(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.report(), indent=2) + "\n", encoding="utf-8")


def _attempt(name: str, md: str, page: int, reference: list[str], skip: set[str],
             thresholds: Thresholds, recover: bool, junk: bool = False) -> Attempt:
    md = clean(md)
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
                       body=body_text(reference[page - 1], skip))
    lines = missing_lines(reference[page - 1], md, skip) if recover else []
    return Attempt(name, append_recovered(md, lines), score, len(lines))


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
            a = _attempt(backend.name, out[p], p, reference, skip, thresholds, recover,
                         junk=p in junk)
            attempts[p].append(a)
            if not (a.score and a.score.passed):
                still.append(p)
        pending = still

    results = []
    for p in wanted:
        tried = attempts[p]
        best = max(tried, key=Attempt.rank) if tried else Attempt("none", error="no backend ran")
        results.append(PageResult(p, best, tried))
    return Document(pdf, results, skipped)
