"""Nightrun command line.

  load       how busy and hot the machine is; says GO or WAIT
  estimate   predict total time from a timed sample
  smoke      run the pipeline on 1-2 items and check its outputs
  find       look for an existing local copy of a download (with checksum)
  register   store a downloaded file in the shared folder with a .sha256
  plan       group steps into waves that can run in parallel
  run        run a command with limited threads and lower priority
  monitor    snapshot host battery, thermals and utilization
  disk       check free space before a big job
  clash      list other agent sessions and their working folders
  cleanup    list or stop processes started through `nightrun run`
  sessions   list recent agent sessions with their length
  review     analyse an agent session transcript (timeline, waste, cost)
  lessons    show or add lessons for this project
"""
from __future__ import annotations

import argparse
import sys

from .downloads import cmd_find, cmd_register
from .estimate import cmd_estimate
from .lessons import cmd_lessons
from .load import cmd_load
from .monitor import cmd_monitor
from .plan import cmd_plan
from .review import cmd_review, cmd_sessions
from .run import cmd_run
from .smoke import cmd_smoke
from .sysops import cmd_cleanup, cmd_clash, cmd_disk


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="nightrun", description=__doc__,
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
    s.add_argument("--log", help="append job output to this file")
    s.add_argument("--monitor", action="store_true", help="sample host health while the command runs")
    s.add_argument("--interval", type=int, help="seconds between samples (default 30)")
    s.add_argument("--battery-reserve", type=int, help="pause while discharging at this percent (default 15, 0 disables)")
    s.add_argument("--stop-grace", type=int, help="seconds for the job to checkpoint after SIGINT (default 20)")
    s.add_argument("--health-log", help="new JSONL file for samples and the outcome")
    s.add_argument("--overnight", action="store_true",
                   help="unattended preset: --monitor plus --keep-awake (add --until and --sleep-after as needed)")
    s.add_argument("--keep-awake", action="store_true",
                   help="block idle sleep while on power (macOS caffeinate -i); released on battery")
    s.add_argument("--until", help="stop cleanly at HH:MM or after +N[s|m|h], so the job saves its checkpoint")
    s.add_argument("--summary", help="Markdown summary path (default: next to the health log)")
    s.add_argument("--sleep-after", action="store_true",
                   help="sleep the Mac once the job has stopped and the summary is written (macOS)")
    s.add_argument("--require-guards", action="store_true",
                   help="refuse to start if the battery or thermal guard cannot read its sensor")
    s.add_argument("--checkpoints", help="append-only JSONL with a unique id per finished item")
    s.add_argument("--total-items", type=int, help="batch size for live progress and ETA")
    s.add_argument("cmd", nargs=argparse.REMAINDER)

    s = sp.add_parser("monitor", help="sample host health once")
    s.set_defaults(f=cmd_monitor)
    s.add_argument("--json", action="store_true")

    s = sp.add_parser("disk"); s.set_defaults(f=cmd_disk)
    s.add_argument("--need", required=True); s.add_argument("--path", default=".")
    s.add_argument("--margin", type=int, default=20)

    s = sp.add_parser("clash"); s.set_defaults(f=cmd_clash)
    s.add_argument("--path", default=".")

    s = sp.add_parser("cleanup"); s.set_defaults(f=cmd_cleanup)
    s.add_argument("--stop", action="store_true")

    s = sp.add_parser("smoke"); s.set_defaults(f=cmd_smoke)
    s.add_argument("--items", type=int, default=2)
    s.add_argument("--expect", action="append", default=[], help="output file that must exist and parse")
    s.add_argument("--keep-old", dest="fresh", action="store_false",
                   help="do not delete expected outputs before running (default: delete, so a stale file cannot pass)")
    s.add_argument("--fresh", dest="fresh", action="store_true", help=argparse.SUPPRESS)  # old flag, now the default
    s.set_defaults(fresh=True)
    s.add_argument("--total-items", type=int)
    s.add_argument("cmd", nargs=argparse.REMAINDER)

    s = sp.add_parser("lessons"); s.set_defaults(f=cmd_lessons)
    s.add_argument("--add", help="save one lesson line")
    s.add_argument("--project", default=".")

    s = sp.add_parser("sessions"); s.set_defaults(f=cmd_sessions)
    s.add_argument("--limit", type=int, default=15)

    s = sp.add_parser("review"); s.set_defaults(f=cmd_review)
    s.add_argument("transcript", nargs="?", help="session .jsonl (default: most recent finished session)")
    s.add_argument("--label", help="job kind, to compare with the previous run of the same kind")
    s.add_argument("--out"); s.add_argument("--json", action="store_true")

    a = p.parse_args(argv)
    if getattr(a, "cmd", None) and a.cmd[:1] == ["--"]:
        a.cmd = a.cmd[1:]
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
