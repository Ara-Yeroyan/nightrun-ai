---
description: Show or add lessons learned from past runs in this project
argument-hint: "[lesson text to add]"
---
If $ARGUMENTS is empty, run `nightrun lessons` and show them.
Otherwise confirm the exact wording with the user, then run `nightrun lessons --add "$ARGUMENTS"`.
Lessons live in `.nightrun/lessons.md` and are loaded at the start of each session.
