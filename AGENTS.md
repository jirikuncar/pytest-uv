# Agent Guide for pytest-uv

This document explains how to work in this repository effectively as an AI coding agent. Read this before making changes.

## Repository Overview

pytest-uv is a pytest plugin that runs tests across multiple Python versions using `uv` and `pytest-xdist`. See [README.md](README.md) for the full architecture and user-facing docs.

## Key Files

| File                               | Purpose                                          |
| ---------------------------------- | ------------------------------------------------ |
| `src/pytest_uv/plugin.py`          | pytest hooks — the main entry point              |
| `src/pytest_uv/resolver.py`        | version resolution (explicit, declared, auto)    |
| `src/pytest_uv/envs.py`            | venv creation and dependency installation via uv |
| `tests/test_plugin.py`             | unit tests for plugin hooks and tx spec building |
| `tests/test_resolver.py`           | unit tests for version resolution                |
| `tests/test_envs.py`               | unit tests for env preparation and caching       |
| `tests/test_smoke_multiversion.py` | quick integration smoke test                     |
| `tests/test_integration.py`        | full end-to-end tests (subprocess-based)         |

## Architecture

The plugin consists of three modules under `src/pytest_uv/`:

### `plugin.py` — pytest hooks

Registers the `--python-versions` CLI option and implements two hooks:

- **`pytest_configure`** (`tryfirst=True`): The main entry point. Resolves versions, prepares venvs, and injects `--tx popen//python=<path>` specs into xdist. Must run `tryfirst` so that tx/dist values are set before xdist's own `pytest_configure(trylast)` checks `_is_distribution_mode()`. Also sets `numprocesses = 0` to prevent xdist's `pytest_cmdline_main` from overwriting our custom tx specs. Includes a worker guard (`hasattr(config, "workerinput")`) to no-op on xdist workers where the plugin is also installed.

- **`pytest_configure_node`**: Injects `python_version` into each worker's `workerinput` dict so tests can introspect which version they're running on.

### `resolver.py` — version resolution

Three modes for determining which Python versions to test:

- **Explicit**: Parse comma-separated `"3.12,3.13"` directly.
- **Declared**: Read `[tool.pytest-uv].versions` from `pyproject.toml`.
- **Auto**: Intersect `requires-python` specifier with `uv python list --only-installed`.

### `envs.py` — environment preparation

Creates per-version virtual environments under `.pytest-uv/py{version}/`:

1. **`uv python install <version>`** — auto-download if not already installed.
1. **`uv venv --python <version> <path>`** — create an isolated venv.
1. **`uv pip install --python <bin> -e .[test]`** — install project + deps into the venv. Uses `--python` flag to explicitly target the venv (not `uv sync`, which always targets project `.venv`).
1. **`uv pip install --python <bin> pytest pytest-xdist`** — ensure test runner is available in the worker.

Environments are cached using a fingerprint hash of `pyproject.toml` and `uv.lock`. A `.multipy-stamp` file records the fingerprint; subsequent runs skip venv creation when the stamp matches.

## File Layout

```
pytest-uv/
├── pyproject.toml
├── src/pytest_uv/
│   ├── __init__.py
│   ├── plugin.py        # pytest hooks (configure, addoption, configure_node)
│   ├── resolver.py      # version resolution (explicit, declared, auto)
│   └── envs.py          # venv creation and dependency installation
├── tests/
│   ├── conftest.py      # integration marker handling
│   ├── test_plugin.py   # unit tests for hooks and tx spec building
│   ├── test_resolver.py # unit tests for all resolution modes
│   ├── test_envs.py     # unit tests for venv prep and caching
│   ├── test_integration.py          # end-to-end tests (subprocess)
│   ├── test_smoke_multiversion.py   # quick integration smoke test
│   └── fixtures/sample_project/     # sample project for e2e tests
└── .pytest-uv/          # created at runtime (gitignored)
    ├── py3.12/
    ├── py3.13/
    └── py3.14/
```

## Running Tests

### Unit tests (fast — expect ~0.25s)

```bash
uv run pytest tests/test_plugin.py tests/test_envs.py tests/test_resolver.py -v
```

Expected: ~51 tests, all pass in under 1 second. If this takes more than 5 seconds, something is wrong.

### Integration smoke test (expect ~2-15s)

```bash
timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v
```

Expected output pattern:

```
created: 2/2 workers
[gw0] linux Python 3.12.x ...
[gw1] linux Python 3.13.x ...
6 passed in ~1-2s
```

**Always use `timeout`** when running integration tests. The venv creation step calls `uv python install` and `uv pip install` which involve network I/O. If something hangs, you need the timeout to regain control.

### Full end-to-end tests (expect ~30-60s)

```bash
timeout 120 uv run pytest -m integration -v
```

## Timeouts and Getting Unstuck

**This is the most important section.** Subprocess calls to `uv` can hang if something goes wrong (network issue, lock contention, broken venv). Always wrap integration test runs with `timeout`:

| Command                   | Timeout | Expected Duration |
| ------------------------- | ------- | ----------------- |
| Unit tests                | 10s     | 0.25s             |
| Smoke test (cached venvs) | 30s     | 1-2s              |
| Smoke test (fresh venvs)  | 60s     | 10-15s            |
| Full e2e tests            | 120s    | 30-60s            |
| Any single `uv` command   | 30s     | 1-5s              |

```bash
# Good — always use timeout for integration tests
timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v

# Bad — can hang forever
uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v
```

### If tests hang or time out

