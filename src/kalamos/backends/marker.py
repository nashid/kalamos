"""Backend for marker (code Apache 2.0, https://github.com/datalab-to/marker).

marker runs as its own program, ``marker_single``. Its model weights are under a
modified OpenRAIL-M licence with use restrictions; kalamos neither bundles nor
downloads them, and whoever installs marker accepts that licence.
"""
from __future__ import annotations

import re
from pathlib import Path

from .base import Backend
from .external import find, require, run, workdir

# marker separates pages with "\n\n{N}" followed by 48 dashes, N 0-based.
_PAGE_BREAK = re.compile(r"(?:^|\n\n)\{(\d+)\}-{48}\n\n")
HINT = "install marker with: uv tool install marker-pdf (or set KALAMOS_MARKER)"


def split_pages(md: str) -> dict[int, str]:
    """Split paginated marker output into 1-based pages."""
    parts = _PAGE_BREAK.split(md)
    pages: dict[int, str] = {}
    for i in range(1, len(parts) - 1, 2):
        pages[int(parts[i]) + 1] = parts[i + 1].strip()
    return pages


class MarkerBackend(Backend):
    name = "marker"
    extra = "marker"

    def __init__(self, timeout: float | None = 1800) -> None:
        self.timeout = timeout

    @classmethod
    def program(cls) -> str | None:
        return find("marker_single", "KALAMOS_MARKER")

    @classmethod
    def available(cls) -> bool:
        return cls.program() is not None

    def convert(self, pdf: Path, pages: list[int]) -> dict[int, str]:
        exe = require(self.program(), "marker_single", HINT)
        with workdir() as tmp:
            run([exe, str(pdf), "--output_dir", tmp, "--output_format", "markdown",
                 "--disable_image_extraction", "--paginate_output",
                 "--page_range", ",".join(str(p - 1) for p in pages)], self.timeout)
            found = list(Path(tmp).rglob("*.md"))
            if not found:
                return {}
            out = split_pages(found[0].read_text(encoding="utf-8"))
        return {p: md for p, md in out.items() if p in pages}
