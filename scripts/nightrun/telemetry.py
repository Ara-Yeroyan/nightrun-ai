"""Read-only host telemetry. Unavailable readings are represented by None."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .common import IS_MAC

THERMAL_STATES = ("nominal", "fair", "serious", "critical")


def _probe(*args: str) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


@dataclass(frozen=True)
class Battery:
    source: str | None = None
    percent: int | None = None
    state: str | None = None

    @property
    def draining(self) -> bool:
        return self.source == "battery" or self.state == "discharging"


def parse_battery(text: str) -> Battery:
    source_names = {"AC Power": "ac", "Battery Power": "battery"}
    source_match = re.search(r"Now drawing from '([^']+)'", text)
    source = source_names.get(source_match[1]) if source_match else None
    match = re.search(r"(?m)^.*InternalBattery.*?\b(\d{1,3})%;\s*([^;\n]+)", text)
    if match and int(match[1]) <= 100:
        return Battery(source, int(match[1]), match[2].strip().lower())
    return Battery(source)


def _metric(value) -> float | None:
    if type(value) in (int, float) and abs(value) < float("inf"):
        return round(value, 1)
    return None


def _utilization(value) -> float | None:
    if isinstance(value, list) and len(value) >= 2:
        fraction = value[1]
        if type(fraction) in (int, float) and 0 <= fraction <= 1:
            return round(fraction * 100, 1)
    return None


@dataclass(frozen=True)
class Health:
    battery: Battery = Battery()
    thermal: str | None = None
    cpu_pct: float | None = None
    efficiency_cpu_pct: float | None = None
    performance_cpu_pct: float | None = None
    gpu_pct: float | None = None
    cpu_c: float | None = None
    gpu_c: float | None = None


def _apple_thermal() -> str | None:
    number = _probe("/usr/bin/osascript", "-l", "JavaScript", "-e",
                    'ObjC.import("Foundation"); Number($.NSProcessInfo.processInfo.thermalState)').strip()
    if number in ("0", "1", "2", "3"):
        return THERMAL_STATES[int(number)]
    return None


def _macmon_metrics(command: str) -> dict:
    output = _probe(command, "pipe", "-s", "1", "-i", "300")
    try:
        row = json.loads(output)
    except json.JSONDecodeError:
        return {}
    return row if isinstance(row, dict) else {}


def _mac_cpu() -> float | None:
    output = _probe("/usr/bin/top", "-l", "2", "-s", "1", "-n", "0")
    idle = re.findall(r"CPU usage: .*?([\d.]+)% idle", output)
    return round(100 - float(idle[-1]), 1) if idle else None


class HostProbe:
    def __init__(self):
        self.macmon = shutil.which("macmon") if IS_MAC else None
        self.previous_cpu = None

    def _linux_cpu(self) -> float | None:
        try:
            with Path("/proc/stat").open() as stats:
                ticks = [int(n) for n in stats.readline().split()[1:9]]
            total, idle = sum(ticks), ticks[3] + ticks[4]
        except (OSError, ValueError, IndexError):
            return None
        previous, self.previous_cpu = self.previous_cpu, (total, idle)
        if previous and total > previous[0]:
            pct = 100 * (1 - (idle - previous[1]) / (total - previous[0]))
            return round(pct, 1) if 0 <= pct <= 100 else None
        return None

    def read(self) -> Health:
        if not IS_MAC:
            cpu = self._linux_cpu() if sys.platform == "linux" else None
            return Health(cpu_pct=cpu)
        battery = parse_battery(_probe("/usr/bin/pmset", "-g", "batt"))
        thermal = _apple_thermal()
        row = _macmon_metrics(self.macmon) if self.macmon else {}
        temperatures = row.get("temp")
        temperatures = temperatures if isinstance(temperatures, dict) else {}
        efficiency = _utilization(row.get("ecpu_usage"))
        performance = _utilization(row.get("pcpu_usage"))
        cpu = _mac_cpu() if efficiency is None and performance is None else None
        return Health(battery, thermal, cpu, efficiency, performance,
                      _utilization(row.get("gpu_usage")), _metric(temperatures.get("cpu_temp_avg")),
                      _metric(temperatures.get("gpu_temp_avg")))
