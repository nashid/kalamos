"""Shared plumbing for backends that run as a separate program.

marker and MinerU each bring their own torch stack and pinned dependencies.
Running them as separate programs keeps their environments apart, keeps their
code and model weights out of this package, and lets each be installed where it
works best (for example with ``uv tool install``).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .base import BackendUnavailable

#: Environment passed to external tools: no telemetry, and MinerU runs its
#: vision-language model locally even when its own configuration names a remote
#: VLM server.
QUIET_ENV = {
    "MINERU_TELEMETRY_DISABLED": "1",
    "MINERU_MODEL_VLM_SERVER_URL": "",
    "DO_NOT_TRACK": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
}


def find(program: str, env_var: str) -> str | None:
    """Locate a program, honouring an override such as KALAMOS_MARKER."""
    override = os.environ.get(env_var)
    if override:
        return override if Path(override).exists() else None
    return shutil.which(program)


def run(cmd: list[str], timeout: float | None = None) -> None:
    env = {**os.environ, **QUIET_ENV}
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-5:]
        raise RuntimeError("%s exited with %d: %s" % (Path(cmd[0]).name, proc.returncode, " | ".join(tail)))


def workdir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="kalamos-")


def require(program: str | None, name: str, hint: str) -> str:
    if not program:
        raise BackendUnavailable("%s not found; %s" % (name, hint))
    return program
