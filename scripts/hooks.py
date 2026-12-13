#!/usr/bin/env python3
"""Nightrun hooks. Warn only: they never block a tool call or force Claude to continue.

  hooks.py pre-bash       PreToolUse(Bash): before a heavy command, warn if the machine is busy or hot
  hooks.py session-start  SessionStart: load .nightrun/lessons.md into context
  hooks.py stop           Stop: after a long session, suggest a run review (once per session)

Any internal error exits 0 silently, so a hook bug can never break the user's session.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HEAVY_CMD = re.compile(
    r"(^|[\s;&|(])(blender|make|ninja|cmake --build|gradle|gradlew|mvn|cargo build|cargo test|"
    r"pytest|tox|nox|npm (run )?(build|test)|pnpm (run )?(build|test)|yarn (build|test)|"
    r"ffmpeg|ollama run|llama|torchrun|accelerate launch|python3? .*(train|render|bench|batch|scrape))\b")
QUICK = re.compile(r"(\s|^)(-v|-V|--version|--help|-h|help|--dry-run)(\s|$)")
LIMITED = re.compile(r"taskpolicy|\bnice\b|nightrun run|--threads|-t \d|-j ?\d|--max-workers|-n ?\d")
LONG_SESSION_SECONDS = 30 * 60


def emit(obj: dict) -> None:
    print(json.dumps(obj))


def pre_bash(inp: dict) -> None:
    cmd = (inp.get("tool_input") or {}).get("command", "")
    if not HEAVY_CMD.search(cmd) or QUICK.search(cmd):
        return
    from nightrun.load import heavy_processes, thermal
    heavy = heavy_processes()
    therm = thermal()
    notes = []
    if len(heavy) >= 2:
        names = ", ".join(f"{h['name']} ({h['cpu']:.0f}%)" for h in heavy[:4])
        notes.append(f"{len(heavy)} heavy jobs already running: {names}. Limit is 2; wait or shrink this job.")
    if therm.startswith("WARNING"):
        notes.append(f"Thermal {therm}.")
    if not LIMITED.search(cmd):
        notes.append("Consider `nightrun run --threads 4 -- <command>` to cap threads and lower priority.")
    if notes and (len(heavy) >= 2 or therm.startswith("WARNING") or not LIMITED.search(cmd)):
        emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                     "additionalContext": "[nightrun] " + " ".join(notes)}})


def session_start(inp: dict) -> None:
    project = os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or "."
    from nightrun.lessons import read_lessons
    text = read_lessons(project).strip()
    if text:
        emit({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                     "additionalContext": text[:6000]}})


def stop(inp: dict) -> None:
    if inp.get("stop_hook_active"):
        return
    path = inp.get("transcript_path")
    sid = inp.get("session_id") or "unknown"
    if not path or not Path(path).exists():
        return
    data = Path(os.environ.get("CLAUDE_PLUGIN_DATA") or Path.home() / ".nightrun")
    marker = data / "reminded" / sid
    if marker.exists():
        return
    from nightrun.review import _span
    if _span(Path(path)) < LONG_SESSION_SECONDS:
        return
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1")
    emit({"systemMessage": "Nightrun: this was a long session. Run /nightrun-ai:review to see where time went "
                           "and save lessons for next time."})


def main() -> int:
    try:
        inp = json.load(sys.stdin) if not sys.stdin.isatty() else {}
        {"pre-bash": pre_bash, "session-start": session_start, "stop": stop}[sys.argv[1]](inp)
    except Exception:  # noqa: BLE001 - a hook must never break the session
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
