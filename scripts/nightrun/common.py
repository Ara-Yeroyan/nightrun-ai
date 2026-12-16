from __future__ import annotations

import hashlib
import os
import platform
import re
import subprocess
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get("NIGHTRUN_HOME", HOME / ".nightrun"))
IS_MAC = platform.system() == "Darwin"
HEAVY_NAMES = ("blender", "python", "node", "java", "gradle", "clang", "gcc", "cc1",
               "rustc", "cargo", "go", "ffmpeg", "torch", "ollama", "llama", "make", "ninja")


def _sh(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def proc_start(pid: int) -> str:
    """Start time of a running process as `ps` reports it, or "" if it is gone.

    A PID alone is not an identity: the OS reuses PIDs. PID plus start time is."""
    return " ".join(_sh(["ps", "-o", "lstart=", "-p", str(pid)]).split())


def _human(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m" if h else (f"{m}m {s}s" if m else f"{s}s")


def _size(text: str) -> int:
    m = re.fullmatch(r"\s*([\d.]+)\s*([KMGT]?)B?\s*", text, re.I)
    if not m:
        raise SystemExit(f"cannot read size: {text}")
    return int(float(m.group(1)) * 1024 ** "_KMGT".index((m.group(2) or "_").upper()))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
