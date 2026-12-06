"""Command line: kalamos convert | check | backends."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import __version__
from .backends import REGISTRY
from .checks import Thresholds, score_page
from .pipeline import DEFAULT_BACKENDS, convert
from .reference import text_layer

_PAGE_MARK = re.compile(r"<!-- page (\d+) -->")


def _thresholds(a) -> Thresholds:
    return Thresholds(min_coverage=a.min_coverage, min_order=a.min_order,
                      max_run_together=a.max_run_together)


class UsageError(Exception):
    """A mistake in the command line, reported without a traceback."""


def _pages(spec: str | None) -> list[int] | None:
    """Parse "1-3,7" into page numbers; reject anything else outright."""
    if spec is None:
        return None
    out: list[int] = []
    for part in spec.split(","):
        a, dash, b = part.strip().partition("-")
        if not a.isdigit() or (dash and not b.isdigit()):
            raise UsageError("bad page range %r; use forms like 2 or 1-3,7" % spec)
        first, last = int(a), int(b) if dash else int(a)
        if first < 1 or last < first:
            raise UsageError("bad page range %r: pages start at 1 and ranges go up" % spec)
        out.extend(range(first, last + 1))
    return out


def cmd_convert(a) -> int:
    doc = convert(a.pdf, backends=[b for b in a.backends.split(",") if b],
                  thresholds=_thresholds(a), recover=not a.no_recover, pages=_pages(a.pages))
    md = doc.markdown(page_markers=not a.no_page_markers)
    if a.output:
        Path(a.output).write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)
    rep = doc.report()
    if a.report:
        doc.write_report(a.report)
    print("kalamos: %d pages, %d passed, %d recovered from the text layer, %d cross-checked against OCR, %d unverifiable, %d failed; backends used %s"
          % (rep["pages"], rep["passed"], rep["recovered"], rep["cross_checked"], rep["unverifiable"], rep["failed"],
             json.dumps(rep["backends_used"])), file=sys.stderr)
    for name, why in rep["backends_skipped"].items():
        print("kalamos: skipped %s: %s" % (name, why), file=sys.stderr)
    return 2 if a.strict and rep["failed"] else 0


def cmd_check(a) -> int:
    reference = text_layer(a.pdf)
    md = Path(a.markdown).read_text(encoding="utf-8")
    pieces = _PAGE_MARK.split(md)
    if len(pieces) > 1:
        pages = {int(pieces[i]): pieces[i + 1] for i in range(1, len(pieces) - 1, 2)}
        scores = [score_page(p, reference[p - 1], text, _thresholds(a))
                  for p, text in sorted(pages.items()) if 0 < p <= len(reference)]
    else:
        scores = [score_page(0, "\n".join(reference), md, _thresholds(a))]
    result = {"pdf": Path(a.pdf).name, "markdown": Path(a.markdown).name,
              "pages": [s.as_dict() for s in scores],
              "failed": sum(not s.passed for s in scores)}
    print(json.dumps(result, indent=2))
    return 2 if result["failed"] else 0


def cmd_backends(a) -> int:
    for name, cls in REGISTRY.items():
        print("%-10s %s" % (name, "available" if cls.available() else "not installed"))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kalamos", description=__doc__)
    p.add_argument("--version", action="version", version="kalamos " + __version__)
    sub = p.add_subparsers(dest="command", required=True)

    def thresholds(sp):
        d = Thresholds()
        sp.add_argument("--min-coverage", type=float, default=d.min_coverage)
        sp.add_argument("--min-order", type=float, default=d.min_order)
        sp.add_argument("--max-run-together", type=float, default=d.max_run_together)

    c = sub.add_parser("convert", help="convert a PDF to markdown, checking every page")
    c.add_argument("pdf")
    c.add_argument("-o", "--output", help="markdown file (default: standard output)")
    c.add_argument("-b", "--backends", default=",".join(DEFAULT_BACKENDS),
                   help="comma-separated order of preference (default: %(default)s)")
    c.add_argument("-p", "--pages", help="1-based pages, as in 1-3,7")
    c.add_argument("--report", help="write the per-page JSON report here")
    c.add_argument("--no-recover", action="store_true", help="do not put back dropped text")
    c.add_argument("--no-page-markers", action="store_true")
    c.add_argument("--strict", action="store_true", help="exit 2 if any page fails its checks")
    thresholds(c)
    c.set_defaults(func=cmd_convert)

    k = sub.add_parser("check", help="score an existing markdown file against its PDF")
    k.add_argument("pdf")
    k.add_argument("markdown")
    thresholds(k)
    k.set_defaults(func=cmd_check)

    b = sub.add_parser("backends", help="list backends and whether each is installed")
    b.set_defaults(func=cmd_backends)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        if hasattr(a, "pdf") and not Path(a.pdf).is_file():
            raise UsageError("no such file: %s" % a.pdf)
        return a.func(a)
    except UsageError as exc:
        print("kalamos: error: %s" % exc, file=sys.stderr)
        return 1
    except ValueError as exc:  # unknown backend, page out of range
        print("kalamos: error: %s" % exc, file=sys.stderr)
        return 1
    except Exception as exc:  # e.g. a file that is not a PDF
        name = getattr(a, "pdf", "")
        print("kalamos: error: cannot read %s: %s: %s" % (name, type(exc).__name__, exc),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
