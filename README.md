# Nightrun

A Claude Code plugin for big local jobs: renders, builds, large test runs, scraping loops, local models.
It keeps your laptop cool, avoids repeated work, and reviews each long run so the next one is faster.

| Phase | Feature | Command |
|---|---|---|
| Before | Load and heat check (max 2 heavy jobs across sessions) | `hl load` |
| Before | Time estimate from a measured sample | `hl estimate` |
| Before | Reuse existing downloads, verified by SHA-256 | `hl find`, `hl register` |
| Before | Parallel planner (waves, file conflicts, heavy limit, Mermaid) | `hl plan` |
| Before | Disk space check | `hl disk` |
| Before | Other agent sessions in the same folder | `hl clash` |
| During | Thread limits and lower priority, PID tracking, log file | `hl run` |
| During | Resumable progress log (one JSON line per item) | `scripts/progress.py` |
| During | Smoke test first, no huge globs | skill guidance |
| After | Run review: timeline, slowest steps, failed/repeated commands, missed parallelism, tokens | `hl review` |
| After | Comparison with the previous run of the same kind | `hl review --label` |
| After | Pipeline diagram and fixes, lessons saved only with approval | `run-reviewer` agent |
| After | Stop leftover processes | `hl cleanup` |

`hl` = `python3 scripts/hl.py`. Python 3.9+, standard library only.
Priority and thermal features use macOS `taskpolicy` and `pmset`; elsewhere `nice` is used and the
thermal check reports "unknown".

## Install

In Claude Code:

```
/plugin marketplace add Ara-Yeroyan/nightrun-ai
/plugin install nightrun-ai@nightrun-ai
```

Local test without installing:

```bash
claude --plugin-dir /path/to/nightrun-ai
```

## Skills

- `big-job`: before and during heavy work.
- `run-review`: after a long run.

## Data

State lives in `~/.nightrun/` (override with `NIGHTRUN_HOME`): registered downloads, run history,
PIDs started through `hl run`. Download search folders: `NIGHTRUN_SEARCH_DIRS` (path list).
Nothing is sent over the network.

## Tests

```bash
python3 -I tests/test_hl.py
```

## License

MIT
