"""Resumable progress log for long batches (standard library only).

    from progress import Progress
    with Progress("results.jsonl") as p:
        for item in items:
            if p.done(item_id(item)):
                continue                      # finished in an earlier run
            result = work(item)
            p.write(item_id(item), result)    # one flushed JSON line per item

A crash costs one item, not the batch. NumPy and other odd types are converted.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _default(o):
    for attr in ("item", "tolist"):
        if hasattr(o, attr):
            return getattr(o, attr)()
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)


class Progress:
    def __init__(self, path: str | os.PathLike, key: str = "id"):
        self.path = Path(path)
        self.key = key
        self._done: set[str] = set()
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                try:
                    self._done.add(str(json.loads(line)[key]))
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue  # a half-written last line from a crash
        self._f = None

    def __enter__(self):
        self._f = open(self.path, "a+b")
        self._f.seek(0, os.SEEK_END)
        if self._f.tell():
            self._f.seek(-1, os.SEEK_END)
            if self._f.read(1) != b"\n":
                self._f.write(b"\n")  # Keep new records separate from a partial tail.
        return self

    def __exit__(self, *exc):
        if self._f:
            self._f.close()

    def done(self, item_id) -> bool:
        return str(item_id) in self._done

    def write(self, item_id, result) -> None:
        row = {self.key: item_id, "result": result}
        self._f.write((json.dumps(row, default=_default) + "\n").encode("utf-8"))
        self._f.flush()
        os.fsync(self._f.fileno())
        self._done.add(str(item_id))

    def rows(self) -> list[dict]:
        out = []
        for line in self.path.read_text().splitlines() if self.path.exists() else []:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    @property
    def count(self) -> int:
        return len(self._done)
