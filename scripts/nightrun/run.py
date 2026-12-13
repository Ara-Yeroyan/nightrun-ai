from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys

from .common import IS_MAC, STATE
from .load import thermal


def cmd_run(a) -> int:
    if not a.cmd:
        raise SystemExit("usage: nightrun run [--threads N] [--background] -- command ...")
    env = dict(os.environ)
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
        env[k] = str(a.threads)
    cmd = list(a.cmd)
    if os.path.basename(cmd[0]).lower().startswith("blender") and "-t" not in cmd and "--threads" not in cmd:
        cmd[1:1] = ["--threads", str(a.threads)]
    if IS_MAC and shutil.which("taskpolicy"):
        cmd = ["taskpolicy", "-b" if a.background else "-c", *([] if a.background else ["utility"]), *cmd]
    elif shutil.which("nice"):
        cmd = ["nice", "-n", "15" if a.background else "10", *cmd]
    therm = thermal()
    if therm.startswith("WARNING"):
        print(f"[nightrun] {therm}", file=sys.stderr)
    log = None
    if a.log:
        log = open(a.log, "ab")
        print(f"[nightrun] logging to {a.log}", file=sys.stderr)
    p = subprocess.Popen(cmd, env=env, stdout=log or None, stderr=subprocess.STDOUT if log else None)
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "started.jsonl", "a") as f:
        f.write(json.dumps({"pid": p.pid, "cmd": a.cmd, "cwd": os.getcwd(),
                            "started": dt.datetime.now().isoformat(timespec="seconds")}) + "\n")
    return p.wait()
