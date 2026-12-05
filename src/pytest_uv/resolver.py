"""Version resolution: determine which Python versions to test against."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Iterable
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version

_VERSION_RE = re.compile(r"[A-Za-z]*\d+(\.\d+){0,2}[A-Za-z0-9]*")


def resolve_versions(mode: str, pyproject: dict[str, Any], uv: str = "uv") -> list[str]:
    """Resolve Python versions based on the given mode.

    Args:
        mode: 'auto', 'declared', or a comma-separated list like '3.11,3.12'.
            Explicit and declared entries are passed to uv as-is, so requests
            such as '3.14t' or '3.15' (pre-release) work there.
        pyproject: Parsed pyproject.toml contents.
        uv: Path to the uv executable.

    Returns:
        Sorted, de-duplicated list of version requests, e.g. ['3.11', '3.12'].

    Raises:
        ValueError: If the mode is unknown, configuration is missing, or a
            version request is malformed.
    """
    mode = mode.strip()

    if mode == "declared":
        try:
            declared = pyproject["tool"]["pytest-uv"]["versions"]
        except (KeyError, TypeError) as exc:
            raise ValueError(
                "Mode 'declared' requires [tool.pytest-uv].versions in pyproject.toml"
            ) from exc
        if not isinstance(declared, list) or not all(
            isinstance(v, str) for v in declared
        ):
            raise ValueError(
                "[tool.pytest-uv].versions must be a list of strings, "
                'e.g. ["3.12", "3.13"]'
            )
        return _normalize(declared)

    if mode == "auto":
        try:
            requires_python = pyproject["project"]["requires-python"]
        except (KeyError, TypeError) as exc:
            raise ValueError(
                "Mode 'auto' requires [project].requires-python in pyproject.toml"
            ) from exc
        spec = SpecifierSet(requires_python)
        return _normalize(
            f"{v.major}.{v.minor}" for v in get_installed_versions(uv) if v in spec
        )

    return _normalize(mode.split(","))


def _normalize(requests: Iterable[str]) -> list[str]:
    unique: list[str] = []
    for raw in requests:
        request = raw.strip()
        if not request:
            continue
        if not _VERSION_RE.fullmatch(request):
            raise ValueError(
                f"invalid Python version {request!r}; expected 'auto', "
                "'declared' or a list like '3.12,3.13'"
            )
        if request not in unique:
            unique.append(request)
    return sorted(unique, key=_sort_key)


def _sort_key(request: str) -> tuple[Any, ...]:
    match = re.search(r"\d+(\.\d+)*", request)
    numeric = tuple(int(p) for p in match.group().split(".")) if match else ()
    return (numeric, request)


def get_installed_versions(uv: str = "uv") -> list[Version]:
    """Return final CPython releases (default builds) that uv finds installed."""
    cmd = [uv, "python", "list", "--only-installed", "--output-format", "json"]
    result = subprocess.run(
        cmd, capture_output=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise ValueError(
            f"{' '.join(cmd)} failed with exit code {result.returncode}\n"
            f"{result.stderr.rstrip()}"
        )
    return parse_uv_python_list(result.stdout)


def parse_uv_python_list(output: str) -> list[Version]:
    """Parse ``uv python list --output-format json`` output.

    Keeps only CPython, the default (GIL) variant and final releases, so
    free-threaded, debug and pre-release interpreters are never picked by
    'auto'.
    """
    versions: list[Version] = []
    for entry in json.loads(output or "[]"):
        if entry.get("implementation") != "cpython":
            continue
        if entry.get("variant", "default") != "default":
            continue
        try:
            version = Version(entry["version"])
        except (KeyError, InvalidVersion):
            continue
        if version.is_prerelease or version.is_devrelease:
            continue
        versions.append(version)
    return versions
