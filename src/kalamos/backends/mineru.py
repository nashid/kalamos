"""Backend for MinerU (Apache 2.0 with additional terms,
https://github.com/opendatalab/MinerU).

MinerU runs as its own program, ``mineru-kit``, always locally: kalamos never
passes ``--remote``, always sets MINERU_TELEMETRY_DISABLED, and clears
MINERU_MODEL_VLM_SERVER_URL so that the vision-language model runs locally. MinerU's licence
adds terms to Apache 2.0, among them that an online service built on MinerU
must say so; kalamos reports which backend produced each page so that a
service built on kalamos can comply.
"""
from __future__ import annotations

from pathlib import Path

from .base import Backend
from .external import find, require, run, workdir

HINT = "install MinerU with: uv tool install 'mineru[core]' (or set KALAMOS_MINERU)"


class MinerUBackend(Backend):
    name = "mineru"
    extra = "mineru"

    def __init__(self, tier: str = "standard", timeout: float | None = 1800) -> None:
        self.tier = tier
        self.timeout = timeout

    @classmethod
    def program(cls) -> str | None:
        return find("mineru-kit", "KALAMOS_MINERU")

    @classmethod
    def available(cls) -> bool:
        return cls.program() is not None

    def convert(self, pdf: Path, pages: list[int]) -> dict[int, str]:
        exe = require(self.program(), "mineru-kit", HINT)
        out: dict[int, str] = {}
        for p in pages:
            with workdir() as tmp:
                run([exe, "parse", str(pdf), "-o", tmp, "-p", str(p), "-f", "markdown",
                     "--tier", self.tier, "--disable-image-analysis"], self.timeout)
                found = sorted(Path(tmp).rglob("*.md"))
                if found:
                    out[p] = found[0].read_text(encoding="utf-8")
        return out
