---
name: review
description: Review a pytest-uv branch, diff or pull request for correctness against REVIEW.md and the AGENTS.md invariants. Use for self-review before handing work back, or when asked to review a branch or PR.
---

# Review a pytest-uv branch

Review as someone who did not write the change: start from the branch name, not the
author's summary.

## 1. Scope

```bash
git fetch origin main
base=$(git merge-base origin/main HEAD)
git log --oneline "$base"..HEAD
git diff --stat "$base"
git status --short
```

Read [REVIEW.md](../../../REVIEW.md) and the invariants in
[AGENTS.md](../../../AGENTS.md). Flag files that don't belong in the diff
(`.pytest-uv/`, `dist/`, lockfile churn unrelated to the change).

## 2. Read

Read each changed function whole, with its callers, and the same code at `$base`. For
`plugin.py` changes, read the xdist hooks they interact with in
`.venv/lib/python*/site-packages/xdist/`. For `envs.py`, check each uv flag against
`uv <command> --help`.

## 3. Try to break it

For every REVIEW.md item that applies, write the input that would break the change and
run it. Scratch projects go in a temp dir, never in the repo.

```bash
uv run pytest tests/test_envs.py -k <name>
timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v
cp -r tests/fixtures/sample_project /tmp/review-sample && cd /tmp/review-sample && \
  timeout 300 uv run --project <repo> pytest --python-versions 3.12,3.13 -v
```

Useful inputs: a project with and without `uv.lock`; running from a subdirectory; a
stale `.pytest-uv/` from the previous release; `-n 2` and `--dist load` in `addopts`;
a version uv doesn't have installed; two pytest runs at once on the same tree.

Check claims in commit messages ("no behaviour change", timings) against what you ran.

## 4. Report

Don't edit the branch. Findings, most severe first:

```text
Important | Nit | Unverified  path:line  one-sentence defect
  Input:  the project, config or command
  Got:    what happens   Expected: what should
  Fix:    the smallest change
```

End with one line on what you checked and found fine.
