"""Smoke test: run the whole pipeline on 1-2 items before the real batch."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from .common import _human


def check_output(path: Path) -> str | None:
    """Return a problem description, or None if the file looks usable."""
    if not path.exists():
        return f"expected output {path} was not created"
    if path.stat().st_size == 0:
        return f"output {path} is empty"
    if path.suffix == ".json":
        try:
            json.loads(path.read_text())
        except json.JSONDecodeError as e:
            return f"output {path} is not valid JSON: {e}"
    if path.suffix == ".jsonl":
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if line.strip():
                try:
                    json.loads(line)
                except json.JSONDecodeError:
                    return f"output {path} line {n} is not valid JSON"
    return None


def cmd_smoke(a) -> int:
    if not a.cmd:
        raise SystemExit("usage: nightrun smoke [--items 2] [--expect FILE ...] [--total-items N] -- command ...")
    env = dict(os.environ, NIGHTRUN_SMOKE="1", NIGHTRUN_LIMIT=str(a.items))
    for f in a.expect:
        p = Path(f)
        if p.exists() and a.fresh:
            p.unlink()
    t0 = time.monotonic()
    rc = subprocess.call(a.cmd, env=env)
    took = time.monotonic() - t0
    problems = [] if rc == 0 else [f"command exited with code {rc}"]
    problems += [x for x in (check_output(Path(f)) for f in a.expect) if x]
    print(f"Smoke run on {a.items} item(s): {took:.1f}s [measured]")
    if a.total_items:
        per = took / a.items
        print(f"Full run estimate: {a.total_items} items x {per:.1f}s = ~{_human(per * a.total_items)} on one process")
    if problems:
        print("SMOKE TEST FAILED:")
        for p in problems:
            print("  -", p)
        print("Fix these before starting the full batch.")
        return 1
    print("SMOKE TEST PASSED. Safe to start the full batch.")
    return 0
