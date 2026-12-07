"""Environment preparation: one uv-managed venv per Python version."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import url2pathname

import pytest
from packaging.specifiers import SpecifierSet
from packaging.version import Version

from ._lock import file_lock
from .resolver import DepsSet, dep_requirement

DEFAULT_VENV_DIR = ".pytest-uv"
STAMP_NAME = ".pytest-uv-stamp"
_STAMP_FORMAT = 1

Log = Callable[[str], None]

_PROBE = """\
import importlib.util, json, platform, sys
print(json.dumps({
    "python": platform.python_version(),
    "sys_path": sys.path,
    "missing": [m for m in ("pytest", "xdist", "pytest_uv")
                if importlib.util.find_spec(m) is None],
}))
"""


@dataclass(frozen=True)
class Settings:
    """``[tool.pytest-uv]`` configuration (paths resolved against the rootdir).

    Keys:
        versions: list used by ``--python-versions=declared``.
        extras: list of extras sets used by ``--extras=declared``.
        deps: package versions used by ``--deps=declared``.
        venv-dir: where venvs live, default ``.pytest-uv``.
        sync-args: extra ``uv sync`` arguments when ``uv.lock`` exists,
            default ``[]`` (uv's default groups, i.e. ``dev``, apply).
        install-args: ``uv pip install`` arguments when there is no
            ``uv.lock``. Default: ``-e .`` (``-e .[test]`` if a ``test``
            extra exists) plus ``--group test`` and ``--group dev`` for each
            of those dependency groups that exists.
    """

    root: Path
    venv_dir: Path
    sync_args: tuple[str, ...]
    install_args: tuple[str, ...]
    default_install: bool = True

    @property
    def lockfile(self) -> Path:
        return self.root / "uv.lock"

    @classmethod
    def from_pyproject(cls, pyproject: dict[str, Any], root: Path) -> Settings:
        table = pyproject.get("tool", {}).get("pytest-uv", {})
        if not isinstance(table, dict):
            raise pytest.UsageError("[tool.pytest-uv] must be a table")
        venv_dir = table.get("venv-dir", DEFAULT_VENV_DIR)
        if not isinstance(venv_dir, str) or not venv_dir:
            raise pytest.UsageError("[tool.pytest-uv].venv-dir must be a string")
        install_args = table.get("install-args")
        return cls(
            root=root,
            venv_dir=root / venv_dir,
            sync_args=_str_list(table, "sync-args", []),
            install_args=(
                _str_list(table, "install-args", [])
                if install_args is not None
                else tuple(default_install_args(pyproject, root))
            ),
            default_install=install_args is None,
        )


def _str_list(table: dict[str, Any], key: str, default: list[str]) -> tuple[str, ...]:
    value = table.get(key, default)
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise pytest.UsageError(f"[tool.pytest-uv].{key} must be a list of strings")
    return tuple(value)


def default_install_args(pyproject: dict[str, Any], root: Path) -> list[str]:
    """Default ``uv pip install`` arguments for projects without ``uv.lock``."""
    if not any((root / f).exists() for f in ("pyproject.toml", "setup.py")):
        return []
    extras = pyproject.get("project", {}).get("optional-dependencies", {})
    args = ["-e", ".[test]" if "test" in extras else "."]
    groups = pyproject.get("dependency-groups", {})
    for group in ("test", "dev"):
        if group in groups:
            args += ["--group", group]
    return args


@dataclass(frozen=True)
class Env:
    """A prepared environment for one version, extras set and pinned deps."""

    version: str
    python: Path
    full_version: str
    sys_path: tuple[str, ...]
    extras: tuple[str, ...] = ()
    deps: DepsSet = ()

    @property
    def label(self) -> str:
        return env_label(self.version, self.extras, self.deps)


def env_label(version: str, extras: tuple[str, ...] = (), deps: DepsSet = ()) -> str:
    """``3.13``, ``3.13+postgres`` or ``3.13+postgres~django-4.2``."""
    return "+".join([version, *extras]) + "".join(
        f"~{name}-{value}" if _is_bare(value) else f"~{name}{value}"
        for name, value in deps
    )


def env_dir_name(version: str, extras: tuple[str, ...] = (), deps: DepsSet = ()) -> str:
    """The venv directory: ``py<label>``, with specifiers replaced by a hash."""
    safe = tuple(
        (
            name,
            value
            if _is_bare(value)
            else hashlib.sha256(value.encode()).hexdigest()[:8],
        )
        for name, value in deps
    )
    return "py" + env_label(version, extras, safe)


def _is_bare(value: str) -> bool:
    return dep_requirement("", value).endswith(".*")


def prepare_envs(
    versions: list[str],
    settings: Settings,
    *,
    extras: list[tuple[str, ...]] | None = None,
    deps: list[DepsSet] | None = None,
    uv: str = "uv",
    log: Log | None = None,
) -> list[Env]:
    """Create or reuse one venv per version, extras set and deps set, in parallel.

    Each venv is guarded by a file lock so concurrent pytest runs do not race.
    uv output is captured unless ``log`` is given, in which case every line is
    passed to it. Failures raise ``pytest.UsageError`` with uv's output.
    """
    settings.venv_dir.mkdir(parents=True, exist_ok=True)
    gitignore = settings.venv_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n")
    cells = [
        (v, e, d, env_command(v, settings, e, d))
        for v in versions
        for e in (extras or [()])
        for d in (deps or [()])
    ]
    with ThreadPoolExecutor(max_workers=max(len(cells), 1)) as pool:
        futures = [
            pool.submit(_prepare_env, *cell, settings, uv, log) for cell in cells
        ]
        return [f.result() for f in futures]


def python_bin_path(env_path: Path) -> Path:
    """Return the path to the Python binary inside a venv."""
    if sys.platform == "win32":
        return env_path / "Scripts" / "python.exe"
    return env_path / "bin" / "python"


def env_command(
    version: str,
    settings: Settings,
    extras: tuple[str, ...] = (),
    deps: DepsSet = (),
) -> list[str]:
    """The uv command that installs the project into the venv (sans paths).

    Without ``uv.lock``, extras are added to the editable install of the
    default ``install-args``; custom ``install-args`` cannot take extras.
    Pinned deps join the install; with ``uv.lock`` they are installed after
    the sync (see ``_build_env``).
    """
    if settings.lockfile.exists():
        extra_args = [arg for e in extras for arg in ("--extra", e)]
        return [
            "sync",
            "--frozen",
            "--python",
            version,
            *extra_args,
            *settings.sync_args,
        ]
    install_args = list(settings.install_args)
    if extras:
        if not settings.default_install or install_args[:1] != ["-e"]:
            raise pytest.UsageError(
                "pytest-uv: --extras needs uv.lock or the default install-args; "
                "with custom [tool.pytest-uv].install-args, name the extras there"
            )
        install_args[1] = _with_extras(install_args[1], extras)
    return ["pip", "install", *install_args, *dep_requirements(deps)]


def dep_requirements(deps: DepsSet) -> list[str]:
    """Requirements for a deps set, e.g. ``["django==4.2.*"]``."""
    return [dep_requirement(name, value) for name, value in deps]


def _with_extras(target: str, extras: tuple[str, ...]) -> str:
    path, _, current = target.partition("[")
    names = [n for n in current.rstrip("]").split(",") if n]
    names += [e for e in extras if e not in names]
    return f"{path}[{','.join(names)}]"


def compute_fingerprint(root: Path, version: str, command: list[str]) -> str:
    """Hash of everything that, when changed, requires rebuilding the venv."""
    h = hashlib.sha256(
        json.dumps([_STAMP_FORMAT, version, command, _self_identity()]).encode()
    )
    for name in ("pyproject.toml", "uv.lock", *_referenced_files(command)):
        path = root / name
        h.update(name.encode())
        h.update(path.read_bytes() if path.is_file() else b"\0")
    return h.hexdigest()[:16]


def _self_identity() -> list[str]:
    try:
        dist = importlib.metadata.distribution("pytest-uv")
    except importlib.metadata.PackageNotFoundError:
        return []
    return [dist.version, dist.read_text("direct_url.json") or ""]


def _referenced_files(command: list[str]) -> list[str]:
    """Requirement and constraint files named by ``-r``/``-c`` style options."""
    options = {"-r", "--requirement", "-c", "--constraint", "--constraints"}
    files = []
    for option, value in zip(command, command[1:]):
        if option in options:
            files.append(value)
    for arg in command:
        name, sep, value = arg.partition("=")
        if sep and name in options:
            files.append(value)
    return files


def read_stamp(env_path: Path, fingerprint: str) -> Env | None:
    """Return the recorded env if its stamp matches and its paths still exist.

    The path check catches a uv-managed Python that was upgraded or removed
    since the venv was built.
    """
    python = python_bin_path(env_path)
    try:
        data = json.loads((env_path / STAMP_NAME).read_text())
    except (OSError, ValueError):
        return None
    if (
        not python.exists()
        or not isinstance(data, dict)
        or data.get("fingerprint") != fingerprint
        or not isinstance(data.get("sys_path"), list)
        or not all(Path(p).exists() for p in data["sys_path"] if not p.endswith(".zip"))
    ):
        return None
    return Env(
        version=data.get("version", ""),
        python=python,
        full_version=str(data.get("python", "")),
        sys_path=tuple(data["sys_path"]),
        extras=tuple(data.get("extras", ())),
        deps=tuple((n, v) for n, v in data.get("deps", ())),
    )


def _prepare_env(
    version: str,
    extras: tuple[str, ...],
    deps: DepsSet,
    command: list[str],
    settings: Settings,
    uv: str,
    log: Log | None,
) -> Env:
    name = env_dir_name(version, extras, deps)
    env_path = settings.venv_dir / name
    fingerprint = compute_fingerprint(
        settings.root, version, [*command, *dep_requirements(deps)]
    )
    with file_lock(settings.venv_dir / f".{name}.lock"):
        cached = read_stamp(env_path, fingerprint)
        if cached is not None:
            return cached
        env = _build_env(version, extras, deps, env_path, command, settings, uv, log)
        (env_path / STAMP_NAME).write_text(
            json.dumps(
                {
                    "fingerprint": fingerprint,
                    "version": version,
                    "extras": list(extras),
                    "deps": [list(d) for d in deps],
                    "python": env.full_version,
                    "sys_path": list(env.sys_path),
                },
                indent=2,
            )
        )
        return env


def _build_env(
    version: str,
    extras: tuple[str, ...],
    deps: DepsSet,
    env_path: Path,
    command: list[str],
    settings: Settings,
    uv: str,
    log: Log | None,
) -> Env:
    python = python_bin_path(env_path)
    run_env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    prefix = f"[py{env_label(version, extras, deps)}] "

    def run(*args: str, extra_env: dict[str, str] | None = None) -> None:
        _run([uv, *args], settings.root, {**run_env, **(extra_env or {})}, log, prefix)

    if env_path.exists() and not (env_path / "pyvenv.cfg").exists():
        # uv refuses to --clear a directory that is not a venv.
        shutil.rmtree(env_path)
    run("venv", "--clear", "--python", version, str(env_path))
    if command[0] == "sync":
        run(*command, extra_env={"UV_PROJECT_ENVIRONMENT": str(env_path)})
        if deps:
            run("pip", "install", "--python", str(python), *dep_requirements(deps))
            run("pip", "check", "--python", str(python))
    elif len(command) > 2:
        run("pip", "install", "--python", str(python), *command[2:])

    probe = _probe(python, settings.root, log, prefix)
    missing = _missing_requirements(probe["missing"], probe["python"])
    if missing:
        run("pip", "install", "--python", str(python), *missing)
        probe = _probe(python, settings.root, log, prefix)

    return Env(
        version=version,
        python=python,
        full_version=probe["python"],
        sys_path=tuple(probe["sys_path"]),
        extras=extras,
        deps=deps,
    )


def _probe(python: Path, cwd: Path, log: Log | None, prefix: str) -> dict[str, Any]:
    # -I: no cwd, PYTHONPATH or user site, i.e. only the venv's own sys.path.
    output = _run([str(python), "-I", "-c", _PROBE], cwd, None, None, prefix)
    return json.loads(output.strip().splitlines()[-1])


def _missing_requirements(missing: list[str], python_version: str) -> list[str]:
    requirements: list[str] = []
    if "pytest" in missing:
        requirements.append("pytest")
    if "xdist" in missing:
        requirements.append("pytest-xdist")
    if "pytest_uv" in missing:
        requirements += self_requirement(python_version)
    return requirements


def self_requirement(python_version: str) -> list[str]:
    """How to install the running pytest-uv into a worker venv.

    Returns ``[]`` if the worker's Python is outside pytest-uv's
    ``Requires-Python`` (workers then run without the plugin, so the
    ``python_version`` fixture is unavailable there).
    """
    try:
        dist = importlib.metadata.distribution("pytest-uv")
    except importlib.metadata.PackageNotFoundError:
        return []
    requires_python = dist.metadata.get("Requires-Python")
    if requires_python and not SpecifierSet(requires_python).contains(
        Version(python_version), prereleases=True
    ):
        return []
    direct_url = dist.read_text("direct_url.json")
    if direct_url:
        info = json.loads(direct_url)
        url = info.get("url", "")
        if info.get("dir_info", {}).get("editable") and url.startswith("file:"):
            return ["-e", url2pathname(urlparse(url).path)]
        if url:
            return [f"pytest-uv @ {url}"]
    return [f"pytest-uv=={dist.version}"]


def _run(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str] | None,
    log: Log | None,
    prefix: str,
) -> str:
    if log is None:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            _fail(cmd, result.returncode, result.stderr or result.stdout)
        return result.stdout

    tail: deque[str] = deque(maxlen=50)
    lines: list[str] = []
    with subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    ) as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)
            tail.append(line)
            log(prefix + line.rstrip("\n"))
    if proc.returncode != 0:
        _fail(cmd, proc.returncode, "".join(tail))
    return "".join(lines)


def _fail(cmd: list[str], returncode: int, output: str) -> None:
    shown = " ".join(c if len(c) < 200 else c[:40] + "..." for c in cmd)
    raise pytest.UsageError(
        f"pytest-uv: command failed with exit code {returncode}: {shown}\n"
        f"{output.rstrip()}"
    )
