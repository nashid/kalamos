"""Put back text that a backend dropped, taken from the PDF text layer.

Layout backends treat a chart or diagram as a picture and drop the words drawn
inside it: axis labels, legends, response counts. Those words are still in the
text layer. A line of the text layer whose words are mostly absent from the
converted page is appended to that page in a marked block, so nothing the PDF
states is lost. Running headers and footers, which repeat across pages, and
bare page numbers are left out.
"""
from __future__ import annotations

import re
from collections import Counter

from .text import bag, tokens

MARKER = "<!-- kalamos: recovered from the PDF text layer -->"
_DIGITS = re.compile(r"\d+")


def _line_key(line: str) -> str:
    return _DIGITS.sub("#", " ".join(tokens(line)))


def repeated_lines(reference_pages: list[str], min_pages: int = 3) -> set[str]:
    """Lines that recur on several pages, such as running headers and footers."""
    seen: Counter = Counter()
    for page in reference_pages:
        seen.update({_line_key(l) for l in page.splitlines() if l.strip()})
    need = max(min_pages, len(reference_pages) // 2 + 1) if len(reference_pages) >= min_pages else 10**9
    return {k for k, n in seen.items() if n >= need and k}


def is_furniture(line: str, skip: set[str]) -> bool:
    """A running header or footer, or a line holding only a page number."""
    toks = tokens(line)
    return bool(toks) and (_line_key(line) in skip or all(t.isdigit() for t in toks))


def body_text(reference: str, skip: set[str]) -> str:
    """The page without its running headers, footers and page numbers."""
    return "\n".join(l for l in reference.splitlines() if not is_furniture(l, skip))


def missing_lines(reference: str, markdown: str, skip: set[str] = frozenset(),
                  min_missing: float = 0.6) -> list[str]:
    have = bag(tokens(markdown, markdown=True))
    used: Counter = Counter()
    out = []
    for line in reference.splitlines():
        toks = tokens(line)
        if len(toks) < 2 or _line_key(line) in skip or all(t.isdigit() for t in toks):
            continue
        absent = 0
        for t in toks:
            used[t] += 1
            if used[t] > have[t]:
                absent += 1
        if absent / len(toks) >= min_missing:
            out.append(line.strip())
    return out


def append_recovered(markdown: str, lines: list[str]) -> str:
    if not lines:
        return markdown
    block = "\n".join("> " + l for l in lines)
    return (markdown.rstrip() + "\n\n" + MARKER + "\n" + block).strip()
