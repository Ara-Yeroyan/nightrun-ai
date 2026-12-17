from __future__ import annotations

import datetime as dt
import json
import os
import shlex
import signal
import shutil
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from .common import IS_MAC, STATE
from .load import thermal
from .common import proc_start
from .monitor import _stop, run_monitored


def _resume_args(argv: list[str]) -> list[str]:
    """The same command minus options that must be new on each attempt (log files are opened exclusively)."""
    out, skip, before_cmd = [], False, True
    for arg in argv:
        if skip:
            skip = False
            continue
        if before_cmd and arg in ("--health-log", "--summary"):
            skip = True
            continue
        if before_cmd and arg.startswith(("--health-log=", "--summary=")):
            continue
        if arg == "--":
            before_cmd = False
        out.append(arg)
    return out


def _monitor_options(a) -> None:
    if a.overnight:
        a.monitor = a.keep_awake = True
    options = (a.interval, a.battery_reserve, a.stop_grace, a.health_log,
               a.checkpoints, a.total_items, a.until, a.summary)
    if not a.monitor:
        if any(option is not None for option in options) or a.require_guards or a.keep_awake or a.sleep_after:
            raise SystemExit("monitoring options require --monitor (or --overnight)")
        return
    from .overnight import parse_until
    parse_until(a.until)  # reject a bad --until before anything starts
    a.resume_cmd = "nightrun " + " ".join(shlex.quote(x) for x in _resume_args(sys.argv[1:]))

    a.interval = 30 if a.interval is None else a.interval
    a.battery_reserve = 15 if a.battery_reserve is None else a.battery_reserve
    a.stop_grace = 20 if a.stop_grace is None else a.stop_grace
    if a.interval <= 0 or a.stop_grace < 0 or not 0 <= a.battery_reserve <= 100:
        raise SystemExit("use a positive interval, nonnegative stop grace and battery reserve from 0 to 100")
    if (a.checkpoints is None) != (a.total_items is None) or (a.total_items is not None and a.total_items <= 0):
        raise SystemExit("use --checkpoints and a positive --total-items together")
    paths = [Path(path).resolve() for path in (a.log, a.checkpoints, a.health_log) if path]
    if len(set(paths)) != len(paths):
        raise SystemExit("job log, checkpoints and health log need separate files")


def cmd_run(a) -> int:
    if not a.cmd:
        raise SystemExit("usage: nightrun run [--threads N] [--background] [--monitor] -- command ...")
    _monitor_options(a)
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
    if not a.monitor:
        therm = thermal()
        if therm.startswith("WARNING"):
            print(f"[nightrun] {therm}", file=sys.stderr)

    try:
        with ExitStack() as stack:
            log = stack.enter_context(open(a.log, "ab")) if a.log else None
            if log:
                print(f"[nightrun] logging to {a.log}", file=sys.stderr)

            def launch():
                STATE.mkdir(parents=True, exist_ok=True)
                with open(STATE / "started.jsonl", "a") as registry:
                    p = subprocess.Popen(cmd, env=env, stdout=log,
                                         stderr=subprocess.STDOUT if log else None,
                                         start_new_session=a.monitor)
                    try:
                        controller = os.getpid() if a.monitor else p.pid
                        registry.write(json.dumps({"pid": controller, "cmd": a.cmd, "cwd": os.getcwd(),
                                                   "lstart": proc_start(controller),
                                                   "started": dt.datetime.now().isoformat(timespec="seconds")}) + "\n")
                        registry.flush()
                    except BaseException:
                        if a.monitor:
                            _stop(p, a.stop_grace, signal.SIGINT)
                        else:
                            p.terminate()
                            p.wait()
                        raise
                return p

            return run_monitored(a, launch) if a.monitor else launch().wait()
    except (OSError, RuntimeError) as exc:
        print(f"[nightrun] {exc}", file=sys.stderr)
        return 1
