"""Periodic host checks and checkpoint progress for an owned foreground job."""
from __future__ import annotations

import datetime as dt
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path

from .common import STATE, _human
from .overnight import Awake, Story, parse_until, sleep_mac, write_summary
from .telemetry import Health, HostProbe

PAUSED = 75
SERIOUS_SECONDS = 60


class Guard:
    def __init__(self, reserve: int):
        self.reserve = reserve
        self.serious_since = None
        self.drain_samples = deque()
        self.previous_percent = None
        self.inferred_drain = False

    def evaluate(self, health: Health, now: float) -> str | None:
        battery = health.battery
        percent = battery.percent
        prior = self.previous_percent
        self.previous_percent = percent
        if percent is None or prior is None or percent > prior or battery.state == "charging":
            self.inferred_drain = False
        elif percent < prior:
            self.inferred_drain = True
        draining = battery.draining or self.inferred_drain
        if draining and percent is not None:
            self.drain_samples.append((now, percent))
            while now - self.drain_samples[0][0] > 600:
                self.drain_samples.popleft()
        else:
            self.drain_samples.clear()

        if health.thermal == "serious":
            if self.serious_since is None:
                self.serious_since = now
        else:
            self.serious_since = None

        if health.thermal == "critical":
            return "macOS thermal state is critical"
        if self.reserve and draining and percent is not None and percent <= self.reserve:
            return f"battery at {percent}% while discharging (reserve {self.reserve}%)"
        if self.serious_since is not None and now - self.serious_since >= SERIOUS_SECONDS:
            return "macOS thermal state stayed serious for at least 60s"
        return None

    def seconds_to_reserve(self) -> int | None:
        if not self.reserve or len(self.drain_samples) < 3:
            return None
        start, initial = self.drain_samples[0]
        end, latest = self.drain_samples[-1]
        if end - start < 120 or initial <= latest:
            return None
        return round(max(0, latest - self.reserve) * (end - start) / (initial - latest))


class Checkpoints:
    """Read only newly appended records. Retry a partial line on the next sample."""
    def __init__(self, path: str, total: int):
        self.path = Path(path)
        self.total = total
        self.ids = set()
        self.offset = 0
        self.identity = None
        self.initial = self.read()

    def read(self) -> int:
        try:
            with self.path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                identity = (stat.st_dev, stat.st_ino)
                if identity != self.identity or stat.st_size < self.offset:
                    self.ids.clear()
                    self.offset = 0
                    self.identity = identity
                stream.seek(self.offset)
                for raw in stream:
                    if not raw.endswith(b"\n"):
                        break
                    self.offset += len(raw)
                    try:
                        value = json.loads(raw)["id"]
                    except (ValueError, KeyError, TypeError):
                        continue
                    self.ids.add(str(value))
        except OSError:
            pass
        return len(self.ids)

    def progress(self, elapsed: float) -> dict:
        done = self.read()
        processed = done - self.initial
        eta = None
        if done == self.total:
            eta = 0
        elif 0 < processed and done < self.total:
            eta = round(elapsed / processed * (self.total - done))
        return {"done": done, "total": self.total, "eta_seconds": eta}


def _show(health: Health) -> str:
    battery = health.battery
    power = battery.source.upper() if battery.source else "unknown source"
    charge = f"{battery.percent}%" if battery.percent is not None else "unavailable"
    parts = [f"Battery {charge} ({power}, {battery.state or 'unknown charge state'})",
             f"thermal {health.thermal or 'unavailable'}"]
    if health.cpu_pct is not None:
        parts.append(f"CPU {health.cpu_pct:.0f}%")
    elif health.efficiency_cpu_pct is not None or health.performance_cpu_pct is not None:
        for name, cpu in (("E-core", health.efficiency_cpu_pct), ("P-core", health.performance_cpu_pct)):
            if cpu is not None:
                parts.append(f"{name} CPU {cpu:.0f}%")
    else:
        parts.append("CPU unavailable")
    parts.append("GPU unavailable" if health.gpu_pct is None else f"GPU {health.gpu_pct:.0f}%")
    for name, temp in (("CPU", health.cpu_c), ("GPU", health.gpu_c)):
        if temp is not None:
            parts.append(f"{name} {temp:.0f}°C")
    return " · ".join(parts)


