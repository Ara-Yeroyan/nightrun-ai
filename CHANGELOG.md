# Changelog

## 0.4.1 (2026-12-15)

- Fix: `nightrun cleanup` could stop an unrelated program that reused a finished job's PID. Each entry now
  records the process start time; entries that no longer match are dropped and never signalled.
- Fix: `nightrun estimate` no longer extrapolates from a sample run that failed.
- Fix: `nightrun smoke` now deletes expected outputs before running by default, so a stale file cannot pass
  (`--keep-old` restores the old behaviour).
- `nightrun run --monitor` prints which guards are active before starting; `--require-guards` refuses to start
  if the battery or thermal sensor is unreadable.
- New `examples/resume-demo`: interrupt a 30-item batch, restart it, and see the saved items skipped.

## 0.4.0 (2026-12-15)

- Works in Codex and Cursor as well as Claude Code: `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`,
  marketplaces for each, and per-tool hook files (`hooks/codex.json`, `hooks/cursor.json`).
- `scripts/hooks.py --host claude|codex|cursor` replies in each tool's documented format. On Cursor the shell
  hook always answers `allow`, even on an internal error.
- In Codex and Cursor, the session-start note gives the full `nightrun` command, since only Claude Code puts a
  plugin's `bin/` on PATH.
- New portable skills `parallel-plan` and `project-lessons` (the subagents, for tools without plugin subagents).
- Plugin logo (`assets/logo.svg`).

## 0.3.0 (2026-12-15)

- New `nightrun monitor`: one snapshot of battery level, charge state, thermal pressure, CPU and GPU use
  (GPU and chip temperatures through `macmon` when installed).
- `nightrun run --monitor`: live progress and ETA from the checkpoint file, a timestamped health log, and a
  safe stop (Ctrl-C first so the job can save its checkpoint) at a battery reserve (default 15%) or on
  critical or lasting serious thermal pressure. Detects a falling battery even when macOS reports AC power.
- New skill `monitor-long-jobs`.

## 0.2.0 (2026-12-13)

- `nightrun` command on PATH (plugin `bin/`), code split into modules under `scripts/nightrun/`.
- Slash commands: `/nightrun-ai:preflight`, `:plan`, `:review`, `:lessons`, `:cleanup`.
- Subagents: `parallel-planner`, `lessons-keeper` (plus `run-reviewer`).
- Warn-only hooks: heavy-command check before Bash, project lessons at session start, review suggestion after long sessions.
- New: `nightrun smoke` (run 1-2 items, check exit code and outputs), `nightrun lessons`, `nightrun sessions`.
- `nightrun review` now skips the session still in progress.

## 0.1.0 (2026-12-13)

- First release: load and heat check, estimate, download reuse, parallel planner, thread and priority limits,
  disk and clash checks, cleanup, resumable progress, run review with Gantt timeline.
