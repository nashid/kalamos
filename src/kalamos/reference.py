"""The text layer of a PDF, read page by page with pdfium, in reading order.

The text layer is what the PDF itself says is on each page. It rarely loses
words, so it is the yardstick against which a converted page is checked. Its
storage order, however, is whatever the producing software chose: a two-column
page may store the right column first. The text is therefore re-ordered from
the geometry of its text boxes with a recursive XY cut, in the manner of the
reading-order heuristics used by docling and marker.
"""
from __future__ import annotations

import re

import ctypes
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

#: Smallest horizontal gap, in points, that can separate two columns.
GUTTER = 8.0
#: Each side of a column split must be at least this share of the region width.
MIN_COLUMN_SHARE = 0.25


@dataclass(frozen=True)
class Box:
    left: float
    bottom: float
    right: float
    top: float
    text: str


def page_count(pdf: str | Path) -> int:
    doc = pdfium.PdfDocument(str(pdf))
    try:
        return len(doc)
    finally:
        doc.close()


#: pdfium's marker for a word hyphenated across a line break.
_HYPHEN_JOIN = 0xFFFE


def decode_codes(codes: list[int]) -> list[tuple[int, str]]:
    """Turn pdfium character codes into (index, character) pairs.

    pdfium reports a character outside the Basic Multilingual Plane, such as a
    mathematical italic letter, as two UTF-16 halves at consecutive indices.
    The halves are joined into one character at the first index; a lone half
    is dropped.
    """
    out: list[tuple[int, str]] = []
    i = 0
    while i < len(codes):
        c = codes[i]
        if 0xD800 <= c <= 0xDBFF:
            if i + 1 < len(codes) and 0xDC00 <= codes[i + 1] <= 0xDFFF:
                out.append((i, chr(0x10000 + ((c - 0xD800) << 10) + (codes[i + 1] - 0xDC00))))
                i += 2
                continue
        elif not 0xDC00 <= c <= 0xDFFF:
            out.append((i, chr(c) if c else ""))
        i += 1
    return out


def _boxes(textpage, bounds: tuple[float, float, float, float] | None = None) -> list[Box]:
    """Group the characters of a page into line segments.

    Characters are read one by one by index, each with its own box, so every
    character lands in exactly one segment. A segment ends at a line break that
    pdfium reports, and within a line at a gap wide enough to be a column
    gutter or a table cell boundary, or at a jump back to the left. Each
    character is compared with the one before it, so rotated text and
    superscripts, which leave the baseline, do not split a word. A word that
    pdfium marks as hyphenated across lines stays whole, as in its plain text.
    Characters whose centre lies outside ``bounds``, the visible page area, are
    skipped: download stamps and printer headers placed there are never seen by
    a reader or a converter.
    """
    out: list[Box] = []
    chars: list[str] = []
    box = None      # union of the segment's character boxes
    prev = None     # box of the previous visible character
    joined = False  # inside a word that continues on the next line

    def flush():
        nonlocal box, prev
        text = "".join(chars).strip()
        if text and box is not None:
            out.append(Box(*box, text))
        chars.clear()
        box = prev = None

    codes = [pdfium_c.FPDFText_GetUnicode(textpage.raw, i)
             for i in range(textpage.count_chars())]
    for i, c in decode_codes(codes):
        if c == chr(_HYPHEN_JOIN):
            joined = True
            continue
        if c in ("\r", "\n", ""):
            if not joined:
                flush()
            continue
        if c.isspace():
            joined = False
            if chars:
                chars.append(" ")
            continue
        cl, cb, cr, ct = textpage.get_charbox(i)
        if bounds is not None:
            mx, my = (cl + cr) / 2, (cb + ct) / 2
            if not (bounds[0] <= mx <= bounds[2] and bounds[1] <= my <= bounds[3]):
                continue
        if prev is not None and not joined:
            pl, pb, pr, pt = prev
            h = max(ct - cb, pt - pb, 1.0)
            same_line = abs((cb + ct) / 2 - (pb + pt) / 2) <= 0.5 * h
            gap = cl - pr
            if same_line and (gap > max(GUTTER, 1.5 * h) or gap < -3 * h):
                flush()
        box = (cl, cb, cr, ct) if box is None else (
            min(box[0], cl), min(box[1], cb), max(box[2], cr), max(box[3], ct))
        prev = (cl, cb, cr, ct)
        chars.append(c)
    flush()
    return out


def _gutters(boxes: list[Box]) -> list[tuple[float, float]]:
    spans = sorted((b.left, b.right) for b in boxes)
    gaps, reach = [], spans[0][1]
    for left, right in spans[1:]:
        if left - reach >= GUTTER:
            gaps.append((reach, left))
        reach = max(reach, right)
    return sorted(gaps, key=lambda g: g[1] - g[0], reverse=True)


