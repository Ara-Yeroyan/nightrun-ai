---
description: Split a multi-step task into waves that can run in parallel safely
argument-hint: "[task description]"
---
Plan this task for parallel execution with Nightrun: $ARGUMENTS

Delegate to the `parallel-planner` agent. It returns a steps JSON; run
`nightrun plan <steps.json> --mermaid` on it and show the waves, the diagram and any notes
(file conflicts, too many heavy steps). Do not start the work until the user agrees with the plan.
