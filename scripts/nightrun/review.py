from __future__ import annotations

import datetime as dt
import glob
import json
import os
import re
import time
from pathlib import Path

from .common import HOME, STATE, _human


READ_ONLY = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "NotebookRead"}


def _ts(s: str) -> float:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def parse_transcript(path: Path) -> dict:
    calls: dict[str, dict] = {}
    order: list[str] = []
    turns: list[list[str]] = []  # tool ids per assistant message
    msg_tools: dict[str, list[str]] = {}
    usage: dict[str, dict] = {}
    first = last = None
    user_texts = 0
    for line in path.read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = e.get("timestamp")
        if not ts:
            continue
        t = _ts(ts)
        first = t if first is None else min(first, t)
        last = t if last is None else max(last, t)
        msg = e.get("message") or {}
        content = msg.get("content")
        if e.get("type") == "assistant":
            mid = msg.get("id") or e.get("uuid")
            if msg.get("usage"):
                usage[mid] = msg["usage"]
            for c in content if isinstance(content, list) else []:
                if c.get("type") == "tool_use":
                    calls[c["id"]] = {"id": c["id"], "name": c.get("name"), "input": c.get("input") or {},
                                      "start": t, "end": None, "error": False,
                                      "agent": e.get("isSidechain", False)}
                    order.append(c["id"])
                    if mid not in msg_tools:
                        msg_tools[mid] = []
                        turns.append(msg_tools[mid])
                    msg_tools[mid].append(c["id"])
        elif e.get("type") == "user":
            if isinstance(content, str):
                user_texts += 1
                turns.append([])
            for c in content if isinstance(content, list) else []:
                if c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
                    k = calls[c["tool_use_id"]]
                    k["end"] = t
                    k["error"] = bool(c.get("is_error"))
                elif c.get("type") == "text":
                    user_texts += 1
                    turns.append([])
    for k in calls.values():
        k["dur"] = (k["end"] - k["start"]) if k["end"] else 0.0
    return {"calls": [calls[i] for i in order], "turns": turns, "usage": usage,
            "first": first, "last": last}


def _label(c: dict) -> str:
    i = c["input"]
    x = i.get("command") or i.get("file_path") or i.get("pattern") or i.get("url") or \
        i.get("description") or i.get("query") or ""
    return re.sub(r"\s+", " ", str(x))[:70]


def analyse(t: dict) -> dict:
    calls = t["calls"]
    findings = []
    # 1. sequential read-only calls that could have been one parallel batch
    run = []
    for turn in t["turns"] + [[]]:
        names = [next(c for c in calls if c["id"] == i)["name"] for i in turn]
        if len(turn) == 1 and names[0] in READ_ONLY:
            run.append(turn[0])
            continue
        if len(run) >= 3:
            findings.append({"kind": "parallel", "ids": run[:],
                             "text": f"{len(run)} read-only calls ran one per turn; batch them in one message"})
        run = [turn[0]] if len(turn) == 1 and names and names[0] in READ_ONLY else []
    # 2. retried identical commands
    seen: dict[str, int] = {}
    for c in calls:
        if c["name"] == "Bash":
            seen[c["input"].get("command", "")] = seen.get(c["input"].get("command", ""), 0) + 1
    for cmd, n in seen.items():
        if n >= 2 and cmd:
            findings.append({"kind": "rerun", "text": f"same command ran {n} times: {cmd[:80]}"})
    # 3. errors and risky patterns
    for c in calls:
        cmd = c["input"].get("command", "") if c["name"] == "Bash" else ""
        if c["error"]:
            findings.append({"kind": "error", "text": f"{c['name']} failed: {_label(c)}"})
        if re.search(r"\b(cat|ls|wc|grep)\b[^|;]*\*/", cmd):
            findings.append({"kind": "glob", "text": "wide */ glob can exceed the argument limit; "
                             "use find -print0 | xargs -0: " + cmd[:80]})
        if re.search(r"\bsleep\s+\d{2,}", cmd):
            findings.append({"kind": "sleep", "text": "long sleep used for waiting; prefer a "
                             "background job with a completion notice: " + cmd[:80]})
        if re.search(r"\b(blender|make|gradle|pytest|python)\b", cmd) and not re.search(
                r"taskpolicy|nice|--threads|-t \d|-j ?\d|--max-workers|-n ?\d", cmd) and c["dur"] > 60:
            findings.append({"kind": "unlimited", "text": f"heavy command ran {_human(c['dur'])} "
                             f"without thread or priority limits: {cmd[:80]}"})
    # 4. slowest steps
    slow = sorted(calls, key=lambda c: -c["dur"])[:10]
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for u in t["usage"].values():
        tok["input"] += u.get("input_tokens", 0)
        tok["output"] += u.get("output_tokens", 0)
        tok["cache_read"] += u.get("cache_read_input_tokens", 0)
        tok["cache_write"] += u.get("cache_creation_input_tokens", 0)
    by_tool: dict[str, list] = {}
    for c in calls:
        by_tool.setdefault(c["name"], [0, 0.0])
        by_tool[c["name"]][0] += 1
        by_tool[c["name"]][1] += c["dur"]
    wall = (t["last"] - t["first"]) if t["first"] else 0
    return {"wall_seconds": round(wall, 1), "tool_seconds": round(sum(c["dur"] for c in calls), 1),
            "tool_calls": len(calls), "errors": sum(c["error"] for c in calls),
            "tokens": tok, "by_tool": {k: {"calls": v[0], "seconds": round(v[1], 1)} for k, v in by_tool.items()},
            "slowest": [{"tool": c["name"], "seconds": round(c["dur"], 1), "what": _label(c)} for c in slow],
            "findings": findings}