def _column_split(boxes: list[Box]):
    """Split into a left and a right column, or return None.

    A few boxes may cross the gutter without denying it: a title or a download
    stamp running across the page, or a page number standing in the gutter.
    Up to three such boxes, each either at least 60 percent of the region wide
    or narrower than three gutters, are set aside and returned as ``extra``.
    """
    lo = min(b.left for b in boxes)
    width = max(b.right for b in boxes) - lo
    crossers = [b for b in boxes
                if b.right - b.left >= 0.6 * width or b.right - b.left < 3 * GUTTER]
    trials = [([], boxes)]
    if 0 < len(crossers) <= 3 and len(boxes) - len(crossers) > 3:
        trials.append((crossers, [b for b in boxes if b not in crossers]))
    for extra, core in trials:
        if len(core) < 4:
            continue
        cwidth = max(b.right for b in core) - min(b.left for b in core)
        for g0, g1 in _gutters(core):
            left = [b for b in core if b.right <= g0]
            right = [b for b in core if b.left >= g1]
            wl = max(b.right for b in left) - min(b.left for b in left)
            wr = max(b.right for b in right) - min(b.left for b in right)
            if (min(wl, wr) >= MIN_COLUMN_SHARE * cwidth
                    and len(left) > 1 and len(right) > 1):
                return left, right, extra
    return None


def _bands(boxes: list[Box], min_gap: float = 0.0) -> list[list[Box]]:
    """Split into horizontal bands separated by whitespace taller than
    ``min_gap``, top first."""
    order = sorted(boxes, key=lambda b: -b.top)
    bands, floor = [[order[0]]], order[0].bottom
    for b in order[1:]:
        if floor - b.top > min_gap:  # starts clearly below everything so far
            bands.append([b])
            floor = b.bottom
        else:
            bands[-1].append(b)
            floor = min(floor, b.bottom)
    return bands


def _lines(boxes: list[Box]) -> list[Box]:
    """Order boxes as lines from top to bottom, each line from left to right."""
    order = sorted(boxes, key=lambda b: -(b.top + b.bottom) / 2)
    lines: list[list[Box]] = []
    for b in order:
        if lines:
            ref = lines[-1][0]
            overlap = min(ref.top, b.top) - max(ref.bottom, b.bottom)
            if overlap > 0.5 * min(ref.top - ref.bottom, b.top - b.bottom):
                lines[-1].append(b)
                continue
        lines.append([b])
    return [b for line in lines for b in sorted(line, key=lambda x: x.left)]


def _is_vertical(b: Box, line_height: float) -> bool:
    """Rotated text, such as a note running up the margin."""
    h, w = b.top - b.bottom, b.right - b.left
    return h > 2.5 * line_height and h > 1.5 * w


def _order(boxes: list[Box], line_height: float) -> list[Box]:
    if len(boxes) <= 1:
        return list(boxes)
    split = _column_split(boxes)
    if split:
        left, right, extra = split
        mid = (max(b.top for b in left + right) + min(b.bottom for b in left + right)) / 2
        above = [b for b in extra if (b.top + b.bottom) / 2 >= mid]
        below = [b for b in extra if (b.top + b.bottom) / 2 < mid]
        return (_lines(above) + _order(left, line_height)
                + _order(right, line_height) + _lines(below))
    # Cut only at whitespace taller than the space between lines, so that two
    # columns are never sliced into rows of one line each.
    bands = _bands(boxes, min_gap=0.6 * line_height)
    if len(bands) > 1:
        return [b for band in bands for b in _order(band, line_height)]
    return _lines(boxes)


