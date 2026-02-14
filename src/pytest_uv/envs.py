"""Environment preparation: create per-version venvs with all dependencies via uv."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def prepare_envs(
    versions: list[str],
    venv_dir: str,
    pyproject: dict[str, Any],
) -> list[str]:
    """Create (or reuse) per-version venvs and return their Python paths.

    Args:
        versions: Minor version strings, e.g. ['3.11', '3.12'].
        venv_dir: Directory to store venvs (default '.pytest-uv').
        pyproject: Parsed pyproject.toml contents.

    Returns:
        List of absolute paths to Python executables, one per version.
    """
    base = Path(venv_dir)
    base.mkdir(parents=True, exist_ok=True)
    fingerprint = compute_fingerprint()
    python_paths: list[str] = []

    for version in versions:
        env_path = base / f"py{version}"
        python_bin = python_bin_path(env_path)
        stamp = env_path / ".multipy-stamp"

        if _is_fresh(python_bin, stamp, fingerprint):
            python_paths.append(str(python_bin))
            continue

        # Ensure the Python version is installed (auto-download if needed)
        _ensure_python_installed(version)

        # Create venv — target specified via positional path argument
        subprocess.run(
            ["uv", "venv", "--python", version, str(env_path)],
            check=True,
        )

        # Install project dependencies into the per-version venv.
        # We always use ``uv pip install --python <bin>`` to explicitly
        # target the venv.  ``uv sync`` cannot be used here because it
        # always targets the project .venv (and would destroy it).
        install_args = (
            pyproject.get("tool", {})
            .get("pytest-uv", {})
            .get("install-args", ["-e", ".[test]"])
        )
        subprocess.run(
            ["uv", "pip", "install", "--python", str(python_bin)] + install_args,
            check=True,
        )

        # Always ensure pytest + pytest-xdist are available in the worker
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--python",
                str(python_bin),
                "pytest",
                "pytest-xdist",
            ],
            check=True,
        )

        env_path.mkdir(parents=True, exist_ok=True)
        stamp.write_text(fingerprint)
        python_paths.append(str(python_bin))

    return python_paths


def python_bin_path(env_path: Path) -> Path:
    """Return the path to the Python binary inside a venv."""
    if sys.platform == "win32":
        return env_path / "Scripts" / "python.exe"
    return env_path / "bin" / "python"


def compute_fingerprint() -> str:
    """Compute a hash fingerprint from pyproject.toml and uv.lock (if present)."""
    h = hashlib.sha256()
    for filename in ("pyproject.toml", "uv.lock"):
        p = Path(filename)
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _is_fresh(python_bin: Path, stamp: Path, fingerprint: str) -> bool:
    """Check whether an existing venv is up to date."""
    return python_bin.exists() and stamp.exists() and stamp.read_text() == fingerprint


def _ensure_python_installed(version: str) -> None:
    """Install a Python version via uv if not already available."""
    subprocess.run(
        ["uv", "python", "install", version],
        check=True,
    )


def _base_env() -> dict[str, str]:
    """Return a copy of the current environment suitable for subprocess calls."""
    return dict(os.environ)