def gantt(t: dict, limit: int = 40) -> str:
    calls = sorted([c for c in t["calls"] if c["dur"] > 0], key=lambda c: -c["dur"])[:limit]
    calls.sort(key=lambda c: c["start"])
    lines = ["```mermaid", "gantt", "  dateFormat X", "  axisFormat %H:%M"]
    sec = None
    for n, c in enumerate(calls):
        if c["name"] != sec:
            sec = c["name"]
            lines.append(f"  section {sec}")
        label = re.sub(r"[:#;]", " ", _label(c))[:40] or c["name"]
        lines.append(f"  {label} :s{n}, {int(c['start'])}, {max(1, int(round(c['dur'])))}s")
    lines.append("```")
    return "\n".join(lines)


def transcripts() -> list[Path]:
    root = Path(os.environ.get("NIGHTRUN_TRANSCRIPTS", HOME / ".claude" / "projects"))
    return [Path(p) for p in glob.glob(str(root / "*" / "*.jsonl"))]


def _span(path: Path) -> float:
    """Seconds between the first and last timestamp, read cheaply from both ends."""
    first = last = None
    with open(path, "rb") as f:
        for line in f:
            m = re.search(rb'"timestamp":\s*"([^"]+)"', line)
            if m:
                first = _ts(m.group(1).decode())
                break
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 200_000))
        for line in f.read().splitlines():
            m = re.search(rb'"timestamp":\s*"([^"]+)"', line)
            if m:
                last = _ts(m.group(1).decode())
    return (last - first) if first and last else 0.0


def latest_transcript(min_idle: float = 120.0) -> Path:
    """Most recent session that is not still being written (skips the current one)."""
    files = sorted(transcripts(), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit("no Claude Code transcripts found under ~/.claude/projects")
    now = time.time()
    for p in files:
        if now - p.stat().st_mtime >= min_idle:
            return p
    return files[0]


def cmd_sessions(a) -> int:
    files = sorted(transcripts(), key=lambda p: p.stat().st_mtime, reverse=True)[: a.limit]
    print(f"{'modified':16}  {'span':>8}  {'size':>8}  path")
    for p in files:
        st = p.stat()
        when = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        print(f"{when:16}  {_human(_span(p)):>8}  {st.st_size / 1e6:6.1f}MB  {p}")
    return 0


def cmd_review(a) -> int:
    path = Path(a.transcript).expanduser() if a.transcript else latest_transcript()
    t = parse_transcript(path)
    r = analyse(t)
    r["transcript"] = str(path)
    r["label"] = a.label
    r["date"] = dt.datetime.now().isoformat(timespec="seconds")
    prev = None
    if a.label:
        STATE.mkdir(parents=True, exist_ok=True)
        hist = STATE / "runs.jsonl"
        if hist.exists():
            for line in hist.read_text().splitlines():
                row = json.loads(line)
                if row.get("label") == a.label:
                    prev = row
        with open(hist, "a") as f:
            f.write(json.dumps({k: r[k] for k in ("label", "date", "wall_seconds", "tool_seconds",
                                                    "tool_calls", "errors", "tokens", "transcript")},
                               default=float) + "\n")
    if a.json:
        print(json.dumps(r, indent=2, default=float))
        return 0
    tk = r["tokens"]
    out = [f"# Run review: {path.name}", "",
           f"- Session span (first to last message): {_human(r['wall_seconds'])}; time inside tools: {_human(r['tool_seconds'])}",
           f"- Tool calls: {r['tool_calls']} ({r['errors']} failed)",
           f"- Tokens: {tk['input']:,} in, {tk['output']:,} out, {tk['cache_read']:,} cache read"]
    if prev:
        d = r["wall_seconds"] - prev["wall_seconds"]
        out.append(f"- Versus last '{a.label}' run ({prev['date']}): wall time "
                   f"{'+' if d >= 0 else '-'}{_human(abs(d))}, tool calls "
                   f"{r['tool_calls'] - prev['tool_calls']:+d}")
    out += ["", "## Time per tool", "| Tool | Calls | Time |", "|---|---|---|"]
    for k, v in sorted(r["by_tool"].items(), key=lambda kv: -kv[1]["seconds"]):
        out.append(f"| {k} | {v['calls']} | {_human(v['seconds'])} |")
    out += ["", "## Slowest steps", "| Tool | Time | What |", "|---|---|---|"]
    for s in r["slowest"]:
        out.append(f"| {s['tool']} | {_human(s['seconds'])} | `{s['what']}` |")
    out += ["", "## Findings"]
    out += [f"- **{f['kind']}**: {f['text']}" for f in r["findings"]] or ["- none"]
    out += ["", "## Timeline (slowest 40 steps)", gantt(t)]
    text = "\n".join(out)
    if a.out:
        Path(a.out).write_text(text)
        print(f"Report written to {a.out}")
    else:
        print(text)
    return 0
