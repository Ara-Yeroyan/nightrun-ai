"""Lessons file: rules learned from past runs, read at the start of each session."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

HEADER = "# Nightrun lessons\n\nRules learned from earlier runs in this project. Follow them for big jobs.\n\n"


def lessons_path(project: str | os.PathLike = ".") -> Path:
    return Path(project) / ".nightrun" / "lessons.md"


def read_lessons(project=".") -> str:
    p = lessons_path(project)
    return p.read_text() if p.exists() else ""


def add_lesson(text: str, project=".") -> Path:
    p = lessons_path(project)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = p.read_text() if p.exists() else HEADER
    line = " ".join(text.split())
    if f"- {line} " in body or body.rstrip().endswith(f"- {line}") or f"- {line}\n" in body:
        return p
    p.write_text(body + f"- {line} ({dt.date.today().isoformat()})\n")
    return p


def cmd_lessons(a) -> int:
    if a.add:
        p = add_lesson(a.add, a.project)
        print(f"Saved to {p}")
        return 0
    text = read_lessons(a.project)
    print(text or f"No lessons yet ({lessons_path(a.project)}).")
    return 0
