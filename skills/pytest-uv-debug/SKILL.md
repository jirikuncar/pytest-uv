---
name: pytest-uv-debug
description: Debug a test that fails on only some Python versions under pytest-uv, or a pytest-uv run that fails before tests start. Use when `pytest --python-versions` reports a failure on one worker, when re-running failures with --lf, when --pdb or breakpoint() is needed for a failing version, when a per-version venv in .pytest-uv/ is stale, broken or has the wrong packages, or when uv errors appear during venv preparation.
---

# Debug version-specific failures

## 1. Find the version

Each result line names its worker (`[gw0]`, `[gw1]`, ...). The start of the run
maps workers to interpreters:

```text
[gw0] linux Python 3.12.11 cwd: /src/app
[gw1] linux Python 3.13.7 cwd: /src/app
```

With `-rA` or `-v`, failures are listed per worker; the same test id can pass on one
and fail on another.

## 2. Re-run only what failed, on that version

pytest's `--lf` cache stores test ids without the version, so `--lf` re-runs a failed
test on every version. Narrow the versions as well:

```bash
uv run pytest --python-versions 3.13 --lf -v
```

## 3. Debug interactively

`--pdb` doesn't work in xdist workers, so pytest-uv rejects
`pytest --python-versions 3.13 --pdb` with a usage error. Run pytest in-process with
the per-version venv's interpreter and the plugin disabled:

```bash
.pytest-uv/py3.13/bin/python -m pytest tests/test_foo.py::test_bar \
    -p no:uv --override-ini="addopts=" --pdb
```

On Windows the interpreter is `.pytest-uv\py3.13\Scripts\python.exe`.

- `-p no:uv` disables pytest-uv in that process.
- `--override-ini="addopts="` drops `--python-versions` (and any `-n`) set in
  `addopts`; add back the options you need.
- `breakpoint()`, `--pdb-trace`, `-s` and `--trace` all work, because nothing runs in
  a subprocess.
- The venv holds the project and its locked dependencies, so this reproduces the
  worker's environment. Run the suite at least once with `--python-versions 3.13` to
  build it.

To inspect the environment itself:

```bash
.pytest-uv/py3.13/bin/python -c "import sys; print(sys.version); print(*sys.path, sep='\n')"
uv pip list --python .pytest-uv/py3.13/bin/python
```

## 4. Typical causes

| Symptom on one version              | Look at                                                                                                                                  |
| ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `ImportError`/`ModuleNotFoundError` | a dependency without wheels for that version, or a marker such as `python_version < "3.13"` in your dependencies; `uv pip list` as above |
| `SyntaxError` at collection         | syntax newer than that version; check `requires-python`                                                                                  |
| `DeprecationWarning` turned error   | stdlib removals (`distutils`, `imp`, `asyncio` changes); `filterwarnings` in pytest config                                               |
| different output or ordering        | dict/set ordering, `repr` and error message changes across versions; avoid asserting on exact messages                                   |
| test sees the wrong package version | stale venv, see below                                                                                                                    |

Skip or mark the test per version with
`@pytest.mark.skipif(sys.version_info >= (3, 14), reason="...")`; each worker
evaluates the condition in its own interpreter.

## 5. Stale or broken venvs

pytest-uv rebuilds a venv when its fingerprint changes: `pyproject.toml`, `uv.lock`,
the requested version, and the `sync-args`/`install-args`. It does not notice:

- a dependency changed in `pyproject.toml` without `uv lock` (the venv follows
  `uv.lock`); run `uv lock`;
- packages installed by hand into the venv;
- a local path dependency whose own metadata changed.

Rebuild one version, or all:

```bash
rm -rf .pytest-uv/py3.13
rm -rf .pytest-uv
```

Recreating is always safe, and two pytest runs never build the same venv at once
(each venv has a file lock).

## 6. Failures before tests start

pytest-uv stops with a usage error that includes uv's stderr when preparing a venv
fails (`pytest-uv: command failed with exit code N: ...`). Re-run with `-v` to stream
uv's output, then reproduce the step by hand:

```bash
# with uv.lock
uv venv --clear --python 3.13 .pytest-uv/py3.13
UV_PROJECT_ENVIRONMENT=.pytest-uv/py3.13 uv sync --frozen --python 3.13
# without a lockfile
uv venv --clear --python 3.13 .pytest-uv/py3.13
uv pip install --python .pytest-uv/py3.13/bin/python -e .
```

| Error                                                      | Fix                                                                                                      |
| ---------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `No interpreter found for Python 3.x`                      | `uv python install 3.x`, or allow downloads (`UV_PYTHON_DOWNLOADS` not `never`)                          |
| resolution fails for one version                           | a dependency doesn't support it; adjust `requires-python` or the dependency's markers                    |
| `-n` or `--dist` usage error                               | remove them (or pass `-n 0` against `addopts`); pytest-uv runs one worker per version with `--dist each` |
| `uv executable not found on PATH`                          | install uv, or set `UV` to its path                                                                      |
| `requires pytest-xdist`                                    | xdist is disabled (`-p no:xdist`) or not installed                                                       |
| tests collected on the controller but `0 items` on workers | test files outside the rootdir, or a `conftest.py` that filters them                                     |
