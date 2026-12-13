import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import hl  # noqa: E402
from progress import Progress  # noqa: E402

HL = [sys.executable, "-I", str(ROOT / "scripts" / "hl.py")]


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


if __name__ == "__main__":
    unittest.main()
