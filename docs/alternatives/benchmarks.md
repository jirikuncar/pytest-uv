---
description: "Wall-clock timings of pytest-uv against tox, tox-uv and nox on a three-version matrix, and how to reproduce them."
verified: "tox 4.71.1, tox-uv, nox 2026.10.20, uv 0.11.32"
---

# Benchmarks

Time to run one suite on Python 3.11, 3.12 and 3.13 on a 4-core
machine. pytest-uv and the loop install from `uv.lock`; tox and nox resolve the
same requirements fresh. The suite has 608 tests per environment: 400 trivial, 200 CPU-bound (20 ms each) and 8 that
sleep. Median of three runs, in seconds. Cold means the environments are deleted first
(uv's cache is warm); warm means they are reused (`nox -r`).

| Command                        | Cold  | Warm  |
| ------------------------------ | ----- | ----- |
| nox                            | 34.89 | 25.83 |
| nox `-db uv`                   | 23.12 | 21.80 |
| Sequential loop over `uv sync` | 22.08 |       |
| tox `-p`                       | 14.33 | 8.87  |
| tox-uv `-p`                    | 8.80  | 8.15  |
| **pytest-uv**                  | 8.19  | 7.54  |
| tox-uv `-p -- -n auto`         | 6.13  | 5.04  |
| **pytest-uv `-n 6`**           | 5.61  | 4.94  |

Plain pytest-uv is on par with tox-uv running its environments in parallel: both run
three single-process pytest sessions at once, and checking existing environments takes
about 10 ms. nox runs its sessions one after another.

With xdist the two are equal as well, but they get there differently. tox-uv `-n auto`
starts `auto` workers in every environment (12 here), pytest-uv `-n 6` shares six
workers between the three versions.

## Reproduce

```bash
uv run python benchmarks/compare.py 3                 # all cases, median of 3
uv run python benchmarks/compare.py 3 pytest-uv       # selected cases
```

The script generates its project, installs pytest-uv from a wheel (an editable install
adds a build of about a second to every cold run) and needs uv and network access.
