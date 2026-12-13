# Contributing

Thanks for helping make long agent jobs less painful.

1. Fork, create a branch, make the change.
2. Keep the rules: Python standard library only, no network calls, hooks warn and never block.
3. Run `python3 -I tests/test_nightrun.py` and `claude plugin validate .`.
4. Add a line to `CHANGELOG.md` and open a pull request.

Good first contributions: Linux thermal readings, Windows support, more heavy-command patterns in
`scripts/hooks.py`, new findings in `scripts/nightrun/review.py`.
