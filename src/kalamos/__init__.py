"""kalamos: PDF to markdown that checks its own work.

kalamos runs proven layout engines (MinerU, marker, docling), checks every page
against the text layer of the PDF, puts back text an engine dropped, and falls
back page by page to the next engine when a check fails.
"""
__version__ = "0.1.0rc1"

from .checks import PageScore, Thresholds, score_page  # noqa: E402
from .pipeline import Document, convert  # noqa: E402

__all__ = ["convert", "Document", "Thresholds", "PageScore", "score_page", "__version__"]