1. **Check if .venv is intact:** `ls -la .venv/bin/python` — if missing, run `uv sync` to rebuild.
1. **Clean cached venvs:** `rm -rf .pytest-uv/` — stale venvs with bad stamps can cause failures.
1. **Check available Python versions:** `uv python list --only-installed` — note the correct flag is `--only-installed` (not `--installed`, not `--no-project`).
1. **Test uv directly:** `timeout 10 uv venv --python 3.12 /tmp/test-venv && echo OK` — if this hangs, uv itself has a problem.
1. **Isolate the problem:** Run a minimal subprocess test before debugging the full plugin:
   ```bash
   timeout 10 uv run python -c "import sys; print(sys.version)"
   ```

### If workers collect 0 items

This means xdist workers start but find no tests. Check:

- The test file exists and has actual test functions (not just markers)
- The test file is inside the project rootdir (external paths like `/tmp/test.py` won't be found by workers)
- `conftest.py` isn't filtering it out (`collect_ignore_glob` only applies to `fixtures/*`)

### If the plugin's pytest_configure runs on workers

The worker guard `hasattr(config, "workerinput")` must be the first check in `pytest_configure`. Without it, workers try to call `uv python install`, `uv venv`, etc., causing hangs or crashes.

## Critical Invariants — Do Not Violate

These invariants were discovered through extensive debugging. Violating any of them will cause subtle, hard-to-diagnose failures:

### 1. Never use `uv sync` for per-version venvs

`uv sync` **always** targets the project `.venv`. Even with `--python <path>`, `--active`, or `VIRTUAL_ENV` set, it destroys `.venv` and recreates it. This breaks the controller's environment. Always use:

```python
# Correct — targets specific venv
subprocess.run(["uv", "pip", "install", "--python", str(python_bin), ...])

# WRONG — destroys .venv
subprocess.run(["uv", "sync", "--frozen"])
```

### 2. Always specify venv location via `--python` flag

Never use the `VIRTUAL_ENV` environment variable to target a venv for `uv` commands. Use `--python <path-to-bin>` explicitly:

```python
# Correct
["uv", "pip", "install", "--python", str(python_bin), "pytest"]

# WRONG — uv may ignore VIRTUAL_ENV
env = {"VIRTUAL_ENV": str(env_path)}
["uv", "pip", "install", "pytest"]  # with env=env
```

### 3. `tryfirst=True` on `pytest_configure`

xdist's `pytest_configure(trylast=True)` calls `_is_distribution_mode()` which checks `dist != "no" and bool(tx)`. Our hook must set `config.option.tx` and `config.option.dist` **before** xdist reads them. If you change `tryfirst` to `trylast`, xdist will not see our tx specs and won't distribute.

### 4. Set `numprocesses = 0` after building tx specs

xdist's `pytest_cmdline_main(tryfirst=True)` checks if `numprocesses` is truthy. If it is, xdist overwrites `config.option.tx = ["popen"] * numprocesses`, destroying our per-version specs. Always neutralize it:

```python
config.option.numprocesses = 0  # after setting config.option.tx
```

### 5. Worker guard in `pytest_configure`

Since worker venvs get pytest-uv installed (via `-e .[test]`), the plugin's hooks run on workers too. The guard must be the first thing in `pytest_configure`:

```python
def pytest_configure(config):
    if hasattr(config, "workerinput"):
        return  # no-op on xdist workers
    ...
```

### 6. `uv python list` uses `--only-installed`

The flag to list only installed versions is `--only-installed`. The flags `--installed` and `--no-project` do not exist and will cause errors.

## Testing Gotchas

### MagicMock and `hasattr`

`MagicMock()` auto-creates any attribute, so `hasattr(mock, "workerinput")` is always `True`. When testing `pytest_configure`, use the `_make_controller_config()` helper in `test_plugin.py` which deletes `workerinput` from the mock:

```python
def _make_controller_config(**overrides):
    config = MagicMock()
    del config.workerinput  # so hasattr returns False
    ...
```

### `collect_ignore_glob` lives in conftest.py

Not in `pyproject.toml` — pytest doesn't read it from there. The pattern `["fixtures/*"]` prevents test collection inside the fixtures directory.

### Integration tests need the `integration` marker

Tests marked with `@pytest.mark.integration` are skipped when `uv` isn't found (handled by conftest.py's `pytest_collection_modifyitems`).

## Pre-commit Hooks

This project uses [pre-commit](https://pre-commit.com/) to enforce code quality. Run before every commit:

```bash
uv run pre-commit run --all-files
```

Hooks configured in `.pre-commit-config.yaml`:

| Hook                        | What it does                                            |
| --------------------------- | ------------------------------------------------------- |
| `trailing-whitespace`       | Strips trailing whitespace                              |
| `end-of-file-fixer`         | Ensures files end with a newline                        |
| `check-yaml` / `check-toml` | Validates YAML and TOML syntax                          |
| `check-merge-conflict`      | Detects unresolved merge conflict markers               |
| `check-added-large-files`   | Prevents committing large binaries                      |
| `ruff check --fix`          | Lints Python (via `uv run`, project-pinned version)     |
| `ruff format`               | Formats Python (via `uv run`, project-pinned version)   |
| `mdformat`                  | Formats Markdown (GFM tables, preserves mermaid blocks) |

**Always fix pre-commit failures before committing.** If `ruff check --fix` or `mdformat` auto-fixes files, stage the changes and re-run pre-commit to confirm they pass.

## Git Practices

- **Never force push.** Use regular `git push`. If push is rejected, investigate and merge or rebase carefully.
- Create clear, descriptive commit messages that explain the "why" not just the "what".
- Run `uv run pre-commit run --all-files` before committing.
- Run unit tests before committing. Run the smoke test before pushing if you changed plugin.py, envs.py, or resolver.py.
