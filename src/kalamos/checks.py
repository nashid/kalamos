"""Checks that score a converted page against the text layer of the PDF.

Each failure that these checks look for has been seen in a widely used
converter: columns read across the page, words run together, text inside
figures dropped, blocks moved out of order, images embedded as base64.
"""
from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass, field

from .text import bag, strip_math, tokens

SHINGLE = 4
RUN_TOGETHER_LEN = 25
_BASE64_IMAGE = re.compile(r"data:image/[a-z]+;base64,")


@dataclass(frozen=True)
class Thresholds:
    min_coverage: float = 0.85
    min_precision: float = 0.85
    min_order: float = 0.80
    max_run_together: float = 0.02
    min_reference_words: int = 20


@dataclass
class PageScore:
    page: int
    reference_words: int
    output_words: int
    coverage: float | None
    precision: float | None
    order: float | None
    run_together: float
    base64_images: int
    missing: list[str] = field(default_factory=list)
    missing_numbers: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def verifiable(self) -> bool:
        return self.coverage is not None

    @property
    def passed(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict:
        return {
            "page": self.page,
            "reference_words": self.reference_words,
            "output_words": self.output_words,
            "coverage": None if self.coverage is None else round(self.coverage, 4),
            "precision": None if self.precision is None else round(self.precision, 4),
            "order": None if self.order is None else round(self.order, 4),
            "run_together": round(self.run_together, 4),
            "base64_images": self.base64_images,
            "verifiable": self.verifiable,
            "passed": self.passed,
            "problems": self.problems,
            "missing_sample": self.missing[:20],
            "missing_numbers": self.missing_numbers[:20],
        }


def coverage(ref: list[str], out: list[str]) -> float:
    """Share of reference words, counted with multiplicity, found in the output."""
    if not ref:
        return 1.0
    rb, ob = bag(ref), bag(out)
    return sum(min(n, ob[w]) for w, n in rb.items()) / len(ref)


def precision(ref: list[str], out: list[str]) -> float:
    """Share of output words, counted with multiplicity, that the page contains.

    Low precision means duplicated blocks or text that is not on the page.
    """
    if not out:
        return 1.0
    rb, ob = bag(ref), bag(out)
    return sum(min(n, rb[w]) for w, n in ob.items()) / len(out)


def order(ref: list[str], out: list[str]) -> float | None:
    """Agreement of word order between reference and output, from 0 to 1.

    Runs of SHINGLE words that occur exactly once in both texts serve as
    anchors. The score is the longest run of anchors that appear in the same
    order in both, over the anchors found in the output, so lost text lowers
    coverage but not order. Columns read across the page break most
    anchors apart; a block moved out of place lowers the score in proportion to
    its size. Returns None when too few anchors exist to judge.
    """
    def grams(t):
        return [tuple(t[i:i + SHINGLE]) for i in range(len(t) - SHINGLE + 1)]

    rg, og = grams(ref), grams(out)
    rcount, ocount = bag(rg), bag(og)
    opos = {g: i for i, g in enumerate(og) if ocount[g] == 1}
    seq = [opos[g] for g in rg if rcount[g] == 1 and g in opos]
    if len(seq) < 5:
        return None
    tails: list[int] = []
    for x in seq:
        k = bisect_left(tails, x)
        if k == len(tails):
            tails.append(x)
        else:
            tails[k] = x
    return len(tails) / len(seq)


def run_together(md: str) -> float:
    words = md.split()
    if not words:
        return 0.0
    long = [w for w in words
            if len(w) > RUN_TOGETHER_LEN and w.isalpha()]
    return len(long) / len(words)


def missing_words(ref: list[str], out: list[str]) -> list[str]:
    ob = bag(out)
    seen, miss = bag([]), []
    for w in ref:
        seen[w] += 1
        if seen[w] > ob[w] and len(w) > 2:
            miss.append(w)
    return miss


# Numeric literals: thousands-grouped numbers, decimals, and integers of four
# or more digits. Shorter integers are page numbers, list indices and section
# numbers, which word coverage already counts. Adapted from verifier.py in
# pdfmux (https://github.com/NameetP/pdfmux, commit ff8c406, MIT License,
# Copyright (c) 2026 Nameet Potnis); kalamos fails the page on any loss and
# reads numbers inside LaTeX.
_NUMBER = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{4,})(?![\w]|\.\d)")


