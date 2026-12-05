"""Backend for docling (MIT licence, https://github.com/docling-project/docling)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .base import Backend, BackendUnavailable, ranges


class DoclingBackend(Backend):
    name = "docling"
    extra = "docling"

    def __init__(self) -> None:
        self._converter = None

    @classmethod
    def available(cls) -> bool:
        return importlib.util.find_spec("docling") is not None

    def _get(self):
        if self._converter is None:
            if not self.available():
                raise BackendUnavailable("pip install 'kalamos[docling]'")
            from docling.document_converter import DocumentConverter
            self._converter = DocumentConverter()
        return self._converter

    def convert(self, pdf: Path, pages: list[int]) -> dict[int, str]:
        from docling_core.types.doc import ImageRefMode

        conv = self._get()
        out: dict[int, str] = {}
        for first, last in ranges(pages):
            result = conv.convert(str(pdf), page_range=(first, last), raises_on_error=False)
            doc = result.document
            if doc is None:
                continue
            for p in range(first, last + 1):
                out[p] = doc.export_to_markdown(
                    page_no=p, image_mode=ImageRefMode.PLACEHOLDER,
                    traverse_pictures=True)  # keep text drawn inside figures
        return out
