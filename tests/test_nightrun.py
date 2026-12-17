import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from nightrun import load as _l, plan as _p, downloads as _d, review as _r  # noqa: E402
import types
hl = types.SimpleNamespace(plan_waves=_p.plan_waves, sha256=__import__("nightrun.common", fromlist=["x"]).sha256, analyse=_r.analyse, parse_transcript=_r.parse_transcript)
from nightrun.monitor import Checkpoints, Guard, PAUSED, run_monitored  # noqa: E402
from nightrun.progress import Progress  # noqa: E402
from nightrun.telemetry import Battery, Health, parse_battery  # noqa: E402

HL = [sys.executable, "-I", str(ROOT / "bin" / "nightrun")]


def run(*args, env=None):
    return subprocess.run(HL + list(args), capture_output=True, text=True, env=env)


class Plan(unittest.TestCase):
    def test_waves_and_file_conflict(self):
        steps = [{"id": "a"}, {"id": "b", "files": ["x"]}, {"id": "c", "files": ["x"]},
                 {"id": "d", "needs": ["a", "b"]}]
        waves, _ = hl.plan_waves(steps)
        self.assertEqual(waves[0], ["a", "b"])
        self.assertIn("c", waves[1])
        self.assertIn("d", waves[1])

    def test_cycle(self):
        with self.assertRaises(ValueError):
            hl.plan_waves([{"id": "a", "needs": ["b"]}, {"id": "b", "needs": ["a"]}])

    def test_heavy_note(self):
        _, notes = hl.plan_waves([{"id": i, "heavy": True} for i in "abc"])
        self.assertTrue(notes)


