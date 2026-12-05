"""Clean-ups applied to every backend's markdown before it is scored."""
from __future__ import annotations

import re

IMAGE_PLACEHOLDER = "<!-- image -->"
_BASE64_IMAGE = re.compile(r"!\[[^\]]*\]\(data:image/[^)]*\)")
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi",
              "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
_TRAILING = re.compile(r"[ \t]+$", re.M)
_BLANKS = re.compile(r"\n{3,}")


def clean(md: str) -> str:
    md = _BASE64_IMAGE.sub(IMAGE_PLACEHOLDER, md)
    for lig, plain in _LIGATURES.items():
        md = md.replace(lig, plain)
    md = md.replace("­", "")  # soft hyphen
    md = _TRAILING.sub("", md)
    md = _BLANKS.sub("\n\n", md)
    return md.strip()