def reading_order(boxes: list[Box]) -> list[Box]:
    """Order the boxes of a page for reading.

    Rotated boxes are set aside and placed last: a margin note spanning the
    page height would otherwise join every line into one band. The rest is
    split recursively into columns where a gutter separates two prose-wide
    groups, else into horizontal bands, and an unsplittable band is read as
    lines from top to bottom.
    """
    if not boxes:
        return []
    heights = sorted(b.top - b.bottom for b in boxes)
    line_height = heights[len(heights) // 2]
    upright = [b for b in boxes if not _is_vertical(b, line_height)]
    rotated = [b for b in boxes if _is_vertical(b, line_height)]
    return _order(upright, line_height) + _lines(rotated)


#: Share of the page height at the top and bottom where running headers,
#: footers and page numbers sit.
EDGE = 0.09
#: Wider band used for page numbers and for lines that repeat across pages.
EDGE_WIDE = 0.12
_PAGE_NUMBER = re.compile(r"^\s*(page\s*)?(\d{1,4}|[ivxlcdm]{1,6})(\s*(of|/)\s*\d+)?\s*$", re.I)


def _line_groups(boxes: list[Box]) -> list[list[Box]]:
    order = sorted(boxes, key=lambda b: -(b.top + b.bottom) / 2)
    lines: list[list[Box]] = []
    for b in order:
        if lines:
            ref = lines[-1][0]
            overlap = min(ref.top, b.top) - max(ref.bottom, b.bottom)
            if overlap > 0.5 * min(ref.top - ref.bottom, b.top - b.bottom):
                lines[-1].append(b)
                continue
        lines.append([b])
    return lines


def _norm(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def _furniture(pages: list[tuple[list[Box], tuple[float, float, float, float]]]) -> list[set[int]]:
    """Indices of the boxes on each page that are running headers, footers or page numbers.

    A line counts when it sits in the top or bottom band of the page, is set
    apart from every other line by a gap, has few words, and either is set
    smaller than the body text, reads as a page number, or repeats near the
    same edge on most pages.
    """
    info = []
    for boxes, (left, bottom, right, top) in pages:
        height = (top - bottom) or 1.0
        if not boxes:
            info.append([]); continue
        hs = sorted(b.top - b.bottom for b in boxes)
        body = hs[len(hs) // 2]
        groups = _line_groups(boxes)
        rows = []
        for i, g in enumerate(groups):
            gt, gb = max(b.top for b in g), min(b.bottom for b in g)
            above = (min(b.bottom for b in groups[i - 1]) - gt) if i > 0 else 1e9
            below = (gb - max(b.top for b in groups[i + 1])) if i + 1 < len(groups) else 1e9
            text = " ".join(b.text for b in sorted(g, key=lambda x: x.left))
            rows.append({
                "boxes": g, "text": text,
                "pos": "top" if gt >= top - EDGE_WIDE * height else ("bottom" if gb <= bottom + EDGE_WIDE * height else None),
                "narrow": gt >= top - EDGE * height or gb <= bottom + EDGE * height,
                "apart": min(above, below) >= 1.2 * body,
                "small": max(b.top - b.bottom for b in g) <= 0.9 * body,
                "short": len(text.split()) <= 15,
            })
        info.append(rows)
    counts: dict[tuple[str, str], int] = {}
    for rows in info:
        for key in {(r["pos"], _norm(r["text"])) for r in rows if r["pos"] and r["apart"] and r["short"]}:
            counts[key] = counts.get(key, 0) + 1
    n = len(pages)
    out = []
    for rows in info:
        drop: set[int] = set()
        for r in rows:
            if not (r["pos"] and r["apart"] and r["short"]):
                continue
            repeated = n >= 3 and counts.get((r["pos"], _norm(r["text"])), 0) >= max(3, n / 2)
            if repeated or _PAGE_NUMBER.match(r["text"]) or (r["narrow"] and r["small"]):
                drop.update(id(b) for b in r["boxes"])
        out.append(drop)
    return out


def text_layer(pdf: str | Path, drop_furniture: bool = True) -> list[str]:
    """Return the text layer of every page, in reading order.

    Running headers, footers and page numbers are left out unless
    ``drop_furniture`` is false, since an engine that drops them is right.
    """
    doc = pdfium.PdfDocument(str(pdf))
    try:
        pages = []
        for page in doc:
            tp = page.get_textpage()
            visible = page.get_bbox()  # the area a viewer shows (crop box)
            pages.append((_boxes(tp, visible), visible))
            tp.close()
            page.close()
    finally:
        doc.close()
    drops = _furniture(pages) if drop_furniture else [set()] * len(pages)
    return ["\n".join(b.text for b in reading_order([b for b in boxes if id(b) not in drop]))
            for (boxes, _), drop in zip(pages, drops)]


def _bounds(obj) -> tuple[float, float, float, float]:
    """Bounds of a page object; the raw call works in pypdfium2 4 and 5."""
    l, b, r, t = (ctypes.c_float() for _ in range(4))
    pdfium_c.FPDFPageObj_GetBounds(obj.raw, l, b, r, t)
    return l.value, b.value, r.value, t.value


def embedded_ocr_pages(pdf: str | Path, min_image: float = 0.7) -> list[bool]:
    """Per page, whether the text layer is an OCR reading laid over a scan.

    Scanner software draws the scan as one image covering the page and lays
    its OCR reading over it as invisible text (render mode 3). Both must hold:
    typeset pages also carry invisible text, inside figures for instance.
    """
    doc = pdfium.PdfDocument(str(pdf))
    flags = []
    try:
        for page in doc:
            left, bottom, right, top = page.get_bbox()
            area = max((right - left) * (top - bottom), 1.0)
            total = invisible = 0
            covered = 0.0
            for obj in page.get_objects(max_depth=15):
                if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
                    l, b, r, t = _bounds(obj)
                    w = max(0.0, min(r, right) - max(l, left))
                    h = max(0.0, min(t, top) - max(b, bottom))
                    covered = max(covered, w * h / area)
                elif obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
                    total += 1
                    mode = pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw)
                    invisible += mode == pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE
            flags.append(covered >= min_image and total > 0 and invisible / total >= 0.5)
    finally:
        doc.close()
    return flags
