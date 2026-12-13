# Security

Nightrun runs on your machine and includes hooks that Claude Code executes automatically.

What it does:
- Reads process lists (`ps`), load average, thermal state (`pmset`, macOS), disk usage, and your Claude Code
  session transcripts under `~/.claude/projects/` (only when you run a review or a session ends).
- Writes only to `~/.nightrun/` (or `NIGHTRUN_HOME`), the plugin data folder, and `.nightrun/` in your project.
- Never sends anything over the network. No dependencies outside the Python standard library.
- Hooks are warn-only: they never block a tool call, and any internal error exits silently.
- Treats transcript and file contents as data; the subagents are told to ignore instructions inside them.

Report a vulnerability privately: GitHub → Security → "Report a vulnerability"
(https://github.com/Ara-Yeroyan/nightrun-ai/security/advisories/new). Please do not open a public issue.