def cmd_monitor(args) -> int:
    probe = HostProbe()
    health = probe.read()
    if sys.platform == "linux":
        time.sleep(0.2)  # Linux CPU utilization needs two counter readings.
        health = probe.read()
    print(json.dumps(asdict(health), indent=2) if args.json else _show(health))
    return 0


def _stop(process: subprocess.Popen, grace: float, initial_signal: int) -> int:
    # A session created by Popen has its own process group with PGID equal to its PID.
    for sig, seconds in ((initial_signal, grace), (signal.SIGTERM, 5)):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return process.wait()
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            process.poll()
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                return process.wait()
            time.sleep(0.1)
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        return process.wait(timeout=2)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("job still has not exited after SIGKILL") from exc


def _journal(path):
    if path:
        return open(path, "x", encoding="utf-8", buffering=1)
    directory = STATE / "monitor"
    directory.mkdir(parents=True, exist_ok=True)
    return tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", buffering=1,
                                       suffix=".jsonl", dir=directory, delete=False)


def _record(stream, event: str, **fields) -> None:
    row = {"time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "event": event, **fields}
    stream.write(json.dumps(row) + "\n")


def _show_sample(health, progress, reserve_seconds, elapsed, dynamic) -> None:
    parts = [f"[nightrun] {_human(elapsed)}"]
    if progress is not None:
        done, total = progress["done"], progress["total"]
        eta = progress["eta_seconds"]
        filled = min(20, 20 * done // total)
        bar = "#" * filled + "-" * (20 - filled)
        parts.append(f"[{bar}] {done}/{total} · ETA {_human(eta) if eta is not None else 'pending'}")
    if reserve_seconds is not None:
        parts.append(f"battery reserve in ~{_human(reserve_seconds)}")
    parts.append(_show(health))
    end = "\r" if dynamic else "\n"
    prefix = "\r\x1b[K" if dynamic else ""
    print(prefix + " | ".join(parts), file=sys.stderr, end=end, flush=True)


def _exit_code(code: int) -> int:
    return 128 - code if code < 0 else code


def run_monitored(args, launch) -> int:
    probe = HostProbe()
    guard = Guard(args.battery_reserve)
    checkpoints = Checkpoints(args.checkpoints, args.total_items) if args.checkpoints else None
    dynamic = bool(args.log and sys.stderr.isatty())
    interrupt = None

    def request_stop(signum, _frame):
        nonlocal interrupt
        interrupt = signum

    first = probe.read()
    guards = {
        "battery": ("off (--battery-reserve 0)" if not guard.reserve else
                    f"on, stops at {guard.reserve}% while discharging" if first.battery.percent is not None else
                    "INACTIVE: battery level unreadable"),
        "thermal": (f"on, stops on critical or lasting serious (now {first.thermal})" if first.thermal else
                    "INACTIVE: thermal state unreadable"),
    }
    for name, state in guards.items():
        print(f"[nightrun] {name} guard: {state}", file=sys.stderr)
    if getattr(args, "require_guards", False) and any(v.startswith("INACTIVE") for v in guards.values()):
        print("[nightrun] not starting: --require-guards and a guard is inactive.", file=sys.stderr)
        return 2

    deadline = parse_until(getattr(args, "until", None))
    awake = Awake(getattr(args, "keep_awake", False))
    story = Story()
    if deadline:
        print(f"[nightrun] deadline: stops at {deadline:%H:%M:%S} ({deadline:%a})", file=sys.stderr)
    if awake.wanted:
        print("[nightrun] keep-awake: " + ("on while on power, released on battery" if awake.cmd
                                          else "unavailable (needs macOS caffeinate)"), file=sys.stderr)

    with _journal(args.health_log) as journal:
        print(f"[nightrun] health log {journal.name}", file=sys.stderr)
        previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)}
        process = None
        started = time.monotonic()
        try:
            while True:
                health = probe.read()
                now = time.monotonic()
                elapsed = now - started
                progress = checkpoints.progress(elapsed) if checkpoints else None
                reason = guard.evaluate(health, now)
                story.sample(health)
                change = awake.update(not (health.battery.draining or guard.inferred_drain))
                if change:
                    story.note(change)
                if not reason and deadline and dt.datetime.now() >= deadline:
                    reason = f"deadline {deadline:%H:%M:%S} reached"
                reserve_seconds = guard.seconds_to_reserve()
                _record(journal, "sample", health=asdict(health), progress=progress, inferred_battery_drain=guard.inferred_drain,
                        seconds_to_reserve=reserve_seconds)
                _show_sample(health, progress, reserve_seconds, elapsed, dynamic)

                if process is not None and process.poll() is not None:
                    result, status, reason = _exit_code(process.returncode), "finished", None
                    break
                if interrupt or reason:
                    result, status = (128 + interrupt, "interrupted") if interrupt else (PAUSED, "paused")
                    reason = signal.Signals(interrupt).name if interrupt else reason
                    if process is not None:
                        if dynamic:
                            print(file=sys.stderr)
                        print(f"[nightrun] {reason}. Requesting job shutdown.", file=sys.stderr)
                        _stop(process, args.stop_grace, signal.SIGINT)
                    break
                if process is None:
                    process = launch()
                    started = time.monotonic()

                next_sample = time.monotonic() + args.interval
                if deadline:  # wake up on time for the deadline, not up to one interval late
                    left = (deadline - dt.datetime.now()).total_seconds()
                    next_sample = min(next_sample, time.monotonic() + max(0.0, left))
                while not interrupt and (remaining := next_sample - time.monotonic()) > 0:
                    try:
                        process.wait(timeout=min(1, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if process.returncode is not None:
                    result, status, reason = _exit_code(process.returncode), "finished", None
                    break
        except BaseException:
            if process is not None and process.poll() is None:
                _stop(process, args.stop_grace, signal.SIGINT)
            raise
        finally:
            awake.stop()
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            if dynamic:
                print(file=sys.stderr)

        elapsed = time.monotonic() - started
        progress = checkpoints.progress(elapsed) if checkpoints else None
        _record(journal, status, reason=reason, exit_code=result, elapsed_seconds=round(elapsed, 1),
                progress=progress)
        journal.flush()
        os.fsync(journal.fileno())
        summary = f"[nightrun] {status} after {_human(elapsed)}"
        if progress:
            summary += f" · {progress['done']}/{progress['total']} checkpoints"
        if reason:
            summary += f" · {reason}"
        print(summary, file=sys.stderr, flush=True)

        if reason:
            story.note(f"stopped: {reason}")
        report = Path(args.summary) if getattr(args, "summary", None) else Path(journal.name).with_suffix(".md")
        try:
            write_summary(report, story, status, reason, result, elapsed, progress, awake,
                          resume=getattr(args, "resume_cmd", "nightrun run ..."))
            print(f"[nightrun] summary {report}", file=sys.stderr, flush=True)
        except OSError as exc:
            print(f"[nightrun] could not write summary: {exc}", file=sys.stderr)

        if getattr(args, "sleep_after", False):
            if status == "interrupted":
                print("[nightrun] not sleeping: you stopped the run yourself.", file=sys.stderr)
            elif process is not None and process.poll() is None:
                print("[nightrun] not sleeping: the job is still running.", file=sys.stderr)
            else:
                print(f"[nightrun] {sleep_mac()}", file=sys.stderr, flush=True)
        return result
