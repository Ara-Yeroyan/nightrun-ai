from __future__ import annotations

import subprocess
import time

from .common import _human


def cmd_estimate(a) -> int:
    if a.cmd:
        t0 = time.monotonic()
        rc = subprocess.call(a.cmd)
        sample = time.monotonic() - t0
        print(f"Sample command took {sample:.1f}s (exit {rc}). [measured]")
        if rc != 0:
            print("No estimate: the sample failed, so its time says nothing about a working run. Fix it first.")
            return 1
    elif a.sample_seconds is not None:
        sample = a.sample_seconds
    else:
        raise SystemExit("give --sample-seconds or a command after --")
    per_item = sample / a.sample_items
    total_cpu = per_item * a.total_items
    wall = total_cpu / max(1, a.procs)
    print(f"Per item: {per_item:.2f}s. Items: {a.total_items}.")
    print(f"Estimate: {a.procs} process(es) x {a.cores} core(s) x ~{_human(wall)}")
    if a.procs * a.cores > 2 or wall > 300:
        print("Note: more than 2 cores or longer than 5 min. Tell the user before starting.")
    return 0
