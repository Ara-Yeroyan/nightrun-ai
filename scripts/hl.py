#!/usr/bin/env python3
"""Nightrun: plan, run and review big local jobs for AI coding agents.

Standard library only. Subcommands:
  load       how busy and hot the machine is; says GO or WAIT
  estimate   predict total time from a timed sample
  find       look for an existing local copy of a download (with checksum)
  register   store a downloaded file in the shared folder with a .sha256
  plan       group steps into waves that can run in parallel
  run        run a command with limited threads and lower priority
  disk       check free space before a big job
  clash      list other agent sessions and their working folders
  cleanup    list or stop processes started through `hl.py run`
  review     analyse an agent session transcript (timeline, waste, cost)
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get("NIGHTRUN_HOME", HOME / ".nightrun"))
IS_MAC = platform.system() == "Darwin"
HEAVY_NAMES = ("blender", "python", "node", "java", "gradle", "clang", "gcc", "cc1",
               "rustc", "cargo", "go", "ffmpeg", "torch", "ollama", "llama", "make", "ninja")


# ---------------------------------------------------------------- helpers
def _sh(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _human(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m" if h else (f"{m}m {s}s" if m else f"{s}s")


def _size(text: str) -> int:
    m = re.fullmatch(r"\s*([\d.]+)\s*([KMGT]?)B?\s*", text, re.I)
    if not m:
        raise SystemExit(f"cannot read size: {text}")
    return int(float(m.group(1)) * 1024 ** "_KMGT".index((m.group(2) or "_").upper()))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- load
def heavy_processes(threshold: float = 50.0) -> list[dict]:
    out = _sh(["ps", "-Ao", "pid=,pcpu=,etime=,comm="])
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, pcpu, etime, comm = parts
        try:
            cpu = float(pcpu)
        except ValueError:
            continue
        name = os.path.basename(comm).lower()
        if cpu >= threshold and any(n in name for n in HEAVY_NAMES):
            rows.append({"pid": int(pid), "cpu": cpu, "elapsed": etime, "name": name})
    return sorted(rows, key=lambda r: -r["cpu"])


def thermal() -> str:
    if not IS_MAC:
        return "unknown (thermal check is macOS only)"
    out = _sh(["pmset", "-g", "therm"])
    if "No thermal warning level has been recorded" in out and "No performance warning" in out:
        return "normal"
    return "WARNING: " + " ".join(out.split())[:200] if out else "unknown"


def cmd_load(a) -> int:
    cores = os.cpu_count() or 1
    load1 = os.getloadavg()[0]
    heavy = heavy_processes(a.threshold)
    therm = thermal()
    go = len(heavy) < a.max_heavy and not therm.startswith("WARNING")
    res = {"cores": cores, "load1": round(load1, 2), "heavy_jobs": heavy,
           "max_heavy": a.max_heavy, "thermal": therm, "verdict": "GO" if go else "WAIT"}
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Load {load1:.1f} on {cores} cores. Thermal: {therm}.")
        print(f"Heavy jobs running: {len(heavy)} (limit {a.max_heavy})")
        for r in heavy:
            print(f"  pid {r['pid']:>7}  {r['cpu']:5.0f}%  {r['elapsed']:>10}  {r['name']}")
        print(f"Verdict: {res['verdict']}" + ("" if go else
              " (wait for a job to finish, or shrink this one)"))
    return 0 if go else 3


# ---------------------------------------------------------------- estimate
def cmd_estimate(a) -> int:
    if a.cmd:
        t0 = time.monotonic()
        rc = subprocess.call(a.cmd)
        sample = time.monotonic() - t0
        print(f"Sample command took {sample:.1f}s (exit {rc}). [measured]")
    elif a.sample_seconds is not None:
        sample = a.sample_seconds
    else:
        raise SystemExit("give --sample-seconds or a command after --")
    per_item = sample / a.sample_items
    total_cpu = per_item * a.total_items
    wall = total_cpu / max(1, a.procs)
    print(f"Per item: {per_item:.2f}s. Items: {a.total_items}.")
    print(f"Estimate: {a.procs} process(es) x {a.cores} core(s) x ~{_human(wall)}")
    if a.procs * a.cores > 2 or wall > 300:
        print("Note: more than 2 cores or longer than 5 min. Tell the user before starting.")
    return 0


# ---------------------------------------------------------------- downloads
def search_dirs() -> list[Path]:
    env = os.environ.get("NIGHTRUN_SEARCH_DIRS")
    dirs = [Path(p).expanduser() for p in env.split(os.pathsep)] if env else [
        STATE / "downloads", HOME / "Downloads", Path("/tmp"), Path(os.environ.get("TMPDIR", "/tmp"))]
    return [d for d in dict.fromkeys(dirs) if d.is_dir()]


def cmd_find(a) -> int:
    pat = a.name.lower()
    hits = []
    for d in search_dirs():
        base_depth = len(d.parts)
        for root, dnames, fnames in os.walk(d):
            if len(Path(root).parts) - base_depth >= a.depth:
                dnames[:] = []
            for n in fnames + dnames:
                if pat in n.lower() and not n.endswith(".sha256"):
                    hits.append(Path(root) / n)
    if not hits:
        print(f"No local copy of '{a.name}' in: " + ", ".join(map(str, search_dirs())))
        return 1
    for h in hits:
        line = str(h)
        if h.is_file():
            side = h.with_name(h.name + ".sha256")
            digest = sha256(h) if a.checksum or a.expect else None
            if digest:
                line += f"  sha256={digest[:16]}…"
            if a.expect:
                line += "  MATCH" if digest == a.expect.lower() else "  DIFFERENT"
            elif side.exists():
                line += "  (has .sha256)"
        print(line)
    return 0


def cmd_register(a) -> int:
    src = Path(a.file).expanduser()
    dest_dir = STATE / "downloads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (a.as_name or src.name)
    if dest.exists():
        raise SystemExit(f"already registered: {dest}")
    shutil.copy2(src, dest)
    digest = sha256(dest)
    dest.with_name(dest.name + ".sha256").write_text(f"{digest}  {dest.name}\n")
    print(f"Registered {dest}\nsha256 {digest}")
    return 0


# ---------------------------------------------------------------- plan
def plan_waves(steps: list[dict]) -> tuple[list[list[str]], list[str]]:
    ids = {s["id"] for s in steps}
    for s in steps:
        for n in s.get("needs", []):
            if n not in ids:
                raise ValueError(f"step {s['id']} needs unknown step {n}")
    done: set[str] = set()
    waves: list[list[str]] = []
    left = {s["id"]: s for s in steps}
    while left:
        ready = [i for i, s in left.items() if set(s.get("needs", [])) <= done]
        if not ready:
            raise ValueError("dependency cycle among: " + ", ".join(left))
        # steps that write the same file cannot share a wave
        wave, used = [], set()
        for i in ready:
            files = set(left[i].get("files", []))
            if files & used:
                continue
            wave.append(i)
            used |= files
        waves.append(wave)
        done |= set(wave)
        for i in wave:
            del left[i]
    notes = []
    for w in waves:
        heavy = [i for i in w if next(s for s in steps if s["id"] == i).get("heavy")]
        if len(heavy) > 2:
            notes.append(f"wave {w}: {len(heavy)} heavy steps; run at most 2 at once")
    return waves, notes


def cmd_plan(a) -> int:
    steps = json.loads(Path(a.file).read_text()) if a.file != "-" else json.load(sys.stdin)
    waves, notes = plan_waves(steps)
    for n, w in enumerate(waves, 1):
        print(f"Wave {n} (parallel): {', '.join(w)}")
    for n in notes:
        print("Note:", n)
    if a.mermaid:
        print("\n```mermaid\nflowchart LR")
        for s in steps:
            print(f'  {s["id"]}["{s.get("title", s["id"])}"]')
            for d in s.get("needs", []):
                print(f"  {d} --> {s['id']}")
        print("```")
    return 0


# ---------------------------------------------------------------- run
def cmd_run(a) -> int:
    if not a.cmd:
        raise SystemExit("usage: hl.py run [--threads N] [--background] -- command ...")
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
        print(f"[nightrun-ai] {therm}", file=sys.stderr)
    log = None
    if a.log:
        log = open(a.log, "ab")
        print(f"[nightrun-ai] logging to {a.log}", file=sys.stderr)
    p = subprocess.Popen(cmd, env=env, stdout=log or None, stderr=subprocess.STDOUT if log else None)
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "started.jsonl", "a") as f:
        f.write(json.dumps({"pid": p.pid, "cmd": a.cmd, "cwd": os.getcwd(),
                            "started": dt.datetime.now().isoformat(timespec="seconds")}) + "\n")
    return p.wait()


# ---------------------------------------------------------------- disk / clash / cleanup
def cmd_disk(a) -> int:
    free = shutil.disk_usage(a.path).free
    need = _size(a.need)
    print(f"Free on {a.path}: {free / 1e9:.1f} GB, needed: {need / 1e9:.1f} GB (+{a.margin}% margin)")
    ok = free >= need * (1 + a.margin / 100)
    print("OK" if ok else "NOT ENOUGH SPACE")
    return 0 if ok else 3


def _cwd(pid: int) -> str:
    out = _sh(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"])
    m = re.search(r"^n(.+)$", out, re.M)
    return m.group(1) if m else "?"


def cmd_clash(a) -> int:
    out = _sh(["ps", "-Ao", "pid=,etime=,comm="])
    sessions = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and re.search(r"(^|/)(claude|codex|cursor-agent)$", parts[2].strip()):
            sessions.append((int(parts[0]), parts[1], os.path.basename(parts[2].strip()), _cwd(int(parts[0]))))
    here = os.path.realpath(a.path)
    print(f"{len(sessions)} agent process(es):")
    clash = False
    for pid, et, name, cwd in sessions:
        same = cwd != "?" and (os.path.realpath(cwd).startswith(here) or here.startswith(os.path.realpath(cwd)))
        clash |= same and pid != os.getppid()
        print(f"  {name:12} pid {pid:>7} {et:>10}  {cwd}{'   <- same folder tree' if same else ''}")
    if clash:
        print("Warning: another agent works in this folder tree. Do not edit the same files.")
    return 0


def cmd_cleanup(a) -> int:
    f = STATE / "started.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []
    alive = []
    for r in rows:
        try:
            os.kill(r["pid"], 0)
            alive.append(r)
        except (ProcessLookupError, PermissionError):
            pass
    if not alive:
        print("No processes started by nightrun-ai are still running.")
        return 0
    for r in alive:
        print(f"pid {r['pid']}  since {r['started']}  {' '.join(r['cmd'])[:80]}")
        if a.stop:
            os.kill(r["pid"], 15)
            print("  stopped (SIGTERM)")
    if not a.stop:
        print("Run again with --stop to end them.")
    return 0


# ---------------------------------------------------------------- review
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


def latest_transcript() -> Path:
    root = HOME / ".claude" / "projects"
    files = [Path(p) for p in glob.glob(str(root / "*" / "*.jsonl"))]
    if not files:
        raise SystemExit(f"no transcripts under {root}")
    return max(files, key=lambda p: p.stat().st_mtime)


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


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="hl.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="sub", required=True)

    s = sp.add_parser("load"); s.set_defaults(f=cmd_load)
    s.add_argument("--max-heavy", type=int, default=2)
    s.add_argument("--threshold", type=float, default=50.0)
    s.add_argument("--json", action="store_true")

    s = sp.add_parser("estimate"); s.set_defaults(f=cmd_estimate)
    s.add_argument("--sample-seconds", type=float)
    s.add_argument("--sample-items", type=int, default=1)
    s.add_argument("--total-items", type=int, required=True)
    s.add_argument("--procs", type=int, default=1)
    s.add_argument("--cores", type=int, default=1)
    s.add_argument("cmd", nargs=argparse.REMAINDER)

    s = sp.add_parser("find"); s.set_defaults(f=cmd_find)
    s.add_argument("name"); s.add_argument("--expect", help="expected sha256")
    s.add_argument("--checksum", action="store_true"); s.add_argument("--depth", type=int, default=4)

    s = sp.add_parser("register"); s.set_defaults(f=cmd_register)
    s.add_argument("file"); s.add_argument("--as-name")

    s = sp.add_parser("plan"); s.set_defaults(f=cmd_plan)
    s.add_argument("file", help="JSON list of {id, title, needs[], files[], heavy} or - for stdin")
    s.add_argument("--mermaid", action="store_true")

    s = sp.add_parser("run"); s.set_defaults(f=cmd_run)
    s.add_argument("--threads", type=int, default=4)
    s.add_argument("--background", action="store_true", help="lowest priority (slower, coolest)")
    s.add_argument("--log")
    s.add_argument("cmd", nargs=argparse.REMAINDER)

    s = sp.add_parser("disk"); s.set_defaults(f=cmd_disk)
    s.add_argument("--need", required=True); s.add_argument("--path", default=".")
    s.add_argument("--margin", type=int, default=20)

    s = sp.add_parser("clash"); s.set_defaults(f=cmd_clash)
    s.add_argument("--path", default=".")

    s = sp.add_parser("cleanup"); s.set_defaults(f=cmd_cleanup)
    s.add_argument("--stop", action="store_true")

    s = sp.add_parser("review"); s.set_defaults(f=cmd_review)
    s.add_argument("transcript", nargs="?", help="session .jsonl (default: most recent)")
    s.add_argument("--label", help="job kind, to compare with the previous run of the same kind")
    s.add_argument("--out"); s.add_argument("--json", action="store_true")

    a = p.parse_args(argv)
    if getattr(a, "cmd", None) and a.cmd[:1] == ["--"]:
        a.cmd = a.cmd[1:]
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
