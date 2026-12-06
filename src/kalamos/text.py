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


_GREEK = {n: chr(c) for n, c in [
    ("alpha", 0x3B1), ("beta", 0x3B2), ("gamma", 0x3B3), ("delta", 0x3B4), ("epsilon", 0x3B5),
    ("varepsilon", 0x3B5), ("zeta", 0x3B6), ("eta", 0x3B7), ("theta", 0x3B8), ("vartheta", 0x3D1),
    ("iota", 0x3B9), ("kappa", 0x3BA), ("lambda", 0x3BB), ("mu", 0x3BC), ("nu", 0x3BD),
    ("xi", 0x3BE), ("pi", 0x3C0), ("varpi", 0x3D6), ("rho", 0x3C1), ("varrho", 0x3F1),
    ("sigma", 0x3C3), ("varsigma", 0x3C2), ("tau", 0x3C4), ("upsilon", 0x3C5), ("phi", 0x3C6),
    ("varphi", 0x3C6), ("chi", 0x3C7), ("psi", 0x3C8), ("omega", 0x3C9), ("Gamma", 0x393),
    ("Delta", 0x394), ("Theta", 0x398), ("Lambda", 0x39B), ("Xi", 0x39E), ("Pi", 0x3A0),
    ("Sigma", 0x3A3), ("Upsilon", 0x3A5), ("Phi", 0x3A6), ("Psi", 0x3A8), ("Omega", 0x3A9),
    ("ell", 0x2113), ("partial", 0x2202), ("nabla", 0x2207), ("infty", 0x221E)]}
_TEXT_ARG = re.compile(r"\\(?:text|textrm|textit|textbf|mbox|operatorname)\s*\{([^{}]*)\}")
_SYMBOL = re.compile(r"\\([A-Za-z]+)")
_SPACING = re.compile(r"\\[,;:! ]|~")


def render_math(md: str) -> str:
    """Write each math span as the characters a PDF prints for it.

    Subscripts and superscripts are joined to their base, as the text layer
    joins them, Greek letters become characters, and other commands are
    removed. Words inside text commands keep their spaces."""
    def one(m: re.Match) -> str:
        body = m.group(0).strip("$")
        if body.startswith("\\[") or body.startswith("\\("):
            body = body[2:-2]
        words = []
        body = _TEXT_ARG.sub(lambda t: (words.append(t.group(1)), " \x00%d " % (len(words) - 1))[1], body)
        body = _SPACING.sub(" ", body)
        body = _SYMBOL.sub(lambda c: _GREEK.get(c.group(1), "\x01" if c.group(1) in _SPACED else ""), body)
        body = re.sub(r"[\s{}^_]+", "", body.replace("\x00", " \x00"))
        body = re.sub(r"\x00(\d+)", lambda t: " %s " % words[int(t.group(1))], body)
        return " " + body.replace("\x01", " ") + " "
    return _MATH.sub(one, md)


# Commands that separate the symbols around them, as an operator does.
_SPACED = {"quad", "qquad", "dots", "ldots", "cdots", "cdot", "times", "pm", "mp", "in",
           "subseteq", "subset", "cup", "cap", "le", "leq", "ge", "geq", "neq", "approx",
           "sim", "to", "rightarrow", "leftarrow", "mid", "forall", "exists", "sum", "prod",
           "int", "frac", "sqrt", "left", "right", "big", "Big", "cong", "equiv", "wedge", "vee",
           "otimes", "oplus", "circ", "log", "exp", "sin", "cos", "max", "min", "lim", "det"}


def strip_markdown(md: str) -> str:
    md = _MD_IMAGE.sub(" ", md)
    md = _LATEX_CMD.sub(" ", md)
    md = _MD_LINK.sub("] ", md)
    md = _HTML_TAG.sub(" ", md)
    return md


# Where digits meet letters, or Greek meets Latin, a text layer may or may not
# put a space (t1ξ1 against t1 ξ1), so tokens are split at those points.
_ATOM = re.compile(r"\d+|[\u0370-\u03ff\u1f00-\u1fff]+|[^\W\d_\u0370-\u03ff\u1f00-\u1fff]+")


def _atoms(tok: str) -> list[str]:
    if tok.isalpha() and not any("\u0370" <= ch <= "\u03ff" for ch in tok) or tok.isdigit():
        return [tok]
    return _ATOM.findall(tok) or [tok]


def tokens(text: str, markdown: bool = False) -> list[str]:
    if markdown:
        text = strip_markdown(render_math(text))
    return [a for t in _TOKEN.findall(normalize(text)) for a in _atoms(t)]


def bag(toks: list[str]) -> Counter:
    return Counter(toks)
