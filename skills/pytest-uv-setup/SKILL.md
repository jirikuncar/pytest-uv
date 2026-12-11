---
name: pytest-uv-setup
description: Add pytest-uv to a uv-managed Python project and configure it. Use when installing pytest-uv, choosing which Python versions to test, writing the [tool.pytest-uv] table in pyproject.toml (versions, venv-dir, sync-args, install-args), deciding between explicit, auto and declared versions, or when a project without uv.lock needs the right test dependencies installed per version.
---

# Set up pytest-uv

## 1. Install

```bash
uv add --dev pytest-uv
```

This adds it to the `dev` dependency group, which `uv sync` installs by default.
Until a release is on PyPI, install from the repository:

```bash
uv add --dev "pytest-uv @ git+https://github.com/jirikuncar/pytest-uv"
```

`uv` must be on `PATH` when pytest runs. pytest-uv needs Python 3.11 or later in the
environment that runs pytest; the versions it tests follow your `requires-python`.

## 2. Choose versions

Pick the versions the project claims to support, from `requires-python` and the
classifiers in `pyproject.toml`:

```toml
[project]
requires-python = ">=3.11"

[tool.pytest-uv]
versions = ["3.11", "3.12", "3.13", "3.14"]
```

```bash
uv run pytest --python-versions declared         # the list above
uv run pytest --python-versions 3.11,3.14        # oldest and newest only
uv run pytest --python-versions auto             # every installed CPython matching requires-python
```

`auto` uses only interpreters uv already has (`uv python list --only-installed`);
install more with `uv python install 3.11 3.12 3.13 3.14`. Explicit and declared
versions are downloaded by uv when missing.

To make one mode the default, add it to `addopts`:

```toml
[tool.pytest.ini_options]
addopts = ["--python-versions=declared"]
```

## 3. Ignore the venvs

pytest-uv writes a `.gitignore` containing `*` into `.pytest-uv/`, so git ignores it
without a change to yours. Exclude it from tools that don't read `.gitignore`
(coverage `omit`, some IDE indexers).

## 4. How dependencies get installed

**With `uv.lock`** (recommended): each venv is built with

```bash
uv venv --clear --python 3.13 .pytest-uv/py3.13
UV_PROJECT_ENVIRONMENT=.pytest-uv/py3.13 uv sync --frozen --python 3.13 <sync-args>
```

so it gets exactly the locked versions and uv's default groups (`dev`). The
project's `.venv` is untouched. Run `uv lock` after editing dependencies: the venvs
follow the lockfile, not `pyproject.toml`.

**Without a lockfile**: each venv is created with `uv venv --clear` and filled with

```bash
uv pip install --python .pytest-uv/py3.13/bin/python <install-args>
```

where `install-args` defaults to `-e .` (`-e .[test]` when a `test` extra exists),
plus `--group test` and `--group dev` for each of those groups the project defines.

In both cases pytest, pytest-xdist and pytest-uv itself are added when the venv
doesn't already have them, so the project's own pinned versions win.

## 5. Configuration reference

All keys live in `[tool.pytest-uv]` of the `pyproject.toml` at pytest's rootdir;
relative paths resolve from there, so running pytest from a subdirectory works.

| Key            | Default                                                              | Meaning                                           |
| -------------- | -------------------------------------------------------------------- | ------------------------------------------------- |
| `versions`     | none                                                                 | list used by `--python-versions declared`         |
| `deps`         | none                                                                 | package versions used by `--deps declared`        |
| `extras`       | none                                                                 | extras sets used by `--extras declared`           |
| `venv-dir`     | `".pytest-uv"`                                                       | where the per-version venvs live                  |
| `sync-args`    | `[]`                                                                 | extra arguments for `uv sync` (lockfile projects) |
| `install-args` | `-e .` or `-e .[test]`, plus `--group test`/`--group dev` if defined | arguments for `uv pip install` (no lockfile)      |

Examples:

```toml
[tool.pytest-uv]
versions = ["3.12", "3.13"]
sync-args = ["--group", "test", "--no-default-groups"]   # skip dev tools in test venvs
```

```toml
[tool.pytest-uv]
install-args = ["-e", ".[test]"]    # an optional-dependencies extra instead of a group
```

```toml
[tool.pytest-uv]
sync-args = ["--all-extras"]
```

To test each version with and without an extra instead, run
`uv run pytest --python-versions 3.12,3.13 --extras=-,postgres` (`+` joins extras in a
set), or keep the sets in `extras = [[], ["postgres"]]` and pass `--extras declared`.

To test several versions of a dependency, run
`uv run pytest --python-versions 3.12,3.13 --deps django=4.2,5.2`, or keep them in
`deps = { django = ["4.2", "5.2"] }` and pass `--deps declared`.

Changing any of these, `pyproject.toml` or `uv.lock` rebuilds the venvs on the next
run. Invalid values (a string where a list is expected) are a usage error.

pytest-uv finds uv on `PATH`, or at the path in the `UV` environment variable.

## 6. Check it works

```bash
timeout 300 uv run pytest --python-versions 3.12,3.13 -v
```

The header lists both versions and every test appears once per worker. The first
run builds the venvs; later runs reuse them.

Skip by version with a marker; each worker evaluates it in its own interpreter, and
it works without pytest-uv too:

```python
import sys

import pytest


@pytest.mark.skipif(sys.version_info < (3, 12), reason="needs PEP 695 syntax")
def test_type_alias():
    ...
```

The `python_version` fixture (`"3.13"`, or `None` without `--python-versions`) is for
tests that need the name of the version, such as a per-version snapshot file.

## Next

- CI: `pytest-uv-ci`
- A failure on one version: `pytest-uv-debug`
