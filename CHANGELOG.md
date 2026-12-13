# Changelog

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
