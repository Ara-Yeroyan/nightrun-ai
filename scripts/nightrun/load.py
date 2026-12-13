from __future__ import annotations

import json
import os

from .common import HEAVY_NAMES, IS_MAC, _sh


def heavy_processes(threshold: float = 50.0) -> list[dict]:
    out = _sh(["ps", "-Ao", "pid=,pcpu=,etime=,comm="])
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, pcpu, etime, comm = parts
        try:
            cpu = float(pcpu)
        except ValueError:
            continue
        name = os.path.basename(comm).lower()
        if cpu >= threshold and any(n in name for n in HEAVY_NAMES):
            rows.append({"pid": int(pid), "cpu": cpu, "elapsed": etime, "name": name})
    return sorted(rows, key=lambda r: -r["cpu"])


def thermal() -> str:
    if not IS_MAC:
        return "unknown (thermal check is macOS only)"
    out = _sh(["pmset", "-g", "therm"])
    if "No thermal warning level has been recorded" in out and "No performance warning" in out:
        return "normal"
    return "WARNING: " + " ".join(out.split())[:200] if out else "unknown"


def cmd_load(a) -> int:
    cores = os.cpu_count() or 1
    load1 = os.getloadavg()[0]
    heavy = heavy_processes(a.threshold)
    therm = thermal()
    go = len(heavy) < a.max_heavy and not therm.startswith("WARNING")
    res = {"cores": cores, "load1": round(load1, 2), "heavy_jobs": heavy,
           "max_heavy": a.max_heavy, "thermal": therm, "verdict": "GO" if go else "WAIT"}
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Load {load1:.1f} on {cores} cores. Thermal: {therm}.")
        print(f"Heavy jobs running: {len(heavy)} (limit {a.max_heavy})")
        for r in heavy:
            print(f"  pid {r['pid']:>7}  {r['cpu']:5.0f}%  {r['elapsed']:>10}  {r['name']}")
        print(f"Verdict: {res['verdict']}" + ("" if go else
              " (wait for a job to finish, or shrink this one)"))
    return 0 if go else 3
