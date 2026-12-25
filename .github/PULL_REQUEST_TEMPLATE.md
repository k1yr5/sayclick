## Summary

<!-- What does this PR change, and why? Link the issue it closes. -->

Closes #

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] New model backend
- [ ] Safety / guardrail change
- [ ] Documentation or extras recipe
- [ ] Refactor, tests, or chore

## What changed

<!-- Bullet points are fine. Call out user-visible behavior, new or renamed CLI flags, environment variables, and config keys. -->

-

## How was this tested?

<!-- Commands you ran, backends/models you used, and anything you could not test. -->

-

## Checklist

- [ ] `pytest` passes locally (`pip install -e ".[dev]"`).
- [ ] Added or updated tests for the change (or explained why none are needed).
- [ ] Ran a `--dry-run` scenario end to end and reviewed the trace (required for changes to the agent loop, planner, screen capture, or action executor).
- [ ] Behavior verified on at least one backend; real backend(s) and model(s) used are listed above.
- [ ] Diff is small and focused, with no unrelated formatting or dependency churn.
- [ ] No API keys, tokens, `.env` files, private screenshots, or unredacted traces are included.
- [ ] Docs updated if needed (README, `docs/`, and `CHANGELOG.md` under `[Unreleased]`).
- [ ] Breaking changes (if any) are described above and in the changelog.
- [ ] I agree to follow this project's Code of Conduct.
