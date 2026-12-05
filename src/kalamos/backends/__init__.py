"""Conversion backends. Each one is optional except the text layer."""
from .base import Backend, BackendUnavailable
from .docling import DoclingBackend
from .marker import MarkerBackend
from .mineru import MinerUBackend
from .textlayer import TextLayerBackend

REGISTRY: dict[str, type[Backend]] = {
    "docling": DoclingBackend,
    "marker": MarkerBackend,
    "mineru": MinerUBackend,
    "textlayer": TextLayerBackend,
}

__all__ = ["Backend", "BackendUnavailable", "REGISTRY"]