def _canonical_number(raw: str) -> str:
    """1,348,243,150.00 and 1348243150 are the same value."""
    s = raw.replace(",", "")
    whole, _, frac = s.partition(".")
    whole = whole.lstrip("0") or "0"
    frac = frac.rstrip("0")
    return "%s.%s" % (whole, frac) if frac else whole


_MATH_SPAN = re.compile(r"\$\$.+?\$\$|\$[^$]+\$|\\\(.+?\\\)|\\\[.+?\\\]", re.S)
_SPACED_DIGITS = re.compile(r"(?<=[\d.,])\s+(?=[\d.,])")


def _join_math_digits(text: str) -> str:
    """Inside LaTeX, OCR models space out digits ($0 . 0 5$); join them there
    and only there, so two values in prose never merge."""
    return _MATH_SPAN.sub(lambda m: _SPACED_DIGITS.sub("", m.group(0)), text)


def _is_year(raw: str) -> bool:
    return len(raw) == 4 and raw.isdigit() and 1900 <= int(raw) <= 2099


def numbers(text: str):
    """Canonical values, with years left out: they are dates in headers and
    citations, which word coverage already counts."""
    from collections import Counter
    return Counter(_canonical_number(m.group(0)) for m in _NUMBER.finditer(text)
                   if not _is_year(m.group(0)))


def missing_numbers(reference: str, markdown: str) -> list[str]:
    """Values on the page that the output has fewer times, or not at all."""
    ref, out = numbers(reference), numbers(_join_math_digits(markdown))
    return sorted(v for v, n in ref.items() if out[v] < n)


def score_page(page: int, reference: str, markdown: str,
               thresholds: Thresholds = Thresholds(), body: str | None = None,
               check_numbers: bool = True) -> PageScore:
    """Score one converted page.

    ``body`` is the page without running headers, footers and page numbers,
    which converters drop on purpose; coverage and order are measured against
    it. Precision is measured against the whole page, so keeping a header is not
    counted as invented text either.
    """
    whole = tokens(reference)
    ref = tokens(body) if body is not None else whole
    out = tokens(markdown, markdown=True)
    b64 = len(_BASE64_IMAGE.findall(markdown))
    rt = run_together(markdown)
    s = PageScore(page=page, reference_words=len(ref), output_words=len(out),
                  coverage=None, precision=None, order=None, run_together=rt,
                  base64_images=b64)
    if b64:
        s.problems.append("base64 images in output")
    if rt > thresholds.max_run_together:
        s.problems.append("words run together (%.1f%% of tokens)" % (100 * rt))
    if len(ref) < thresholds.min_reference_words:
        # A scanned page or a page of figures: nothing to check against.
        if not out and len(ref) > 0:
            s.problems.append("empty output")
        return s
    s.coverage = coverage(ref, out)
    s.precision = precision(whole, tokens(strip_math(markdown), markdown=True))
    s.order = order(ref, out)
    s.missing = missing_words(ref, out)
    if s.coverage < thresholds.min_coverage:
        s.problems.append("text lost (coverage %.1f%%)" % (100 * s.coverage))
    if s.precision < thresholds.min_precision:
        s.problems.append("text not on the page, or duplicated (precision %.1f%%)"
                          % (100 * s.precision))
    if s.order is not None and s.order < thresholds.min_order:
        s.problems.append("reading order differs (order %.1f%%)" % (100 * s.order))
    if check_numbers:
        s.missing_numbers = missing_numbers(body if body is not None else reference, markdown)
        if s.missing_numbers:
            s.problems.append("numbers lost or changed: %s" % ", ".join(s.missing_numbers[:5]))
    return s
