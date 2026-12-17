<p align="center">
  <img src="assets/banner.svg" alt="Nightrun: long agent jobs that survive crashes, keep your laptop cool, and get faster every run" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Ara-Yeroyan/nightrun-ai/actions/workflows/ci.yml"><img src="https://github.com/Ara-Yeroyan/nightrun-ai/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/Ara-Yeroyan/nightrun-ai/releases"><img src="https://img.shields.io/github/v/release/Ara-Yeroyan/nightrun-ai?color=6e7bff" alt="Release"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-d97757" alt="Claude Code plugin">
  <img src="https://img.shields.io/badge/Codex-plugin-10a37f" alt="Codex plugin">
  <img src="https://img.shields.io/badge/Cursor-plugin-222222" alt="Cursor plugin">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-none-3fb950" alt="No dependencies">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT"></a>
</p>

<p align="center">
  <b>Long agent jobs that survive crashes, keep your laptop cool, and get faster every run.</b>
</p>

## Why

- **Hour 2 of a batch, it crashes.** You start over. With Nightrun, every finished item is saved; the rerun skips them.
- **Your laptop sounds like a jet.** Three agents each started a render. Nightrun counts heavy jobs across sessions, caps threads and lowers priority, and warns before a fourth starts.
- **Every run is as slow as the last.** Nightrun reviews the finished session (where time went, what could have run in parallel, what failed twice) and saves lessons that load into the next session.

<p align="center">
  <img src="assets/demo.svg" alt="nightrun load and nightrun review output" width="85%">
</p>

## Try it in 10 seconds

```bash
git clone https://github.com/Ara-Yeroyan/nightrun-ai && ./nightrun-ai/examples/resume-demo/demo.sh
```

It starts a 30-item batch, interrupts it halfway, runs it again, and the second run skips every item already
saved. No model, no login, standard Python only.

## Overnight mode

```bash
nightrun run --overnight --until 07:00 --sleep-after \
  --checkpoints results.jsonl --total-items 500 -- python3 eval.py
```

- Keeps the Mac awake only while it is on power (`caffeinate -i`), and lets it sleep normally on battery.
- At 07:00 the job gets Ctrl-C, saves its checkpoint and stops. Battery and heat guards still apply all night.
- Writes a morning summary (`.md`): done or paused, why, items saved, battery and heat, and the resume command.
- With `--sleep-after`, the Mac sleeps once the job has stopped and the summary is saved.

## Install

One repository works in **Claude Code**, **Codex** and **Cursor**. Each tool reads its own manifest; the
`nightrun` engine and the skills are shared.

### Claude Code

```
/plugin marketplace add Ara-Yeroyan/nightrun-ai
/plugin install nightrun-ai@nightrun-ai
```

Optional: let Claude run `nightrun` without asking each time. Add to `.claude/settings.json`:

```json
{ "permissions": { "allow": ["Bash(nightrun *)"] } }
```

Try it for one session without installing:

```bash
claude --plugin-dir /path/to/nightrun-ai
```

### Codex

```bash
codex plugin marketplace add Ara-Yeroyan/nightrun-ai
codex plugin add nightrun-ai@nightrun-ai
```

Codex asks you to review and trust the plugin's hooks before they run.

### Cursor

The repository is a Cursor plugin (`.cursor-plugin/plugin.json`). Install it from the Cursor marketplace once
it is listed, or add this repository as a plugin source in Cursor.

### What differs per tool

