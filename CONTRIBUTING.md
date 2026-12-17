# Contributing

Thanks for helping make long agent jobs less painful.

1. Fork, create a branch, make the change.
2. Keep the rules: Python standard library only, no network calls, hooks warn and never block.
3. Run `python3 -I tests/test_nightrun.py` and `claude plugin validate .`.
4. Add a line to `CHANGELOG.md` and open a pull request.

Good first contributions: Linux thermal readings, Windows support, more heavy-command patterns in
`scripts/hooks.py`, new findings in `scripts/nightrun/review.py`.

## Releasing

1. Bump the version in `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`,
   `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json` and `scripts/nightrun/__init__.py`.
2. Add a `## X.Y.Z (date)` section at the top of `CHANGELOG.md`. Optional: a line `Title: Short name`
   right under the heading becomes the release title (`vX.Y.Z: Short name`) and is removed from the notes.
3. Commit, then `git tag vX.Y.Z && git push origin main --tags`.

The `Release` workflow runs the tests and creates the GitHub Release from that CHANGELOG section. With no
section, it lists the commits since the previous tag instead. An existing release is never overwritten.
