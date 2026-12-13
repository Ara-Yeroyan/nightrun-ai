from __future__ import annotations

import os
import shutil
from pathlib import Path

from .common import HOME, STATE, sha256


def search_dirs() -> list[Path]:
    env = os.environ.get("NIGHTRUN_SEARCH_DIRS")
    dirs = [Path(p).expanduser() for p in env.split(os.pathsep)] if env else [
        STATE / "downloads", HOME / "Downloads", Path("/tmp"), Path(os.environ.get("TMPDIR", "/tmp"))]
    return [d for d in dict.fromkeys(dirs) if d.is_dir()]


def cmd_find(a) -> int:
    pat = a.name.lower()
    hits = []
    for d in search_dirs():
        base_depth = len(d.parts)
        for root, dnames, fnames in os.walk(d):
            if len(Path(root).parts) - base_depth >= a.depth:
                dnames[:] = []
            for n in fnames + dnames:
                if pat in n.lower() and not n.endswith(".sha256"):
                    hits.append(Path(root) / n)
    if not hits:
        print(f"No local copy of '{a.name}' in: " + ", ".join(map(str, search_dirs())))
        return 1
    for h in hits:
        line = str(h)
        if h.is_file():
            side = h.with_name(h.name + ".sha256")
            digest = sha256(h) if a.checksum or a.expect else None
            if digest:
                line += f"  sha256={digest[:16]}…"
            if a.expect:
                line += "  MATCH" if digest == a.expect.lower() else "  DIFFERENT"
            elif side.exists():
                line += "  (has .sha256)"
        print(line)
    return 0


def cmd_register(a) -> int:
    src = Path(a.file).expanduser()
    dest_dir = STATE / "downloads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (a.as_name or src.name)
    if dest.exists():
        raise SystemExit(f"already registered: {dest}")
    shutil.copy2(src, dest)
    digest = sha256(dest)
    dest.with_name(dest.name + ".sha256").write_text(f"{digest}  {dest.name}\n")
    print(f"Registered {dest}\nsha256 {digest}")
    return 0
