"""Version resolution: determine which Python versions to test against."""

from __future__ import annotations

import itertools
import json
import re
import subprocess
from collections.abc import Iterable
from typing import Any

from packaging.specifiers import InvalidSpecifier, Specifier, SpecifierSet
from packaging.utils import canonicalize_name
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


_EXTRA_RE = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?")

ExtrasSet = tuple[str, ...]


def resolve_extras(mode: str | None, pyproject: dict[str, Any]) -> list[ExtrasSet]:
    """Resolve the extras sets each version is tested with.

    Args:
        mode: ``None`` (no extras), 'declared' ([tool.pytest-uv].extras) or a
            comma-separated list of sets, where '+' joins extras within a set
            and '-' is the set without extras, e.g. '-,postgres,postgres+redis'.
        pyproject: Parsed pyproject.toml contents.

    Returns:
        De-duplicated sets of normalized extra names, each sorted, in the
        order given, e.g. [(), ('postgres',)].

    Raises:
        ValueError: If the mode or configuration is malformed, or an extra is
            not in [project.optional-dependencies].
    """
    if mode is None:
        return [()]
    mode = mode.strip()
    if mode == "declared":
        try:
            declared = pyproject["tool"]["pytest-uv"]["extras"]
        except (KeyError, TypeError) as exc:
            raise ValueError(
                "--extras=declared requires [tool.pytest-uv].extras in pyproject.toml"
            ) from exc
        if not isinstance(declared, list) or not all(
            isinstance(s, list) and all(isinstance(e, str) for e in s) for s in declared
        ):
            raise ValueError(
                "[tool.pytest-uv].extras must be a list of lists of strings, "
                'e.g. [[], ["postgres"]]'
            )
        sets: list[list[str]] = declared
    else:
        sets = [
            [] if item.strip() == "-" else item.split("+")
            for item in mode.split(",")
            if item.strip()
        ]
    resolved: list[ExtrasSet] = []
    for raw in sets:
        extras = _normalize_extras(raw)
        if extras not in resolved:
            resolved.append(extras)
    if not resolved:
        raise ValueError(f"no extras sets in --extras={mode}")
    _check_declared(resolved, pyproject)
    return resolved


def _normalize_extras(raw: Iterable[str]) -> ExtrasSet:
    names: set[str] = set()
    for extra in raw:
        extra = extra.strip()
        if not _EXTRA_RE.fullmatch(extra):
            raise ValueError(
                f"invalid extra {extra!r}; expected a list like "
                "'-,postgres,postgres+redis'"
            )
        names.add(canonicalize_name(extra))
    return tuple(sorted(names))


def _check_declared(sets: list[ExtrasSet], pyproject: dict[str, Any]) -> None:
    project = pyproject.get("project")
    if not isinstance(project, dict) or "optional-dependencies" in project.get(
        "dynamic", []
    ):
        return
    known = {canonicalize_name(e) for e in project.get("optional-dependencies", {})}
    unknown = sorted({e for s in sets for e in s} - known)
    if unknown:
        raise ValueError(
            f"unknown extras {', '.join(unknown)}; "
            "[project.optional-dependencies] defines "
            f"{', '.join(sorted(known)) or 'none'}"
        )


DepsSet = tuple[tuple[str, str], ...]


def resolve_deps(modes: list[str] | None, pyproject: dict[str, Any]) -> list[DepsSet]:
    """Resolve the dependency versions each environment is pinned to.

    Args:
        modes: ``None`` (no pins) or values of ``--deps``: 'declared'
            ([tool.pytest-uv.deps]) or 'name=v1,v2'. Each version is a
            PEP 440 version, where '4.2' means '==4.2.*', or one PEP 440
            specifier clause such as '>=5' or '~=4.2'; the comma separates
            versions, so a clause cannot hold one: '>=4.2,<5' is two cells.
        pyproject: Parsed pyproject.toml contents.

    Returns:
        The product of every package's versions, in the order given, e.g.
        [(('django', '4.2'),), (('django', '5.2'),)].

    Raises:
        ValueError: If a value or the configuration is malformed, or a
            package is listed twice.
    """
    if not modes:
        return [()]
    packages: dict[str, list[str]] = {}
    for mode in modes:
        mode = mode.strip()
        if mode == "declared":
            items = list(_declared_deps(pyproject).items())
        else:
            name, sep, values = mode.partition("=")
            if not sep:
                raise ValueError(
                    f"invalid --deps={mode}; expected 'declared' or a list like "
                    "'django=4.2,5.2'"
                )
            items = [(name, values.split(","))]
        for name, values in items:
            key = _dep_name(name)
            if key in packages:
                raise ValueError(f"--deps lists {key} more than once")
            packages[key] = _dep_values(key, values)
    return [
        tuple(zip(packages, combo)) for combo in itertools.product(*packages.values())
    ]


def is_bare_version(value: str) -> bool:
    """Whether a ``--deps`` value is a version (``4.2``) and not a specifier."""
    try:
        Version(value)
    except InvalidVersion:
        return False
    return True


def dep_requirement(name: str, value: str) -> str:
    """The requirement installed for one pinned version, e.g. 'django==4.2.*'."""
    return f"{name}=={value}.*" if is_bare_version(value) else f"{name}{value}"


def _declared_deps(pyproject: dict[str, Any]) -> dict[str, list[str]]:
    try:
        declared = pyproject["tool"]["pytest-uv"]["deps"]
    except (KeyError, TypeError) as exc:
        raise ValueError(
            "--deps=declared requires [tool.pytest-uv.deps] in pyproject.toml"
        ) from exc
    if not isinstance(declared, dict) or not all(
        isinstance(v, list) and all(isinstance(s, str) for s in v)
        for v in declared.values()
    ):
        raise ValueError(
            "[tool.pytest-uv.deps] must map package names to lists of versions, "
            'e.g. django = ["4.2", "5.2"]'
        )
    return declared


def _dep_name(name: str) -> str:
    name = name.strip()
    if not _EXTRA_RE.fullmatch(name):
        raise ValueError(f"invalid package name {name!r} in --deps")
    return canonicalize_name(name)


def _check_dep_value(name: str, value: str) -> None:
    try:
        Specifier(dep_requirement("", value))
    except InvalidSpecifier as exc:
        raise ValueError(
            f"invalid version {value!r} for {name} in --deps; expected a version "
            "such as '4.2' or one specifier clause such as '>=5' (a comma "
            "always separates versions, so ranges are not possible)"
        ) from exc


def _dep_values(name: str, raw: list[str]) -> list[str]:
    values: list[str] = []
    for value in raw:
        value = value.strip()
        if not value:
            continue
        _check_dep_value(name, value)
        if value not in values:
            values.append(value)
    if not values:
        raise ValueError(f"no versions for {name} in --deps")
    return values
