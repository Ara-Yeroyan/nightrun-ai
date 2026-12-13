from __future__ import annotations

import json
import sys
from pathlib import Path


def plan_waves(steps: list[dict]) -> tuple[list[list[str]], list[str]]:
    ids = {s["id"] for s in steps}
    for s in steps:
        for n in s.get("needs", []):
            if n not in ids:
                raise ValueError(f"step {s['id']} needs unknown step {n}")
    done: set[str] = set()
    waves: list[list[str]] = []
    left = {s["id"]: s for s in steps}
    while left:
        ready = [i for i, s in left.items() if set(s.get("needs", [])) <= done]
        if not ready:
            raise ValueError("dependency cycle among: " + ", ".join(left))
        # steps that write the same file cannot share a wave
        wave, used = [], set()
        for i in ready:
            files = set(left[i].get("files", []))
            if files & used:
                continue
            wave.append(i)
            used |= files
        waves.append(wave)
        done |= set(wave)
        for i in wave:
            del left[i]
    notes = []
    for w in waves:
        heavy = [i for i in w if next(s for s in steps if s["id"] == i).get("heavy")]
        if len(heavy) > 2:
            notes.append(f"wave {w}: {len(heavy)} heavy steps; run at most 2 at once")
    return waves, notes


def cmd_plan(a) -> int:
    steps = json.loads(Path(a.file).read_text()) if a.file != "-" else json.load(sys.stdin)
    waves, notes = plan_waves(steps)
    for n, w in enumerate(waves, 1):
        print(f"Wave {n} (parallel): {', '.join(w)}")
    for n in notes:
        print("Note:", n)
    if a.mermaid:
        print("\n```mermaid\nflowchart LR")
        for s in steps:
            print(f'  {s["id"]}["{s.get("title", s["id"])}"]')
            for d in s.get("needs", []):
                print(f"  {d} --> {s['id']}")
        print("```")
    return 0
