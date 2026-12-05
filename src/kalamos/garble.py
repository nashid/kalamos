"""Detect a garbled PDF text layer.

Adapted from ``score_text_garble`` in marker (marker/builders/line.py, commit
c4423ce), Copyright Datalab, licensed under the Apache License 2.0; see NOTICE.
Changes: hyphenation markers that PDF producers leave in the text (U+0002,
U+00AD, U+FFFE) are removed before the control-character test; URLs and DOIs
are removed before the token tests; the glued-ligature test is limited to the
letter pairs that ligatures produce (ff, fi, fl, ffi, ffl), so model names such
as RoBERTa no longer match; every test needs a share of the page rather than
two or three hits; parentheses and quotes no longer count as intraword
punctuation, so code listings pass, and neither do a colon or an ampersand
between capitals (Q&A, V&V); hexadecimal identifiers are exempt; and the tests run line by line, so one
figure with a broken font encoding on a page of clean prose drops out of the
reference instead of condemning the page.
"""
from __future__ import annotations

import re

_HYPHEN_MARKS = re.compile("[\u0002­￾]")
_URL = re.compile(r"(?:https?://|www\.|doi:|10\.\d{4,}/)\S*", re.I)
_C0_CONTROL = re.compile(r"[\x01-\x08\x0b\x0e-\x1f]")
_PUA_REPLACEMENT = re.compile(r"[-�]")
# Shifted glyph codes: digit + uppercase in a prose word ("4HE", "7HAT").
_SHIFTED_GLYPH = re.compile(r"\b[0-9][A-Z]{2,}\b")
# Ligatures decoded as capitals inside a lowercase word ("diFFerent").
_GLUED_LIGATURE = re.compile(r"[a-z](?:FFI|FFL|FF|FI|FL)[a-z]")
_INTRAWORD_PUNCT = re.compile(
    r'[A-Za-z][;`~^<>|\\«»•!][A-Za-z]|[a-z]&[A-Za-z]|[A-Za-z]&[a-z]|(?:[A-Za-z][0-9]){2,}[A-Za-z]|[A-Za-z][0-9][a-z]{3,}')
# Hexadecimal identifiers (commit hashes, UUIDs) are not damage.
_HEX = re.compile(r"^[0-9a-f.\-]{6,}$")
_CONSONANT_CLUSTER = re.compile(r"[bcdfghjklmnpqrstvwxz]{6,}", re.I)
_MOJIBAKE = re.compile(r"(?:Ã[\x80-\xbf©¨ª«¬­®¯°±²³´µ¶·¸¹º»¼½¾¿]|Â[\x80-\xbf°±²³´µ¶·¸¹º»¼½¾¿]|â€)")


def _clean(text: str) -> str:
    return _URL.sub(" ", _HYPHEN_MARKS.sub("", text))


def garbled_line(line: str) -> bool:
    """True when one line of the text layer is junk."""
    text = _clean(line)
    n = len(text.strip())
    if n == 0:
        return False
    c0 = len(_C0_CONTROL.findall(text))
    if c0 >= 2 and c0 / n >= 0.05:
        return True
    if len(_PUA_REPLACEMENT.findall(text)) / n >= 0.1:
        return True
    alpha = [t for t in text.split() if any(c.isalpha() for c in t)]
    need = max(2, 0.1 * len(alpha))
    if len(_SHIFTED_GLYPH.findall(text)) >= need or len(_GLUED_LIGATURE.findall(text)) >= need:
        return True
    if alpha:
        bad = sum(1 for t in alpha if not _HEX.match(t) and (
            _INTRAWORD_PUNCT.search(t) or _CONSONANT_CLUSTER.search(t) or _MOJIBAKE.search(t)))
        if bad >= 1 and bad / len(alpha) >= 0.3:
            return True
    return False


def garbled_lines(text: str) -> list[str]:
    return [l for l in text.splitlines() if garbled_line(l)]


def without_garbled_lines(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not garbled_line(l))


def garbled(text: str) -> bool:
    """True when most of a page's text layer is junk, although the page may
    render fine. A few junk lines, such as one figure with a broken font, do
    not make the page garbled; see :func:`garbled_lines`."""
    words = junk = 0
    for line in text.splitlines():
        n = len(line.split())
        words += n
        if garbled_line(line):
            junk += n
    return words > 0 and junk / words >= 0.5
