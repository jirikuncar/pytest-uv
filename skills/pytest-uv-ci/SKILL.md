---
name: pytest-uv-ci
description: Run pytest-uv in GitHub Actions or another CI system. Use when writing a workflow job that tests several Python versions with `pytest --python-versions`, replacing a python-version matrix with one pytest-uv job, caching uv and the interpreters, or when a pytest-uv step fails or times out in CI.
---

# pytest-uv in CI

One job tests every version: pytest-uv builds the venvs and runs them in parallel
on the runner's cores. Keep a matrix for operating systems, not for Python versions.

## GitHub Actions

The pytest-uv action installs uv and the interpreters, syncs the project and runs pytest:

```yaml
# .github/workflows/tests.yml
name: Tests

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: jirikuncar/pytest-uv@v0.1.0  # pin a release tag or commit SHA
        with:
          python-versions: auto
          pytest-args: -v
```

Inputs: `python-versions` (`auto`, `declared` or `3.12,3.13`; `auto` uses every final CPython uv can download that matches `requires-python`), `extras` (passed as `--extras`, e.g. `-,postgres`), `deps` (one `--deps` per line, e.g. `django=4.2,5.2`), `pytest-args`, `working-directory`, `sync`, `uv-version`, `enable-cache`. Output: `python-versions`.

The same steps by hand, with an OS matrix:

```yaml
# .github/workflows/tests.yml
name: tests
on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  test:
    runs-on: ${{ matrix.os }}
    timeout-minutes: 20
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, macos-latest]
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@v10.4.2
        with:
          cache-python: true
      - run: uv python install 3.11 3.12 3.13 3.14
      - run: uv sync --locked
      - run: uv run pytest --python-versions 3.11,3.12,3.13,3.14 -v
```

- `uv python install` up front makes interpreter downloads a separate, visible step,
  and is required for `--python-versions auto`, which only uses installed
  interpreters.
- `cache-python: true` caches those interpreters; setup-uv caches uv's package cache
  by default, so rebuilding `.pytest-uv/` on each run is fast.
- `uv sync --locked` fails when `uv.lock` is out of date. pytest-uv's own per-version
  sync uses `--frozen`, so check the lock here.
- Use `--python-versions declared` to keep the list in `[tool.pytest-uv] versions`
  instead of the workflow.
- `-n N` in `pytest-args` splits N workers between the versions (`-n 16`, four versions: four workers each); without it each version has one worker.

## Caching `.pytest-uv/`

Usually not worth it: with uv's cache restored, building the venvs takes seconds.
For heavy dependencies, cache the directory keyed on what pytest-uv fingerprints:

```yaml
      - uses: actions/cache@v6
        with:
          path: .pytest-uv
          key: pytest-uv-${{ runner.os }}-${{ hashFiles('pyproject.toml', 'uv.lock') }}
```

pytest-uv checks its stamp file in each venv and rebuilds any that don't match, so a
stale cache costs time, not correctness. Interpreter paths differ between runners,
so keep `runner.os` in the key.

## Other CI systems

The same three commands work anywhere uv runs:

```bash
uv python install 3.11 3.12 3.13 3.14
uv sync --locked
uv run pytest --python-versions 3.11,3.12,3.13,3.14
```

Set `UV_CACHE_DIR` to a cached path, and wrap the run in a timeout so a hung download
fails the job instead of stalling it.

## When the pytest-uv step fails

| Symptom                                                              | Cause and fix                                                                                                              |
| -------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `pytest-uv: command failed with exit code N: uv ...` and uv's output | dependency resolution or build failed for that version; reproduce with the command it prints, add `-v` to stream uv output |
| `pytest-uv: no Python versions matched --python-versions=auto`       | no installed interpreter matches `requires-python`; add a `uv python install` step or list versions explicitly             |
| `pytest-uv: uv executable not found on PATH`                         | install uv first (`astral-sh/setup-uv`), or set `UV` to its path                                                           |
| `--dist` usage error                                                 | remove `--dist` from the command; pytest-uv always uses `each`                                                             |
| tests pass locally, fail only in CI on one version                   | see `pytest-uv-debug`                                                                                                      |
| job hangs at start-up                                                | an interpreter download is stuck; set `timeout-minutes` and pre-install interpreters in their own step                     |
