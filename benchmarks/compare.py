"""Time pytest-uv against tox, tox-uv and nox on a generated project.

    uv run python benchmarks/compare.py [REPS] [CASE ...]

Needs uv and network access. Each case runs cold (its environments deleted) and warm
(environments reused, nox with ``-r``); the median of REPS runs is printed. uv's cache
is filled by the first case, so use REPS of 3 or more.
"""

from __future__ import annotations

import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PYTHONS = ["3.11", "3.12", "3.13"]
PYTEST = ["tests", "-q", "-p", "no:cacheprovider"]

PYPROJECT = """\
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "benchlib"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["pydantic>=2", "httpx", "rich"]

[dependency-groups]
dev = ["pytest>=8", "pytest-xdist>=3.6", "hypothesis"]

[tool.uv]
default-groups = ["dev"]

[tool.hatch.build.targets.wheel]
packages = ["src/benchlib"]

[tool.hatch.build.targets.sdist]
only-include = ["src", "pyproject.toml"]
"""

TOX_INI = """\
[tox]
envlist = py311,py312,py313
[testenv]
dependency_groups = dev
commands = pytest -q -p no:cacheprovider tests {posargs}
"""

NOXFILE = """\
import nox

@nox.session(python=%r)
def tests(session):
    session.install("-e", ".", "pytest>=8", "pytest-xdist>=3.6", "hypothesis")
    session.run("pytest", "-q", "-p", "no:cacheprovider", "tests")
"""

TESTS = {
    "test_many.py": """\
import pytest
from benchlib import add

@pytest.mark.parametrize("i", range(400))
def test_add(i):
    assert add(i, 1) == i + 1
""",
    "test_sleep.py": """\
import time
import pytest

@pytest.mark.parametrize("i", range(8))
def test_sleep(i):
    time.sleep(0.25)
""",
    "test_cpu.py": """\
import time
import pytest

@pytest.mark.parametrize("i", range(200))
def test_cpu(i):
    end = time.perf_counter() + 0.02
    while time.perf_counter() < end:
        pass
""",
}


def sh(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(
        cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=600
    )
    if result.returncode:
        sys.exit(f"{' '.join(map(str, cmd))} failed:\n{result.stdout}{result.stderr}")


def make_project(root: Path) -> None:
    (root / "src/benchlib").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/benchlib/__init__.py").write_text("def add(a, b):\n    return a + b\n")
    (root / "pyproject.toml").write_text(PYPROJECT)
    (root / "tox.ini").write_text(TOX_INI)
    (root / "noxfile.py").write_text(NOXFILE % PYTHONS)
    for name, source in TESTS.items():
        (root / "tests" / name).write_text(source)
    sh(["uv", "lock"], root)


def make_controller(path: Path) -> str:
    """A venv with pytest-uv installed from a wheel, as users have it."""
    wheels = path / "dist"
    sh(["uv", "build", "--wheel", "-o", str(wheels)], REPO)
    sh(["uv", "venv", "--python", PYTHONS[-1], str(path / "ctl")], REPO)
    sh(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(path / "ctl/bin/python"),
            *wheels.glob("*.whl"),
        ],
        REPO,
    )
    return str(path / "ctl/bin/pytest")


def cases(pytest: str) -> dict[str, tuple[list[str] | None, str]]:
    versions = ",".join(PYTHONS)
    uv_pytest = [pytest, *PYTEST, "--python-versions", versions]
    tox = ["uvx", "--from", "tox", "tox"]
    tox_uv = ["uvx", "--from", "tox", "--with", "tox-uv", "tox"]
    nox = ["uvx", "nox"]
    return {
        "uv loop": (None, ""),
        "tox": (tox, ".tox"),
        "tox -p": ([*tox, "-p"], ".tox"),
        "tox-uv -p": ([*tox_uv, "-p"], ".tox"),
        "tox-uv -p -- -n auto": ([*tox_uv, "-p", "--", "-n", "auto"], ".tox"),
        "nox": (nox, ".nox"),
        "nox -db uv": ([*nox, "-db", "uv"], ".nox"),
        "pytest-uv": (uv_pytest, ".pytest-uv"),
        "pytest-uv -n 6": ([*uv_pytest, "-n", "6"], ".pytest-uv"),
    }


def serial_loop(project: Path, tmp: Path) -> None:
    for version in PYTHONS:
        venv = tmp / f"serial-{version}"
        sh(["uv", "venv", "--clear", "--python", version, str(venv)], project)
        sh(
            ["uv", "sync", "--frozen", "--python", version],
            project,
            {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)},
        )
        sh([str(venv / "bin/python"), "-m", "pytest", *PYTEST], project)


def timed(
    project: Path, tmp: Path, cmd: list[str] | None, envdir: str, warm: bool, reps: int
) -> float:
    times = []
    for _ in range(reps):
        if envdir:
            shutil.rmtree(project / envdir, ignore_errors=True)
        if warm:
            sh(cmd, project)
        start = time.perf_counter()
        if cmd is None:
            serial_loop(project, tmp)
        else:
            sh(cmd + (["-r"] if warm and cmd[1:2] == ["nox"] else []), project)
        times.append(time.perf_counter() - start)
    return statistics.median(times)


def main() -> None:
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    selected = sys.argv[2:]
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        project = tmp / "project"
        make_project(project)
        everything = cases(make_controller(tmp))
        if unknown := set(selected) - set(everything):
            sys.exit(f"unknown cases {sorted(unknown)}; choose from {list(everything)}")
        print(f"{os.cpu_count()} cores, Pythons {', '.join(PYTHONS)}, median of {reps}")
        print(f"{'case':24}{'cold':>8}{'warm':>8}")
        for name, (cmd, envdir) in everything.items():
            if selected and name not in selected:
                continue
            cold = timed(project, tmp, cmd, envdir, False, reps)
            warm = (
                ""
                if cmd is None
                else f"{timed(project, tmp, cmd, envdir, True, reps):.2f}"
            )
            print(f"{name:24}{cold:8.2f}{warm:>8}", flush=True)


if __name__ == "__main__":
    main()
