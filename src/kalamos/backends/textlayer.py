"""The PDF text layer as plain text: always available, never the first choice.

It keeps every word the PDF stores but no structure, so it serves as the last
fallback for a page that every layout backend failed.
"""
from __future__ import annotations

from pathlib import Path

from ..reference import text_layer
from .base import Backend


class TextLayerBackend(Backend):
    name = "textlayer"
    extra = ""

    @classmethod
    def available(cls) -> bool:
        return True

    def convert(self, pdf: Path, pages: list[int]) -> dict[int, str]:
        layer = text_layer(pdf)
        return {p: layer[p - 1].strip() for p in pages if 0 < p <= len(layer)}
