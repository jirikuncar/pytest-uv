"""Resolve the action's python-versions input to a comma-separated list of uv requests."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version


def downloadable_minors(spec: SpecifierSet) -> list[str]:
    listing = subprocess.run(
        ["uv", "python", "list", "--output-format", "json"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    latest: dict[tuple[int, int], Version] = {}
    for entry in json.loads(listing):
        if (
            entry.get("implementation") != "cpython"
            or entry.get("variant") != "default"
        ):
            continue
        try:
            version = Version(entry["version"])
        except (KeyError, InvalidVersion):
            continue
        if version.is_prerelease or version.is_devrelease:
            continue
        key = (version.major, version.minor)
        latest[key] = max(latest.get(key, version), version)
    return [
        f"{major}.{minor}" for (major, minor), v in sorted(latest.items()) if v in spec
    ]


def resolve(mode: str, pyproject: dict) -> list[str]:
    mode = mode.strip()
    config = pyproject.get("tool", {}).get("pytest-uv", {})
    if mode == "declared":
        if "versions" not in config:
            sys.exit("python-versions: declared needs [tool.pytest-uv].versions")
        versions = config["versions"]
        if not isinstance(versions, list) or not all(
            isinstance(v, str) for v in versions
        ):
            sys.exit(
                '[tool.pytest-uv].versions must be a list of strings, e.g. ["3.12"]'
            )
        return versions
    if mode == "auto":
        requires = pyproject.get("project", {}).get("requires-python")
        if not requires:
            sys.exit("python-versions: auto needs [project].requires-python")
        return downloadable_minors(SpecifierSet(requires))
    return [v.strip() for v in mode.replace(" ", ",").split(",") if v.strip()]


def main() -> None:
    mode, root = sys.argv[1], Path(sys.argv[2])
    path = root / "pyproject.toml"
    pyproject = tomllib.loads(path.read_text()) if path.exists() else {}
    versions = resolve(mode, pyproject)
    if not versions:
        sys.exit(f"python-versions: {mode!r} matched no Python version")
    print(",".join(versions))


if __name__ == "__main__":
    main()
