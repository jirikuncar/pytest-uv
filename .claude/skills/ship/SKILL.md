---
name: ship
description: Finish a pytest-uv branch - merge the latest main, run the affected tests and pre-commit on changed files, self-review with a separate agent, then fast-forward main. Opens a pull request only when called with `pr`.
disable-model-invocation: true
---

# Ship a branch

Argument `pr`: open a pull request instead of pushing to main.

1. **Sync.** `git fetch origin main`, then `git merge origin/main`. Never rebase a
   pushed branch, never force push.
1. **Test.** Only what the diff affects: the unit tests for each changed module, and
   for changes under `src/` the smoke test
   (`timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v`).
   Run the integration test that covers the change if there is one.
1. **Lint.** `uv run pre-commit run --files $(git diff --name-only origin/main...HEAD)`.
1. **Docs.** User-visible change: `docs/` and the matching `skills/*/SKILL.md` are
   updated; AGENTS.md if an invariant or command changed.
1. **Review.** Start a separate agent with the branch name and the
   [`review` skill](../review/SKILL.md) only. Fix every Important finding; list skipped
   ones with a reason.
1. **Push.** Stage named paths, check `git status`, commit, then
   `git push origin HEAD:main`. The push must fast-forward; if it is rejected, main
   moved: go back to step 1.
1. **PR** (only with `pr`): `git push -u origin <branch>` and `gh pr create`; disclose the
   agent in the description.

Report: commit, what main brought in, tests run, review findings fixed and skipped,
and the pushed SHA or PR link.
