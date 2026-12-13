---
name: big-job
description: Use before and during any local job that runs longer than about a minute or uses more than one core (renders, builds, large test runs, scraping loops, local models, dataset processing, batch scripts), and before downloading a tool, model or dataset. Checks machine load and heat, estimates time, reuses existing downloads, plans what can run in parallel, limits threads and priority, and makes the batch resumable.
---

# Big job

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/hl.py` (Python 3, standard library). Below, `hl` means
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hl.py`.

## 1. Before starting

1. **Load and heat.** Run `hl load`. Exit 3 / "WAIT" means too many heavy jobs (default limit 2,
   counted across all sessions) or a thermal warning. Then wait for one to finish (use a background
   notification, not a sleep loop), or shrink the job. Never start a third heavy job.
2. **Estimate.** Time one or two items first, then
   `hl estimate --sample-items 2 --total-items N --procs P -- <command for 2 items>`
   (or `--sample-seconds S` if already measured). Say whether the number is measured or a guess.
   If the job uses more than 2 cores or runs over 5 minutes, tell the user the estimate and settings first.
3. **Disk.** For big outputs or downloads: `hl disk --need 20G --path <target dir>`.
4. **Downloads.** Before any download: `hl find <name>` (add `--expect <sha256>` when the official
   checksum is known). Reuse a matching copy. After a new download, `hl register <file>` stores it with a
   `.sha256` so other sessions find it. Still ask the user before downloading (name, source, size).
5. **Parallel plan.** For multi-step work, write the steps as JSON
   (`[{"id":"a","title":"…","needs":[],"files":["x.py"],"heavy":true}, …]`) and run
   `hl plan steps.json --mermaid`. Steps in the same wave can run together; steps that write the same file
   never share a wave; at most 2 heavy steps at once.
6. **Other sessions.** `hl clash` lists other agent processes and warns if one works in the same folder tree.

## 2. Running

- **Smoke test first.** Before a batch of more than ~20 items or ~2 minutes, run the whole pipeline,
  including the final summary or report step, on 1-2 items and check the output file.
- **Limit threads and priority.** Start heavy commands with
  `hl run --threads 4 --log <logfile> -- <command>`. It sets thread variables, adds `--threads` for Blender,
  lowers priority (`taskpolicy` on macOS, `nice` elsewhere), and records the PID for cleanup.
  Use `--background` for jobs that can wait (coolest, several times slower).
- **Sequential beats parallel** for CPU-heavy batches on a laptop. Prefer one process at a time.
- **Resumable progress.** In Python batches use `scripts/progress.py`:
  one flushed JSON line per finished item, skip items already done on restart, summaries built from the
  file, odd types (NumPy) converted. Wrap the final summary so its failure cannot lose per-item results.
- **No huge globs.** For many files use `find <dir> -name '<pattern>' -print0 | xargs -0 …`.
- **Log to a file** and tell the user its path, so a failure can be read without rerunning.

## 3. Finishing

- `hl cleanup` lists processes started through `hl run` that are still alive; `hl cleanup --stop` ends
  them. Also stop GUI apps and servers you started.
- For a long or slow run, offer the `run-review` skill.