class ProgressTest(unittest.TestCase):
    def test_resume_and_odd_types(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "r.jsonl"
            with Progress(f) as p:
                p.write(1, {"v": {1, 2}})
            with open(f, "a") as h:
                h.write('{"id": 2, "res')  # crash mid-line
            p2 = Progress(f)
            self.assertTrue(p2.done(1))
            self.assertFalse(p2.done(2))
            self.assertEqual(p2.count, 1)
            with p2:
                p2.write(2, "finished after resume")
            self.assertEqual(Progress(f).count, 2)


class Monitor(unittest.TestCase):
    def test_battery_can_discharge_on_ac(self):
        battery = parse_battery("Now drawing from 'AC Power'\n -InternalBattery-0 (id=1) 8%; discharging; present: true")
        self.assertEqual(battery, Battery("ac", 8, "discharging"))
        self.assertIn("reserve 8%", Guard(8).evaluate(Health(battery), 0))
        self.assertIsNone(Guard(8).evaluate(Health(Battery("ac", 8, "charging")), 0))

    def test_falling_charge_on_ac_and_recovery(self):
        guard = Guard(15)
        for seconds, percent in ((0, 20), (60, 19), (120, 18), (180, 17)):
            self.assertIsNone(guard.evaluate(Health(Battery("ac", percent, "not charging")), seconds))
        self.assertEqual(guard.seconds_to_reserve(), 120)
        self.assertIn("reserve 15%", guard.evaluate(Health(Battery("ac", 15, "not charging")), 240))
        self.assertIsNone(guard.evaluate(Health(Battery("ac", 15, "charging")), 270))
        self.assertIsNone(guard.seconds_to_reserve())

    def test_critical_and_sustained_serious_thermal_pressure(self):
        guard = Guard(15)
        self.assertIsNone(guard.evaluate(Health(thermal="serious"), 0))
        self.assertIsNone(guard.evaluate(Health(thermal="fair"), 30))
        self.assertIsNone(guard.evaluate(Health(thermal="serious"), 60))
        self.assertIn("serious", guard.evaluate(Health(thermal="serious"), 120))
        self.assertIn("critical", Guard(15).evaluate(Health(thermal="critical"), 0))

    def test_progress_counts_new_complete_ids_for_eta(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "results.jsonl"
            path.write_bytes(b'{"id":1}\n{"id":2')
            reader = Checkpoints(str(path), 4)
            self.assertEqual(reader.progress(0), {"done": 1, "total": 4, "eta_seconds": None})
            with path.open("ab") as output:
                output.write(b'}\n{"id":1}\n{"id":3}\n')
            self.assertEqual(reader.progress(60), {"done": 3, "total": 4, "eta_seconds": 30})

    def test_low_battery_prevents_launch_and_records_pause(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "health.jsonl"
            args = types.SimpleNamespace(battery_reserve=8, checkpoints=None, log=None, health_log=path)
            with patch("nightrun.monitor.HostProbe") as probe:
                probe.return_value.read.return_value = Health(Battery("battery", 8, "discharging"))
                self.assertEqual(run_monitored(args, lambda: self.fail("launched with low battery")), PAUSED)
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([r["event"] for r in records], ["sample", "paused"])
            self.assertEqual(records[-1]["exit_code"], PAUSED)

    def test_running_job_can_checkpoint_on_guard_pause(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "health.jsonl"
            checkpoint = Path(d) / "results.jsonl"
            args = types.SimpleNamespace(battery_reserve=8, checkpoints=str(checkpoint), total_items=2,
                                         log=None, health_log=path, interval=1, stop_grace=3)
            code = r"""
import signal, sys, time
from pathlib import Path
path = Path(sys.argv[1])
def stop(*_):
    with path.open("a") as out:
        out.write('{"id":2}\n')
    raise SystemExit(0)
signal.signal(signal.SIGINT, stop)
path.write_text('{"id":1}\n')
time.sleep(20)
"""
            def launch():
                return subprocess.Popen([sys.executable, "-c", code, str(checkpoint)], start_new_session=True)

            def read():
                if checkpoint.exists():
                    return Health(Battery("battery", 8, "discharging"))
                return Health(Battery("ac", 40, "charging"))

            with patch("nightrun.monitor.HostProbe") as probe:
                probe.return_value.read.side_effect = read
                self.assertEqual(run_monitored(args, launch), PAUSED)
            final = json.loads(path.read_text().splitlines()[-1])
            self.assertEqual(final["progress"]["done"], 2)
            self.assertEqual(final["event"], "paused")


class Cli(unittest.TestCase):
    def test_load_runs(self):
        r = run("load", "--json")
        self.assertIn(r.returncode, (0, 3))
        self.assertIn(json.loads(r.stdout)["verdict"], ("GO", "WAIT"))

    def test_estimate(self):
        r = run("estimate", "--sample-seconds", "10", "--sample-items", "2", "--total-items", "100", "--procs", "2")
        self.assertIn("~4m 10s", r.stdout)

    def test_find_and_register(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, NIGHTRUN_HOME=d, NIGHTRUN_SEARCH_DIRS=d)
            src = Path(d) / "src" / "tool-1.2.3.zip"
            src.parent.mkdir()
            src.write_bytes(b"hello")
            self.assertEqual(run("register", str(src), env=env).returncode, 0)
            want = hl.sha256(src)
            r = run("find", "tool-1.2.3", "--expect", want, env=env)
            self.assertIn("MATCH", r.stdout)
            self.assertEqual(run("find", "nothing-here", env=env).returncode, 1)

    def test_disk(self):
        self.assertEqual(run("disk", "--need", "1K").returncode, 0)
        self.assertEqual(run("disk", "--need", "999999T").returncode, 3)

    def test_run_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, NIGHTRUN_HOME=d)
            r = run("run", "--threads", "2", "--", sys.executable, "-c",
                    "import os;print(os.environ['OMP_NUM_THREADS'])", env=env)
            self.assertEqual(r.returncode, 0)
            self.assertIn("2", r.stdout)
            self.assertTrue((Path(d) / "started.jsonl").exists())
            self.assertIn("No processes", run("cleanup", env=env).stdout)


def _line(**k):
    return json.dumps(k)


class Review(unittest.TestCase):
    def transcript(self, d):
        rows = [
            _line(type="user", timestamp="2026-12-13T10:00:00Z", message={"content": "go"}),
        ]
        t = 1
        for i in range(4):  # 4 single read-only calls, one per turn
            rows.append(_line(type="assistant", timestamp=f"2026-12-13T10:00:{t:02d}Z",
                              message={"id": f"m{i}", "usage": {"input_tokens": 10, "output_tokens": 5},
                                       "content": [{"type": "tool_use", "id": f"r{i}", "name": "Read",
                                                    "input": {"file_path": f"/f{i}"}}]}))
            rows.append(_line(type="user", timestamp=f"2026-12-13T10:00:{t + 1:02d}Z",
                              message={"content": [{"type": "tool_result", "tool_use_id": f"r{i}"}]}))
            t += 2
        for i in range(2):  # same slow unlimited command twice, second fails
            rows.append(_line(type="assistant", timestamp=f"2026-12-13T10:0{1 + i * 3}:00Z",
                              message={"id": f"b{i}", "content": [{"type": "tool_use", "id": f"x{i}", "name": "Bash",
                                                                   "input": {"command": "python train.py"}}]}))
            rows.append(_line(type="user", timestamp=f"2026-12-13T10:0{3 + i * 3}:00Z",
                              message={"content": [{"type": "tool_result", "tool_use_id": f"x{i}",
                                                    "is_error": i == 1}]}))
        p = Path(d) / "s.jsonl"
        p.write_text("\n".join(rows) + "\nnot json\n")
        return p

    def test_findings(self):
        with tempfile.TemporaryDirectory() as d:
            r = hl.analyse(hl.parse_transcript(self.transcript(d)))
            kinds = {f["kind"] for f in r["findings"]}
            self.assertEqual(kinds, {"parallel", "rerun", "error", "unlimited"})
            self.assertEqual(r["tool_calls"], 6)
            self.assertEqual(r["tokens"]["input"], 40)
            self.assertEqual(r["slowest"][0]["seconds"], 120.0)

    def test_cli_compare(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, NIGHTRUN_HOME=d)
            p = self.transcript(d)
            run("review", str(p), "--label", "train", env=env)
            r = run("review", str(p), "--label", "train", env=env)
            self.assertIn("Versus last 'train' run", r.stdout)
            self.assertIn("```mermaid", r.stdout)


HOOKS = [sys.executable, "-I", str(ROOT / "scripts" / "hooks.py")]


def hook(name, payload, env=None, host=None):
    extra = ["--host", host] if host else []
    return subprocess.run(HOOKS + [name] + extra, input=json.dumps(payload), capture_output=True, text=True, env=env)


class V02(unittest.TestCase):
    def test_smoke_pass_and_fail(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "o.jsonl"
            ok = run("smoke", "--expect", str(out), "--total-items", "10", "--", sys.executable, "-c",
                     f"import os,json;open({str(out)!r},'w').write(json.dumps({{'n':os.environ['NIGHTRUN_LIMIT']}})+'\\n')")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("PASSED", ok.stdout)
            bad = run("smoke", "--expect", str(Path(d) / "missing.json"), "--", sys.executable, "-c", "pass")
            self.assertEqual(bad.returncode, 1)
            self.assertIn("was not created", bad.stdout)

    def test_lessons_dedupe(self):
        with tempfile.TemporaryDirectory() as d:
            run("lessons", "--project", d, "--add", "use find with xargs")
            run("lessons", "--project", d, "--add", "use find with xargs")
            text = (Path(d) / ".nightrun" / "lessons.md").read_text()
            self.assertEqual(text.count("use find with xargs"), 1)

    def test_sessions_and_latest_skips_active(self):
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d) / "p"
            proj.mkdir()
            old, new = proj / "old.jsonl", proj / "new.jsonl"
            for f in (old, new):
                f.write_text(json.dumps({"timestamp": "2026-12-13T10:00:00Z"}) + "\n" +
                             json.dumps({"timestamp": "2026-12-13T11:00:00Z"}) + "\n")
            os.utime(old, (time.time() - 3600, time.time() - 3600))
            env = dict(os.environ, NIGHTRUN_TRANSCRIPTS=d)
            self.assertIn("1h 0m", run("sessions", env=env).stdout)
            from nightrun import review
            os.environ["NIGHTRUN_TRANSCRIPTS"] = d
            try:
                self.assertEqual(review.latest_transcript(), old)
            finally:
                del os.environ["NIGHTRUN_TRANSCRIPTS"]

    def test_hooks_warn_only(self):
        r = hook("pre-bash", {"tool_input": {"command": "make -C build all"}})
        self.assertEqual(r.returncode, 0)
        self.assertIn("additionalContext", r.stdout)
        self.assertEqual(hook("pre-bash", {"tool_input": {"command": "ls"}}).stdout, "")
        self.assertEqual(hook("pre-bash", {"tool_input": {"command": "make -v"}}).stdout, "")
        self.assertEqual(subprocess.run(HOOKS + ["stop"], input="garbage", capture_output=True, text=True).returncode, 0)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".nightrun").mkdir()
            (Path(d) / ".nightrun" / "lessons.md").write_text("- lesson one")
            self.assertIn("lesson one", hook("session-start", {"cwd": d}).stdout)
            t = Path(d) / "t.jsonl"
            t.write_text(json.dumps({"timestamp": "2026-12-13T10:00:00Z"}) + "\n" +
                         json.dumps({"timestamp": "2026-12-13T11:00:00Z"}) + "\n")
            env = dict(os.environ, CLAUDE_PLUGIN_DATA=d)
            first = hook("stop", {"transcript_path": str(t), "session_id": "s"}, env)
            self.assertIn("systemMessage", first.stdout)
            self.assertEqual(hook("stop", {"transcript_path": str(t), "session_id": "s"}, env).stdout, "")
            self.assertEqual(hook("stop", {"transcript_path": str(t), "session_id": "s2",
                                           "stop_hook_active": True}, env).stdout, "")


class V04(unittest.TestCase):
    """One repo, three hosts: each gets its own manifest, hook file and reply shape."""

    def test_manifests_point_at_existing_files(self):
        load = lambda p: json.loads((ROOT / p).read_text())
        versions = {load(".claude-plugin/plugin.json")["version"], load(".codex-plugin/plugin.json")["version"],
                    load(".cursor-plugin/plugin.json")["version"]}
        from nightrun import __version__
        self.assertEqual(versions, {__version__})
        self.assertTrue((ROOT / load(".codex-plugin/plugin.json")["extensions"]["com.openai"]["hooks"]).exists())
        cursor = load(".cursor-plugin/plugin.json")
        for key in ("hooks", "logo", "skills", "commands"):
            self.assertTrue((ROOT / cursor[key]).exists(), key)
        self.assertEqual(load("hooks/cursor.json")["version"], 1)
        for p in ("hooks/codex.json", "hooks/cursor.json"):
            self.assertIn("--host", (ROOT / p).read_text())

    def test_every_skill_has_name_and_description(self):
        for f in (ROOT / "skills").glob("*/SKILL.md"):
            head = f.read_text().split("---")[1]
            self.assertIn(f"name: {f.parent.name}", head)
            self.assertIn("description:", head)

    def test_cursor_shell_hook_always_allows(self):
        warn = hook("pre-bash", {"command": "make -C build all"}, None, "cursor")
        self.assertEqual(json.loads(warn.stdout)["permission"], "allow")
        self.assertIn("nightrun", json.loads(warn.stdout)["agent_message"])
        self.assertEqual(json.loads(hook("pre-bash", {"command": "ls"}, None, "cursor").stdout), {"permission": "allow"})
        broken = subprocess.run(HOOKS + ["pre-bash", "--host", "cursor"], input="garbage",
                                capture_output=True, text=True)
        self.assertEqual(json.loads(broken.stdout), {"permission": "allow"})

    def test_codex_and_cursor_session_start_give_cli_path(self):
        with tempfile.TemporaryDirectory() as d:
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
            codex = json.loads(hook("session-start", {"cwd": d}, env, "codex").stdout)
            self.assertIn("bin/nightrun", codex["hookSpecificOutput"]["additionalContext"])
            cursor = json.loads(hook("session-start", {"workspace_roots": [d]}, env, "cursor").stdout)
            self.assertIn("bin/nightrun", cursor["additional_context"])
            self.assertEqual(hook("session-start", {"cwd": d}, env).stdout, "")  # Claude: bin/ already on PATH


class V041(unittest.TestCase):
    """Fixes from the December 15 review."""

    def test_cleanup_never_signals_a_reused_pid(self):
        with tempfile.TemporaryDirectory() as d:
            me = os.getpid()
            (Path(d) / "started.jsonl").write_text(
                json.dumps({"pid": me, "cmd": ["old"], "started": "x", "lstart": "Mon Jan  1 00:00:00 2001"}) + "\n" +
                json.dumps({"pid": me, "cmd": ["no-identity"], "started": "x"}) + "\n")
            r = run("cleanup", "--stop", env=dict(os.environ, NIGHTRUN_HOME=d))
            self.assertIn("No processes", r.stdout)  # this test process is alive, but not that job
            self.assertEqual((Path(d) / "started.jsonl").read_text(), "")  # stale entries pruned

    def test_cleanup_lists_a_verified_job(self):
        from nightrun.common import proc_start
        with tempfile.TemporaryDirectory() as d:
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                (Path(d) / "started.jsonl").write_text(json.dumps(
                    {"pid": child.pid, "cmd": ["sleeper"], "started": "x", "lstart": proc_start(child.pid)}) + "\n")
                r = run("cleanup", env=dict(os.environ, NIGHTRUN_HOME=d))
                self.assertIn(f"pid {child.pid}", r.stdout)
            finally:
                child.kill()
                child.wait()

    def test_estimate_refuses_failed_sample(self):
        r = run("estimate", "--total-items", "10", "--", sys.executable, "-c", "raise SystemExit(3)")
        self.assertEqual(r.returncode, 1)
        self.assertIn("No estimate", r.stdout)

    def test_smoke_deletes_stale_output_by_default(self):
        with tempfile.TemporaryDirectory() as d:
            stale = Path(d) / "out.json"
            stale.write_text("{}")
            r = run("smoke", "--expect", str(stale), "--", sys.executable, "-c", "pass")
            self.assertEqual(r.returncode, 1)
            self.assertIn("was not created", r.stdout)


class V05(unittest.TestCase):
    """Overnight mode: deadline, keep-awake on power, morning summary, sleep after."""

    def test_parse_until(self):
        import datetime as dt
        from nightrun.overnight import parse_until
        now = dt.datetime(2026, 12, 17, 23, 0)
        self.assertEqual(parse_until("07:00", now), dt.datetime(2026, 12, 18, 7, 0))
        self.assertEqual(parse_until("23:30", now), dt.datetime(2026, 12, 17, 23, 30))
        self.assertEqual(parse_until("+90m", now), now + dt.timedelta(minutes=90))
        with self.assertRaises(SystemExit):
            parse_until("7am", now)

    def test_resume_command_drops_one_shot_logs(self):
        from nightrun.run import _resume_args
        args = ["run", "--overnight", "--health-log", "h.jsonl", "--summary=s.md", "--", "job", "--summary", "x"]
        self.assertEqual(_resume_args(args), ["run", "--overnight", "--", "job", "--summary", "x"])

    def test_deadline_stops_and_writes_summary(self):
        with tempfile.TemporaryDirectory() as d:
            out, summary = Path(d) / "r.jsonl", Path(d) / "night.md"
            env = dict(os.environ, NIGHTRUN_DRY_SLEEP="1", DEMO_ITEM_SECONDS="0.3")
            r = run("run", "--overnight", "--until", "+3s", "--sleep-after", "--interval", "1",
                    "--health-log", str(Path(d) / "h.jsonl"), "--summary", str(summary),
                    "--checkpoints", str(out), "--total-items", "30", "--",
                    sys.executable, str(ROOT / "examples" / "resume-demo" / "batch.py"), str(out), env=env)
            self.assertEqual(r.returncode, 75, r.stderr)  # paused
            self.assertIn("reached", r.stderr)
            self.assertIn("would sleep the Mac", r.stderr)
            text = summary.read_text()
            self.assertIn("Why it stopped: deadline", text)
            self.assertIn("## Resume", text)
            self.assertNotIn("--health-log", text)
            saved = len(out.read_text().splitlines())
            self.assertTrue(0 < saved < 30, saved)

    def test_overnight_flags_need_monitor(self):
        r = run("run", "--until", "+1m", "--", "true")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--monitor", r.stderr + r.stdout)


if __name__ == "__main__":
    unittest.main()
