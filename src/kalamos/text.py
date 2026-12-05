"""Tokenizing shared by the reference text layer and the converted markdown."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

_HYPHEN_BREAK = re.compile(r"(\w)-\s*\n\s*(\w)")
# Markers that PDF producers leave where a word was hyphenated: U+0002 (seen in
# Elsevier PDFs), the soft hyphen, and pdfium's U+FFFE.
_HYPHEN_MARK = re.compile("(\\w)[\u0002\u00ad\ufffe]\\s*(\\w)")
_TOKEN = re.compile(r"[^\W_]+")
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\(data:[^)]*\)")
_MD_LINK = re.compile(r"\]\([^)]*\)")
_HTML_TAG = re.compile(r"<[^>]+>")
_LATEX_CMD = re.compile(r"\\[A-Za-z]+")
_MATH = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)|(?<![\w$])\$[^$\n]+?\$(?![\w$])", re.S)


def normalize(text: str) -> str:
    """NFKC fold (which also splits ligatures), lower case, and rejoin words
    hyphenated across a line break."""
    text = _HYPHEN_MARK.sub(r"\1\2", text)
    text = unicodedata.normalize("NFKC", text)
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    return text.casefold()


def strip_math(md: str) -> str:
    """Remove math spans, whose LaTeX source has no counterpart in the text layer."""
    return _MATH.sub(" ", md)


def strip_markdown(md: str) -> str:
    md = _MD_IMAGE.sub(" ", md)
    md = _LATEX_CMD.sub(" ", md)
    md = _MD_LINK.sub("] ", md)
    md = _HTML_TAG.sub(" ", md)
    return md


def tokens(text: str, markdown: bool = False) -> list[str]:
    if markdown:
        text = strip_markdown(text)
    return _TOKEN.findall(normalize(text))


def bag(toks: list[str]) -> Counter:
    return Counter(toks)