| | Claude Code | Codex | Cursor |
|---|---|---|---|
| Skills (5) | yes | yes | yes |
| Slash commands | yes | use the skills | yes |
| Subagents | yes | as skills | as skills |
| Heavy-command warning | yes | yes | yes (always allows the command) |
| Lessons at session start | yes | yes | yes |
| Long-session review reminder | yes | yes | no (Cursor's stop hook would make the agent continue) |
| `nightrun` on PATH | yes | full path given at session start | full path given at session start |
| `nightrun review` of transcripts | yes | Claude Code transcripts only | Claude Code transcripts only |

## What you get

### Slash commands

| Command | What it does |
|---|---|
| `/nightrun-ai:preflight` | Load, heat, disk and other-session checks, plus a timed estimate. Ends with GO or WAIT |
| `/nightrun-ai:plan` | Splits a task into waves that can run in parallel safely, with a Mermaid diagram |
| `/nightrun-ai:review` | Reviews a finished session: timeline, wasted time, missed parallelism, fixes |
| `/nightrun-ai:lessons` | Shows or adds lessons learned in this project |
| `/nightrun-ai:cleanup` | Lists or stops processes Nightrun started |

### Skills (used automatically when relevant)

- **big-job**: before and during heavy work.
- **monitor-long-jobs**: live host health and checkpoint progress for unattended work.
- **run-review**: after a long or slow run.
- **parallel-plan**: portable version of the parallel-planner subagent.
- **project-lessons**: portable version of the lessons-keeper subagent.

### Subagents

- **run-reviewer**: reads a run report and transcript, draws the pipeline, finds the biggest time sinks.
- **parallel-planner**: turns a task into a dependency plan; never executes it.
- **lessons-keeper**: turns approved findings into short lessons and keeps the file tidy.

### Hooks (warn only, never block)

| Event | What happens |
|---|---|
| Before a heavy Bash command | If 2 heavy jobs already run, the Mac is hot, or threads are unlimited, Claude gets a warning |
| Session start | The project's `.nightrun/lessons.md` is loaded into context |
| End of a long session (30 min+) | One suggestion to run a review (Claude Code and Codex) |

### The `nightrun` command

On PATH while the plugin is enabled (from `bin/`). Python 3.10+, standard library only.

| Phase | Command | What it does |
|---|---|---|
| Before | `nightrun load` | Load, heat, heavy jobs across sessions; GO or WAIT |
| Before | `nightrun estimate` | Total time from a timed sample |
| Before | `nightrun smoke` | Run the pipeline on 1-2 items, check exit code and that outputs exist and parse |
| Before | `nightrun find` / `register` | Reuse existing downloads, verified by SHA-256 |
| Before | `nightrun plan` | Parallel waves, file conflicts, heavy-step limit, Mermaid |
| Before | `nightrun disk` / `clash` | Free space; other agents in the same folder |
| During | `nightrun run` | Thread limits, lower priority, log file, PID tracking |
| During | `nightrun monitor` / `nightrun run --monitor` | Host health snapshot or live battery, thermal and utilization readings with optional checkpoint progress and ETA |
| During | `scripts/nightrun/progress.py` | Resumable progress: one JSON line per item, skip done items on restart |
| After | `nightrun sessions` | Recent sessions with their length |
| After | `nightrun review` | Timeline, slowest steps, failed and repeated commands, missed parallelism, tokens, comparison with the last run of the same kind |
| After | `nightrun lessons` | Show or add project lessons |
| After | `nightrun cleanup` | Stop leftover processes |

See the [monitoring skill](skills/monitor-long-jobs/SKILL.md) for an overnight run example and pause behavior.

## Layout

```
.claude-plugin/   Claude Code manifest and marketplace
.codex-plugin/    Codex manifest
.cursor-plugin/   Cursor manifest and marketplace
.agents/plugins/  Codex marketplace
bin/nightrun      CLI entry point
scripts/nightrun/ load, estimate, smoke, downloads, plan, run, sysops, review, lessons, progress
scripts/hooks.py  the three hooks, with a reply format per tool (--host)
hooks/            hooks.json (Claude Code), codex.json, cursor.json
commands/         slash commands
skills/           big-job, monitor-long-jobs, run-review, parallel-plan, project-lessons
agents/           run-reviewer, parallel-planner, lessons-keeper
tests/
```

## Platform

macOS gets full priority and heat features (`taskpolicy`, `pmset`). Live GPU load and CPU/GPU temperatures use an existing `macmon` on PATH.
On Linux, `nice` is used and the monitor shows system CPU load.

## Data and privacy

Nothing is sent over the network. State lives in `~/.nightrun/` (override with `NIGHTRUN_HOME`):
registered downloads, run history, PIDs started through `nightrun run`. Lessons live in each project's
`.nightrun/lessons.md`. Download search folders: `NIGHTRUN_SEARCH_DIRS`.

## Contributing

Issues and pull requests welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).
Changes: [CHANGELOG.md](CHANGELOG.md).

## Tests

```bash
python3 -I tests/test_nightrun.py
```

## Author

Ara Yeroyan (Lemma Group), https://ara-yeroyan.github.io . MIT license.
