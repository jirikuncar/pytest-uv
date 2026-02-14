"""Version resolution: determine which Python versions to test against."""

from __future__ import annotations

import re
import subprocess
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.version import Version


def resolve_versions(mode: str, pyproject: dict[str, Any]) -> list[str]:
    """Resolve Python versions based on the given mode.

    Args:
        mode: One of 'auto', 'declared', or a comma-separated version list
              like '3.11,3.12,3.13'.
        pyproject: Parsed pyproject.toml contents.

    Returns:
        Sorted list of minor version strings, e.g. ['3.11', '3.12'].

    Raises:
        ValueError: If mode is unknown or configuration is missing.
    """
    mode = mode.strip()

    # Explicit comma-separated versions: "3.11,3.12,3.13"
    if "," in mode or re.match(r"^\d+\.\d+$", mode):
        return sorted(
            {v.strip() for v in mode.split(",") if v.strip()},
            key=lambda v: Version(v),
        )

    if mode == "declared":
        try:
            versions = pyproject["tool"]["pytest-uv"]["versions"]
        except (KeyError, TypeError) as exc:
            raise ValueError(
                "Mode 'declared' requires [tool.pytest-uv].versions in pyproject.toml"
            ) from exc
        return sorted(versions, key=lambda v: Version(v))

    if mode == "auto":
        try:
            requires_python = pyproject["project"]["requires-python"]
        except (KeyError, TypeError) as exc:
            raise ValueError(
                "Mode 'auto' requires [project].requires-python in pyproject.toml"
            ) from exc
        spec = SpecifierSet(requires_python)
        installed = get_installed_versions()
        matched = {
            f"{v.major}.{v.minor}" for v in installed if v in spec
        }
        return sorted(matched, key=lambda v: Version(v))

    raise ValueError(f"Unknown --python-versions mode: {mode!r}")


def get_installed_versions() -> list[Version]:
    """Query uv for installed Python versions.

    Returns:
        List of packaging.version.Version objects.
    """
    result = subprocess.run(
        ["uv", "python", "list", "--only-installed"],
        capture_output=True,
        text=True,
        check=True,
    )
    return parse_uv_python_list(result.stdout)


def parse_uv_python_list(output: str) -> list[Version]:
    """Parse output of ``uv python list --installed``.

    Each line looks like:
        cpython-3.12.8-linux-x86_64-gnu    /home/user/.local/share/uv/python/...
        cpython-3.13.2-linux-x86_64-gnu    /home/user/.local/share/uv/python/...

    Returns:
        List of Version objects (one per line, patch-level).
    """
    versions: list[Version] = []
    for line in output.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        # First column is the identifier, e.g. "cpython-3.12.8-linux-x86_64-gnu"
        ident = line.split()[0]
        match = re.search(r"(\d+\.\d+\.\d+)", ident)
        if match:
            versions.append(Version(match.group(1)))
    return versions
