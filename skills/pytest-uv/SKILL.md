---
name: pytest-uv
description: Run a pytest suite on several Python versions in one command with pytest-uv (uv venvs plus pytest-xdist). Use when a project has pytest-uv installed or a [tool.pytest-uv] table, when someone asks to test on Python 3.11 to 3.15 without tox or nox, when reading output from `pytest --python-versions`, or when choosing between pytest-uv, a CI matrix and tox. Routes to pytest-uv-setup, pytest-uv-ci and pytest-uv-debug.
---

# pytest-uv

pytest-uv is a pytest plugin. `pytest --python-versions 3.12,3.13` prepares one
virtual environment per version with `uv`, starts one pytest-xdist worker in each,
and runs every test once per version. Results come back in one report.

```bash
uv run pytest --python-versions 3.12,3.13,3.14
```

Requirements: `uv` on `PATH`, pytest-xdist (a dependency of pytest-uv), and a
project with a `pyproject.toml`. pytest-uv itself runs on Python 3.11 or later.

## Pick the task

| Task                                                                      | Skill             |
| ------------------------------------------------------------------------- | ----------------- |
| Add pytest-uv to a project, choose versions, configure `[tool.pytest-uv]` | `pytest-uv-setup` |
| Run it in GitHub Actions                                                  | `pytest-uv-ci`    |
| A test fails on one version only, `--pdb`, `--lf`, stale or broken venvs  | `pytest-uv-debug` |

## Choosing versions

| `--python-versions` | Versions                                                                                      |
| ------------------- | --------------------------------------------------------------------------------------------- |
| `3.12,3.13`         | exactly these; uv downloads a missing interpreter                                             |
| `auto`              | installed CPython releases (`uv python list --only-installed`) that satisfy `requires-python` |
| `declared`          | the `versions` list in `[tool.pytest-uv]`                                                     |

Without `--python-versions` the plugin does nothing: pytest runs as usual in the
current interpreter.

## What it does

1. Resolves the versions.
1. Prepares `.pytest-uv/py<version>/` for each, in parallel. With a `uv.lock` it runs
   `uv sync --frozen` into that directory (`UV_PROJECT_ENVIRONMENT`), so the project's
   own `.venv` is never touched. Without a lockfile it runs `uv venv` and
   `uv pip install -e .` plus the `test` and `dev` dependency groups that exist.
   pytest, pytest-xdist and pytest-uv are added when the venv lacks them.
1. Skips preparation when nothing changed: a stamp file records a fingerprint of
   `pyproject.toml`, `uv.lock`, the version and the install arguments.
1. Starts one xdist worker per version with `--dist each`, so every test runs on
   every version. Each worker imports from its own venv only.

The report header lists the versions (`pytest-uv: 3.12 (3.12.11), 3.13 (3.13.7)`),
and each result line carries the worker (`[gw0]`, `[gw1]`) whose Python version
xdist prints at start-up.

## Rules

- Do not pass `--tx`, `--pdb` or a `--dist` other than `each`
  with `--python-versions`: pytest-uv rejects them with a usage error. It already runs
  one worker per version; `-n N` gives each of E environments N/E workers (at least one),
  each running every n-th test, e.g. `-n 16` with four versions is four workers each.
- Tests that need the running version read the `python_version` fixture: `"3.13"` on
  a pytest-uv worker, `None` without `--python-versions`.
- `--extras=-,postgres` tests each version without extras and with `postgres`, one
  environment and worker each (`.pytest-uv/py3.13+postgres`); `+` joins extras in a
  set, `declared` reads `[tool.pytest-uv] extras`. The `python_extras` fixture holds
  the worker's set, such as `("postgres",)`.
- `--deps django=4.2,5.2` tests each version against each Django version (`4.2` means
  `==4.2.*`; one specifier clause such as `>=5` or `~=4.2` is also accepted, ranges with a comma are not); repeat `--deps` for more packages, which multiply,
  or use `declared` with `[tool.pytest-uv.deps]`. The `python_deps` fixture holds the
  worker's pins, such as `{"django": "4.2"}`.
- `.pytest-uv/` is a cache with its own `.gitignore`; deleting it is always safe.
- A failing `uv` step stops the run with a usage error that includes uv's stderr.
  Add `-v` to stream uv's output while it runs.

## When not to use it

- To test other interpreters (PyPy, free-threaded builds) or several versions of a
  dependency, use a CI matrix or nox.
- For a single version, run plain `uv run pytest`.

## Reference

- Documentation: <https://jirikuncar.github.io/pytest-uv/>
- Source and issues: <https://github.com/jirikuncar/pytest-uv>
