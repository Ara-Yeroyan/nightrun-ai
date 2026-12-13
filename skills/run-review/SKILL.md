---
name: run-review
description: Use after a long or slow agent session, or when the user asks why a run took so long, how to speed up a pipeline next time, to review or diagram what was executed, or to compare this run with the previous one of the same kind. Analyses the session transcript (timeline, slowest steps, failed and repeated commands, calls that could have run in parallel, token use) and proposes concrete fixes; saves lessons only with the user's approval.
---

# Run review

## 1. Measure

Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hl.py review [<transcript.jsonl>] --label <job-kind> --out <report.md>`.

- Without a path it takes the most recently modified transcript under `~/.claude/projects/`
  (usually the current session). Pass a path to review another one.
- `--label` (for example `blender-render`, `test-suite`) stores a summary in `~/.nightrun/runs.jsonl`
  and compares with the previous run of the same label.
- The report has time per tool, the 10 slowest steps, findings, token totals and a Mermaid Gantt timeline.

## 2. Explain

Delegate the interpretation to the `run-reviewer` agent with the report path and the transcript path
(it reads only those). It returns: a pipeline diagram (Mermaid flowchart of the main stages with their
durations), the 3-5 biggest time sinks with causes, and fixes.

Each fix must be concrete and checkable, for example:
- "Steps 3 and 4 read different files and do not depend on each other: issue both calls in one message."
- "`cat dir/*/out.txt` hit the argument limit: use `find dir -name out.txt -print0 | xargs -0 cat`."
- "The render ran 14 min without `--threads`; next time `hl run --threads 4 -- blender …`."

## 3. Apply for next time (only with approval)

Show the proposed lessons as a short list with the exact text to add. Ask the user where to save them.
Default target: `.nightrun/lessons.md` in the project. Never edit the user's existing rule files,
`CLAUDE.md`, settings or hooks unless the user names that file and approves the exact text.
After saving, say where the lesson lives and how the next run will pick it up (for example, ask the
user to reference it from their project instructions).
