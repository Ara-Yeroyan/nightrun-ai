---
description: Check load, heat, disk and other sessions before a big job, and estimate its time
argument-hint: "[what you are about to run]"
---
Run a Nightrun preflight for: $ARGUMENTS

1. `nightrun load` (machine load, heat, heavy jobs across sessions; GO or WAIT).
2. `nightrun clash` (other agent sessions in this folder tree).
3. If the job writes large outputs or downloads: `nightrun disk --need <size> --path <dir>`.
4. If it downloads a tool, model or dataset: `nightrun find <name>` first and reuse a matching copy.
5. If a sample can be timed cheaply, `nightrun smoke --items 2 --total-items <N> --expect <output> -- <command>`.

Report one short table: check, result, what to do. End with a clear GO or WAIT and the settings to use
(threads, priority, sequential or parallel). If you are unsure whether `nightrun` is on PATH, use
`python3 "${CLAUDE_PLUGIN_ROOT}/bin/nightrun"`.
