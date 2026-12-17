---
name: monitor-long-jobs
description: Use when asked to monitor long or unattended local jobs for battery drain, thermal pressure, CPU or GPU usage, or to show live progress and ETA while preserving checkpoints.
---

# Monitor long jobs

Run `nightrun monitor` before starting for a host health snapshot. Add `--json` for structured output. On macOS, use the battery percentage and charge state together. The Mac can discharge while reporting AC power. The monitor also checks for a falling charge. For an unattended run that depends on AC, check two readings around a minute apart and confirm the battery is holding or rising.

Use `nightrun run --monitor` with the same command and settings you tested. Put the command after `--`.

```bash
nightrun run --monitor --interval 30 --battery-reserve 15 \
  --threads 4 --log job.log --health-log host-health.jsonl \
  --checkpoints results.jsonl --total-items 50 -- python3 batch.py
```

- Give the user the measured or estimated runtime before starting. With `--log` in a terminal, Nightrun updates a live status line. In captured output it prints each sample on its own line. If you provide a health log path, choose a new one for each attempt. The default is a fresh log in `$NIGHTRUN_HOME/monitor` (normally `~/.nightrun/monitor`).
- Checkpoints are written by the job. Use `scripts/nightrun/progress.py` or an append-only JSONL file with one unique `id` per finished item. On restart, reuse the checkpoint path and have the job skip completed IDs. The live ETA uses items finished during this attempt and appears after the first new checkpoint.
- The default battery reserve is 15%. Use the reserve the user requested, or `--battery-reserve 0` to disable the battery stop. macOS critical thermal pressure pauses immediately. Serious pressure pauses after it persists across readings for at least 60 seconds. CPU and GPU utilization are observations.
- Exit 75 with a `paused` event means Nightrun refused to start or stopped the job. A running job gets SIGINT and 20 seconds to save progress by default, followed by stronger signals if needed. Monitor a foreground command. Detached services must be managed through their own lifecycle.
- macOS battery and thermal state use built-in tools. If `macmon` is already on PATH and can read sensors, Nightrun shows GPU load, CPU cluster load and available temperatures. Otherwise it reports missing readings and tries the built-in CPU probe. On Linux, the monitor reports system CPU load. Missing readings appear as unavailable, and the guards need a corresponding reading to act.
- Overnight: `nightrun run --overnight --until 07:00 [--sleep-after] --checkpoints results.jsonl --total-items N -- <command>`.
  Keep-awake applies only on power and never fights the battery guard. Closing the lid still sleeps the Mac.
  In the morning, read the summary `.md` printed at the end (next to the health log) and run its resume command
  if the batch is unfinished.
- For a pause or completion, report checkpoints saved, the outcome, runtime and log paths. If the user asked the Mac to sleep afterward, verify the job has stopped and its progress is saved before requesting sleep.
