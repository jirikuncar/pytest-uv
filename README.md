# pytest-uv

Multi-version Python testing with [uv](https://docs.astral.sh/uv/) and [pytest-xdist](https://github.com/pytest-dev/pytest-xdist).

pytest-uv is a pytest plugin that automates running your test suite across multiple Python versions in parallel. It resolves which versions to test, creates isolated per-version virtual environments via `uv`, and delegates parallel execution to pytest-xdist — all from a single `pytest` invocation.

```
pytest --python-versions 3.12,3.13,3.14
```

## How It Works

```mermaid
graph TD
    A["pytest controller<br/>(project .venv)"] --> B["1. resolve versions<br/>(resolver.py)"]
    B --> C["2. prepare venvs<br/>(envs.py)"]
    C --> D["3. inject --tx specs<br/>into xdist"]
    D --> E["gw0 — Python 3.12<br/>.pytest-uv/py3.12"]
    D --> F["gw1 — Python 3.13<br/>.pytest-uv/py3.13"]
    D --> G["gw2 — Python 3.14<br/>.pytest-uv/py3.14"]
    E --> H["all tests run<br/>on each worker"]
    F --> H
    G --> H
```

## Installation

```bash
uv add --dev pytest-uv
```

Or install directly:

```bash
pip install pytest-uv
```

pytest-uv depends on `pytest`, `pytest-xdist`, and `packaging`. It requires Python 3.10+ and `uv` to be available on PATH.

## Usage

### Explicit versions

```bash
pytest --python-versions 3.11,3.12,3.13
```

Specify exact minor versions as a comma-separated list.

### Auto mode

```bash
pytest --python-versions auto
```

Reads `requires-python` from your `pyproject.toml`, finds all locally installed versions that satisfy the specifier (via `uv python list --only-installed`), and tests against each.

### Declared mode

```bash
pytest --python-versions declared
```

Reads an explicit version list from your `pyproject.toml`:

```toml
[tool.pytest-uv]
versions = ["3.11", "3.12", "3.13"]
```

### Controlling parallelism

By default, one xdist worker is created per Python version with `--dist each` (every test runs on every version). You can combine with `-n`:

```bash
# One worker per version (default)
pytest --python-versions 3.12,3.13

# More workers than versions — round-robin assignment
pytest --python-versions 3.12,3.13 -n 6

# Auto — use CPU count, at least one per version
pytest --python-versions 3.12,3.13 -n auto
```

## Configuration

In `pyproject.toml`:

```toml
[tool.pytest-uv]
# Directory for per-version venvs (default: ".pytest-uv")
venv-dir = ".pytest-uv"

# Explicit version list for --python-versions declared
versions = ["3.11", "3.12", "3.13"]

# Custom install args (default: ["-e", ".[test]"])
install-args = ["-e", ".[dev]"]
```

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
2. **`uv venv --python <version> <path>`** — create an isolated venv.
3. **`uv pip install --python <bin> -e .[test]`** — install project + deps into the venv. Uses `--python` flag to explicitly target the venv (not `uv sync`, which always targets project `.venv`).
4. **`uv pip install --python <bin> pytest pytest-xdist`** — ensure test runner is available in the worker.

Environments are cached using a fingerprint hash of `pyproject.toml` and `uv.lock`. A `.multipy-stamp` file records the fingerprint; subsequent runs skip venv creation when the stamp matches.

### Critical design constraints

These were discovered through debugging and must not be violated:

1. **Never use `uv sync` for per-version venvs.** `uv sync` always targets the project `.venv` directory regardless of `--python`, `--active`, or `VIRTUAL_ENV`. It will destroy and recreate `.venv`, breaking the controller's environment.

2. **Always use `--python <path>` flag** (not `VIRTUAL_ENV` env var) when running `uv pip install` to target a specific venv.

3. **`tryfirst=True` on `pytest_configure`** is required. xdist's own `pytest_configure(trylast)` calls `_is_distribution_mode()` which checks `dist != "no" and bool(tx)`. Our hook must set those values first.

4. **Set `numprocesses = 0`** after building tx specs. xdist's `pytest_cmdline_main(tryfirst)` overwrites `config.option.tx = ["popen"] * numprocesses` when numprocesses is truthy.

5. **Worker guard is mandatory.** Since pytest-uv gets installed into worker venvs (via `-e .[test]`), its `pytest_configure` hook runs on workers too. Without the guard, workers would try to run `uv python install`, `uv venv`, etc.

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

## Development

```bash
# Clone and install
git clone <repo>
cd pytest-uv
uv sync

# Run unit tests (~0.25s)
uv run pytest tests/test_plugin.py tests/test_envs.py tests/test_resolver.py -v

# Run integration smoke test (~2s on second run with cached venvs)
uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v

# Run full end-to-end tests
uv run pytest -m integration -v
```

## License

MIT
