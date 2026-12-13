---
description: Review a finished long session - timeline, wasted time, missed parallelism, fixes for next time
argument-hint: "[transcript path or 'list'] [--label job-kind]"
---
Review a past agent run with Nightrun. Arguments: $ARGUMENTS

- If the arguments say `list` or are empty, run `nightrun sessions` and ask which session to review
  (suggest the longest recent one that is not this session).
- Otherwise run `nightrun review <path> [--label <kind>] --out .nightrun/reviews/<date>-<kind>.md`.
- Then delegate to the `run-reviewer` agent with the report path and transcript path.
- Show its diagram, time sinks and fixes. Offer the lessons it proposes; save only the ones the user
  approves, with `nightrun lessons --add "<lesson>"`.
