"""The interface that every conversion backend implements."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class BackendUnavailable(RuntimeError):
    """The backend is not installed or cannot run here."""


class Backend(ABC):
    #: Name used on the command line and in reports.
    name: str = ""
    #: Extra that installs the backend, as in ``pip install kalamos[docling]``.
    extra: str = ""

    @classmethod
    @abstractmethod
    def available(cls) -> bool:
        """Whether the backend can run in this environment."""

    @abstractmethod
    def convert(self, pdf: Path, pages: list[int]) -> dict[int, str]:
        """Convert the given 1-based pages and return markdown for each.

        A page missing from the result counts as a failed conversion.
        """


def ranges(pages: list[int]) -> list[tuple[int, int]]:
    """Group sorted 1-based page numbers into inclusive runs."""
    out: list[tuple[int, int]] = []
    for p in sorted(set(pages)):
        if out and p == out[-1][1] + 1:
            out[-1] = (out[-1][0], p)
        else:
            out.append((p, p))
    return out
