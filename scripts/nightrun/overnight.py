"""Overnight mode: keep awake on power, stop at a deadline, write a morning summary, optionally sleep."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .common import IS_MAC, _human
from .telemetry import Health

THERMAL_ORDER = ["nominal", "fair", "serious", "critical"]


class Awake:
    """Keep the Mac from idle-sleeping, but only while it is on power.

    Uses `caffeinate -i -w <our pid>`: -i blocks idle sleep only (the display can still turn off and
    closing the lid still sleeps the Mac), and -w makes caffeinate exit on its own if nightrun dies."""

    def __init__(self, wanted: bool):
        self.wanted = wanted
        self.cmd = shutil.which("caffeinate") if wanted and IS_MAC else None
        self.proc = None
        self.on_since = None
        self.seconds_on = 0.0

    def update(self, on_power: bool) -> str | None:
        if not self.cmd:
            return None
        if on_power and self.proc is None:
            self.proc = subprocess.Popen([self.cmd, "-i", "-w", str(os.getpid())])
            self.on_since = time.monotonic()
            return "keep-awake on (on power)"
        if not on_power and self.proc is not None:
            self.stop()
            return "keep-awake released (running on battery)"
        return None

    def stop(self) -> None:
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None
        if self.on_since is not None:
            self.seconds_on += time.monotonic() - self.on_since
            self.on_since = None


def parse_until(text: str | None, now: dt.datetime | None = None) -> dt.datetime | None:
    """`07:00` (the next time the clock shows it) or a duration from now: `+90m`, `+2h`, `+30s`."""
    if not text:
        return None
    now = now or dt.datetime.now()
    rel = re.fullmatch(r"\+(\d+)([smh])", text.strip())
    if rel:
        unit = {"s": "seconds", "m": "minutes", "h": "hours"}[rel.group(2)]
        return now + dt.timedelta(**{unit: int(rel.group(1))})
    clock = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not clock or int(clock.group(1)) > 23 or int(clock.group(2)) > 59:
        raise SystemExit(f"--until: use HH:MM or +N[s|m|h], not {text!r}")
    target = now.replace(hour=int(clock.group(1)), minute=int(clock.group(2)), second=0, microsecond=0)
    return target if target > now else target + dt.timedelta(days=1)


class Story:
    """What the morning summary needs, collected while the job runs."""

    def __init__(self):
        self.start = dt.datetime.now().astimezone()
        self.battery: list[int] = []
        self.thermal: list[str] = []
        self.events: list[str] = []

    def sample(self, health: Health) -> None:
        if health.battery.percent is not None:
            self.battery.append(health.battery.percent)
        if health.thermal:
            self.thermal.append(health.thermal)

    def note(self, text: str) -> None:
        self.events.append(f"{dt.datetime.now():%H:%M} {text}")


def write_summary(path: Path, story: Story, status: str, reason, result: int, elapsed: float,
                  progress, awake: Awake, resume: str) -> None:
    end = dt.datetime.now().astimezone()
    verdict = {"finished": "Finished" if result == 0 else f"Finished with exit code {result}",
               "paused": "Paused", "interrupted": "Stopped by a signal"}.get(status, status)
    lines = [f"# Nightrun summary: {verdict}", "",
             f"- When: {story.start:%Y-%m-%d %H:%M} to {end:%H:%M} ({_human(elapsed)})"]
    if reason:
        lines.append(f"- Why it stopped: {reason}")
    if progress:
        lines.append(f"- Items saved: {progress['done']} of {progress['total']}")
    if story.battery:
        lines.append(f"- Battery: {story.battery[0]}% at start, {story.battery[-1]}% at end, "
                     f"lowest {min(story.battery)}%")
    if story.thermal:
        worst = max(story.thermal, key=lambda t: THERMAL_ORDER.index(t) if t in THERMAL_ORDER else -1)
        lines.append(f"- Heat: worst macOS thermal state was {worst}")
    if awake.wanted:
        lines.append(f"- Kept awake on power for {_human(awake.seconds_on)}" if awake.cmd
                     else "- Keep-awake unavailable (needs macOS `caffeinate`)")
    unfinished = status != "finished" or result != 0 or bool(progress and progress["done"] < progress["total"])
    if unfinished:
        lines += ["", "## Resume", "", "Run the same command again. Saved items are skipped:", "",
                  "```bash", resume, "```"]
    if story.events:
        lines += ["", "## Events", ""] + [f"- {e}" for e in story.events]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def sleep_mac() -> str:
    if os.environ.get("NIGHTRUN_DRY_SLEEP"):
        return "would sleep the Mac now (NIGHTRUN_DRY_SLEEP is set)"
    if not IS_MAC:
        return "--sleep-after works on macOS only; not sleeping"
    subprocess.run(["/usr/bin/pmset", "sleepnow"], capture_output=True)
    return "asked macOS to sleep"
