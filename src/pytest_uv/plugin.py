"""pytest plugin: hooks for multi-version testing with uv and xdist."""

from __future__ import annotations

import os
import warnings
from itertools import cycle
from pathlib import Path
from typing import Any

import pytest

from .envs import prepare_envs
from .resolver import resolve_versions

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib  # type: ignore[no-redef]


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("uv", "Multi-version testing with uv")
    group.addoption(
        "--python-versions",
        dest="python_versions",
        default=None,
        help=(
            "Run tests across multiple Python versions via xdist. "
            "Modes: 'auto' (from requires-python), 'declared' (from config), "
            "or explicit like '3.11,3.12,3.13'. "
            "Requires pytest-xdist. Use --dist/-n to control distribution."
        ),
    )


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Resolve Python versions, prepare venvs, and inject xdist --tx specs.

    Must run tryfirst so the tx/dist values are visible when xdist's own
    pytest_configure(trylast) calls _is_distribution_mode().
    """
    # No-op on xdist workers — only the controller prepares envs.
    if hasattr(config, "workerinput"):
        return

    mode = config.getoption("python_versions", default=None)
    if mode is None:
        return

    pyproject = _load_pyproject()
    versions = resolve_versions(mode, pyproject)
    if not versions:
        raise pytest.UsageError("No matching Python versions found")

    venv_dir = (
        pyproject.get("tool", {})
        .get("pytest-uv", {})
        .get("venv-dir", ".pytest-uv")
    )
    python_paths = prepare_envs(versions, venv_dir, pyproject)

    # Build version -> python_path mapping
    version_map = dict(zip(python_paths, versions))

    # Determine number of workers and build tx specs
    tx_specs = _build_tx_specs(config, python_paths, versions)

    config.option.tx = tx_specs

    # Default to --dist each if user didn't explicitly set it
    if getattr(config.option, "dist", "no") == "no":
        config.option.dist = "each"

    # Neutralise numprocesses so xdist's pytest_cmdline_main does NOT
    # overwrite our tx specs with generic ["popen"] * N.
    config.option.numprocesses = 0

    # Store version mapping for worker metadata (path -> version)
    config._multipy_versions = version_map  # type: ignore[attr-defined]


def _build_tx_specs(
    config: pytest.Config,
    python_paths: list[str],
    versions: list[str],
) -> list[str]:
    """Build the list of xdist --tx specs based on -n and version count.

    Sharding strategy:
    - Without -n: one tx spec per version (--dist each runs all tests on each).
    - -n auto: at least one runner per version. Extra runners (up to CPU count)
      are distributed round-robin across versions.
    - -n N where N >= num_versions: N runners distributed round-robin.
    - -n N where N < num_versions: warn, but still create one spec per version
      so every version is tested (xdist will manage sequentially).
    """
    num_versions = len(versions)
    numprocesses = getattr(config.option, "numprocesses", None)

    if numprocesses is None:
        # No -n flag: one worker per version
        return [f"popen//python={path}" for path in python_paths]

    if numprocesses == "auto":
        # -n auto: use CPU count, but at least num_versions
        cpu_count = os.cpu_count() or 1
        num_workers = max(cpu_count, num_versions)
    else:
        num_workers = int(numprocesses)

    if num_workers < num_versions:
        warnings.warn(
            f"pytest-uv: -n {num_workers} is less than the number of Python "
            f"versions ({num_versions}). Each version will still get a runner, "
            f"but xdist will run them sequentially as runners finish. "
            f"Use -n auto or -n {num_versions}+ for full parallelism.",
            UserWarning,
            stacklevel=2,
        )
        # Still give each version a runner
        num_workers = num_versions

    # Distribute runners round-robin across versions
    tx_specs = []
    path_cycle = cycle(python_paths)
    for _ in range(num_workers):
        path = next(path_cycle)
        tx_specs.append(f"popen//python={path}")

    # Override numprocesses so xdist doesn't add its own generic specs
    config.option.numprocesses = num_workers

    return tx_specs


def pytest_configure_node(node: Any) -> None:
    """Inject python_version into workerinput for each xdist worker."""
    multipy = getattr(node.config, "_multipy_versions", None)
    if multipy:
        python_path = node.gateway.spec.python
        node.workerinput["python_version"] = multipy.get(python_path, "unknown")


def _load_pyproject() -> dict[str, Any]:
    """Load and parse pyproject.toml from the current directory."""
    path = Path("pyproject.toml")
    if not path.exists():
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f)
