# pytest-uv

Multi-version Python testing with [uv](https://docs.astral.sh/uv/) and [pytest-xdist](https://github.com/pytest-dev/pytest-xdist).

pytest-uv is a pytest plugin that automates running your test suite across multiple Python versions in parallel. It resolves which versions to test, creates isolated per-version virtual environments via `uv`, and delegates parallel execution to pytest-xdist — all from a single `pytest` invocation.

```
pytest --python-versions 3.12,3.13,3.14
```

## How It Works

```mermaid
graph TD
    A["pytest controller
    (project .venv)"] --> B["1. resolve versions
    (resolver.py)"]
    B --> C["2. prepare venvs
    (envs.py)"]
    C --> D["3. inject tx specs
    into xdist"]
    D --> E["gw0: Python 3.12
    .pytest-uv/py3.12"]
    D --> F["gw1: Python 3.13
    .pytest-uv/py3.13"]
    D --> G["gw2: Python 3.14
    .pytest-uv/py3.14"]
    E --> H["all tests run
    on each worker"]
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

## Debugging version-specific failures

### Re-running failed tests (`--lf`)

`--lf` works with pytest-uv, but pytest's `lastfailed` cache stores node IDs
**without version information** (e.g. `tests/test_foo.py::test_bar`). This means
`--lf` re-runs the failed test on **all** configured versions, not just the
version that failed.

To re-run only on the version that failed, narrow `--python-versions`:

```bash
# A test failed on 3.13 — re-run last-failed on just that version
pytest --python-versions 3.13 --lf -v
```

### Using `--pdb` and other interactive debuggers

pytest-xdist does not support `--pdb` (workers run in subprocesses). To drop
into a debugger for a version-specific failure, run pytest directly with the
per-version venv python and disable the plugin:

```bash
# Debug a 3.13-only failure interactively
.pytest-uv/py3.13/bin/python -m pytest tests/test_foo.py::test_bar \
    --pdb -p no:uv --override-ini="addopts="
```

This bypasses xdist entirely and runs the test in-process on the target Python
version, giving you full access to `--pdb`, `--pdb-trace`, `breakpoint()`, and
any other interactive features.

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
