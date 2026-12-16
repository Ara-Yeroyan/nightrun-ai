from __future__ import annotations

import json
import os
import re
import shutil

from .common import proc_start, STATE, _sh, _size


def cmd_disk(a) -> int:
    free = shutil.disk_usage(a.path).free
    need = _size(a.need)
    print(f"Free on {a.path}: {free / 1e9:.1f} GB, needed: {need / 1e9:.1f} GB (+{a.margin}% margin)")
    ok = free >= need * (1 + a.margin / 100)
    print("OK" if ok else "NOT ENOUGH SPACE")
    return 0 if ok else 3


def _cwd(pid: int) -> str:
    out = _sh(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"])
    m = re.search(r"^n(.+)$", out, re.M)
    return m.group(1) if m else "?"


def cmd_clash(a) -> int:
    out = _sh(["ps", "-Ao", "pid=,etime=,comm="])
    sessions = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and re.search(r"(^|/)(claude|codex|cursor-agent)$", parts[2].strip()):
            sessions.append((int(parts[0]), parts[1], os.path.basename(parts[2].strip()), _cwd(int(parts[0]))))
    here = os.path.realpath(a.path)
    print(f"{len(sessions)} agent process(es):")
    clash = False
    for pid, et, name, cwd in sessions:
        same = cwd != "?" and (os.path.realpath(cwd).startswith(here) or here.startswith(os.path.realpath(cwd)))
        clash |= same and pid != os.getppid()
        print(f"  {name:12} pid {pid:>7} {et:>10}  {cwd}{'   <- same folder tree' if same else ''}")
    if clash:
        print("Warning: another agent works in this folder tree. Do not edit the same files.")
    return 0


def cmd_cleanup(a) -> int:
    f = STATE / "started.jsonl"
    rows = []
    for line in (f.read_text().splitlines() if f.exists() else []):
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    # Keep only entries whose PID still belongs to the same process (same start time). A finished job's
    # PID may since have been reused by an unrelated program; such entries are dropped, never signalled.
    alive = [r for r in rows if r.get("lstart") and proc_start(int(r.get("pid", 0))) == r["lstart"]]
    if f.exists():
        f.write_text("".join(json.dumps(r) + "\n" for r in alive))
    if not alive:
        print("No processes started by nightrun-ai are still running.")
        return 0
    for r in alive:
        print(f"pid {r['pid']}  since {r['started']}  {' '.join(r['cmd'])[:80]}")
        if a.stop:
            if proc_start(r["pid"]) != r["lstart"]:
                print("  skipped: process changed since the check")
                continue
            os.kill(r["pid"], 15)
            print("  stopped (SIGTERM)")
    if not a.stop:
        print("Run again with --stop to end them.")
    return 0
