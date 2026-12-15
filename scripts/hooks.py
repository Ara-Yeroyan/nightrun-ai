#!/usr/bin/env python3
"""Nightrun hooks. Warn only: they never block a tool call or force Claude to continue.

  hooks.py pre-bash       PreToolUse(Bash): before a heavy command, warn if the machine is busy or hot
  hooks.py session-start  SessionStart: load .nightrun/lessons.md into context
  hooks.py stop           Stop: after a long session, suggest a run review (once per session)

Add `--host claude|codex|cursor` (default claude). Each host gets replies in its own documented shape.
Cursor's shell hook must always answer {"permission": "allow"}, so nightrun never blocks a command there.
Any internal error exits 0 (and still allows on Cursor), so a hook bug can never break the user's session.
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


HOST = "claude"
EVENT = {"pre-bash": "PreToolUse", "session-start": "SessionStart"}


def emit(obj: dict) -> None:
    print(json.dumps(obj))


def context(mode: str, text: str) -> None:
    """Add text to the agent's context, in the host's format."""
    if HOST == "cursor":
        emit({"permission": "allow", "agent_message": text} if mode == "pre-bash" else {"additional_context": text})
    else:  # Claude Code and Codex share this shape
        emit({"hookSpecificOutput": {"hookEventName": EVENT[mode], "additionalContext": text}})


def plugin_root() -> str:
    for var in ("CLAUDE_PLUGIN_ROOT", "PLUGIN_ROOT", "CURSOR_PLUGIN_ROOT"):
        if os.environ.get(var):
            return os.environ[var]
    return str(Path(__file__).resolve().parent.parent)


def data_dir() -> Path:
    for var in ("CLAUDE_PLUGIN_DATA", "PLUGIN_DATA"):
        if os.environ.get(var):
            return Path(os.environ[var])
    return Path(os.environ.get("NIGHTRUN_HOME") or Path.home() / ".nightrun")


def pre_bash(inp: dict) -> None:
    cmd = inp.get("command") or (inp.get("tool_input") or {}).get("command", "")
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
        context("pre-bash", "[nightrun] " + " ".join(notes))


def session_start(inp: dict) -> None:
    roots = inp.get("workspace_roots") or []
    project = os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or (roots[0] if roots else ".")
    from nightrun.lessons import read_lessons
    text = read_lessons(project).strip()[:6000]
    if HOST != "claude":  # only Claude Code puts a plugin's bin/ on PATH
        cli = f'python3 -I "{plugin_root()}/bin/nightrun"'
        text = (f"[nightrun] If `nightrun` is not on PATH, run it as: {cli} <subcommand>\n\n" + text).strip()
    if text:
        context("session-start", text)


def stop(inp: dict) -> None:
    if inp.get("stop_hook_active"):
        return
    path = inp.get("transcript_path")
    sid = inp.get("session_id") or "unknown"
    if not path or not Path(path).exists():
        return
    marker = data_dir() / "reminded" / sid
    if marker.exists():
        return
    from nightrun.review import _span
    if _span(Path(path)) < LONG_SESSION_SECONDS:
        return
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1")
    how = "/nightrun-ai:review" if HOST == "claude" else "the run-review skill"
    emit({"systemMessage": f"Nightrun: this was a long session. Run {how} to see where time went "
                           "and save lessons for next time."})


def main() -> int:
    global HOST
    args = sys.argv[1:]
    if "--host" in args:
        i = args.index("--host")
        HOST = args[i + 1] if i + 1 < len(args) else HOST
        del args[i:i + 2]
    mode = args[0] if args else ""
    out = sys.stdout
    try:
        import io
        sys.stdout = buf = io.StringIO()
        inp = json.load(sys.stdin) if not sys.stdin.isatty() else {}
        {"pre-bash": pre_bash, "session-start": session_start, "stop": stop}[mode](inp)
        sys.stdout = out
        reply = buf.getvalue()
    except Exception:  # noqa: BLE001 - a hook must never break the session
        sys.stdout = out
        reply = ""
    if not reply and HOST == "cursor" and mode == "pre-bash":
        reply = json.dumps({"permission": "allow"}) + "\n"  # Cursor blocks on an empty reply
    out.write(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
