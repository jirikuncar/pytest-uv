"""End-to-end tests: run pytest --python-versions on the sample project.

Each test copies tests/fixtures/sample_project to a temp dir and runs the
plugin from this repo's environment (``sys.executable -m pytest``), so real uv
venvs are created. Needs uv and at least two installed Pythons matching the
sample project's requires-python.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet

from pytest_uv.envs import STAMP_NAME
from pytest_uv.resolver import get_installed_versions

FIXTURE = Path(__file__).parent / "fixtures" / "sample_project"
COVERAGE_FIXTURE = Path(__file__).parent / "fixtures" / "coverage_project"
TIMEOUT = 240
SAMPLE_TESTS = 10


def _compatible_versions() -> list[str]:
    if not shutil.which("uv"):
        return []
    with (FIXTURE / "pyproject.toml").open("rb") as f:
        spec = SpecifierSet(tomllib.load(f)["project"]["requires-python"])
    try:
        installed = get_installed_versions(shutil.which("uv"))
    except (OSError, subprocess.CalledProcessError):
        return []
    minors = {(v.major, v.minor) for v in installed if v in spec}
    return [f"{major}.{minor}" for major, minor in sorted(minors)]


VERSIONS = _compatible_versions()[:2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        len(VERSIONS) < 2,
        reason="needs uv and two installed Pythons matching the sample project",
    ),
]


@pytest.fixture
def sample_project(tmp_path):
    dest = tmp_path / "sample_project"
    shutil.copytree(FIXTURE, dest)
    return dest


@pytest.fixture
def coverage_project(tmp_path):
    if not {"3.12", "3.13"} <= set(_compatible_versions()):
        pytest.skip("needs Python 3.12 and 3.13")
    dest = tmp_path / "coverage_project"
    shutil.copytree(COVERAGE_FIXTURE, dest)
    return dest


def run_pytest(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
    )


def assert_ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def passed(result: subprocess.CompletedProcess[str]) -> int:
    match = re.search(r"(\d+) passed", result.stdout)
    return int(match.group(1)) if match else 0


def stamp(project: Path, version: str) -> dict:
    return json.loads(
        (project / ".pytest-uv" / f"py{version}" / STAMP_NAME).read_text()
    )


def test_every_test_runs_on_every_version(sample_project):
    versions = ",".join(VERSIONS)
    result = run_pytest(sample_project, f"--python-versions={versions}", "-rA")
    assert_ok(result)
    assert passed(result) == SAMPLE_TESTS * len(VERSIONS)
    header = ", ".join(rf"{re.escape(v)} \({re.escape(v)}\.\d+\)" for v in VERSIONS)
    assert re.search(rf"^pytest-uv: {header}$", result.stdout, re.M), result.stdout


def test_workers_use_own_sys_path(sample_project):
    """Isolation regression: xdist used to ship the controller's sys.path."""
    result = run_pytest(
        sample_project,
        f"--python-versions={','.join(VERSIONS)}",
        "tests/test_versions.py",
    )
    assert_ok(result)
    for v in VERSIONS:
        sys_path = stamp(sample_project, v)["sys_path"]
        assert str(sample_project / "src") in sys_path
        assert not any(p.startswith(sys.prefix) for p in sys_path)


@pytest.mark.parametrize(
    "args", [["--dist", "load"], ["--tx", "popen"], ["-n", "2", "--tx", "popen"]]
)
def test_rejects_conflicting_distribution(sample_project, args):
    result = run_pytest(sample_project, f"--python-versions={VERSIONS[0]}", *args)
    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert "cannot be combined with --python-versions" in result.stderr
    assert not (sample_project / ".pytest-uv").exists()


def test_env_cache_and_stale_rebuild(sample_project):
    version = VERSIONS[0]
    assert_ok(run_pytest(sample_project, f"--python-versions={version}"))
    first = stamp(sample_project, version)
    stamp_file = sample_project / ".pytest-uv" / f"py{version}" / STAMP_NAME
    mtime = stamp_file.stat().st_mtime_ns

    assert_ok(run_pytest(sample_project, f"--python-versions={version}"))
    assert stamp_file.stat().st_mtime_ns == mtime

    pyproject = sample_project / "pyproject.toml"
    pyproject.write_text(pyproject.read_text() + "\n# changed\n")
    assert_ok(run_pytest(sample_project, f"--python-versions={version}"))
    assert stamp(sample_project, version)["fingerprint"] != first["fingerprint"]


def test_rebuilds_legacy_venv_dir(sample_project):
    """A pre-existing venv dir without a valid stamp is recreated with --clear."""
    version = VERSIONS[0]
    env_dir = sample_project / ".pytest-uv" / f"py{version}"
    env_dir.mkdir(parents=True)
    (env_dir / ".multipy-stamp").write_text("0123456789abcdef")
    (env_dir / "leftover.txt").write_text("x")
    assert_ok(run_pytest(sample_project, f"--python-versions={version}"))
    assert not (env_dir / "leftover.txt").exists()


def test_run_from_subdirectory(sample_project):
    result = run_pytest(sample_project / "tests", "--python-versions=auto", "-v")
    assert_ok(result)
    assert (sample_project / ".pytest-uv").is_dir()
    assert not (sample_project / "tests" / ".pytest-uv").exists()
    assert "[py" in result.stderr  # -v streams uv output


def test_uv_lock_uses_sync(sample_project):
    lock = subprocess.run(
        [shutil.which("uv"), "lock"],
        cwd=sample_project,
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
    )
    assert lock.returncode == 0, lock.stderr
    result = run_pytest(sample_project, f"--python-versions={','.join(VERSIONS)}")
    assert_ok(result)
    assert not (sample_project / ".venv").exists()


@pytest.mark.parametrize("locked", [False, True], ids=["pip", "sync"])
def test_extras_matrix(sample_project, locked):
    pyproject = sample_project / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace(
            'requires-python = ">=3.11"\n',
            'requires-python = ">=3.11"\noptional-dependencies = {cli = ["six"]}\n',
        )
    )
    (sample_project / "tests" / "test_extras.py").write_text(
        "import importlib.util\n\n\n"
        "def test_extra_installed(python_extras):\n"
        '    has_six = importlib.util.find_spec("six") is not None\n'
        '    assert has_six == ("cli" in python_extras)\n'
    )
    if locked:
        lock = subprocess.run(
            [shutil.which("uv"), "lock"],
            cwd=sample_project,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
        assert lock.returncode == 0, lock.stderr
    version = VERSIONS[0]
    result = run_pytest(
        sample_project,
        f"--python-versions={version}",
        "--extras=-,cli",
        "tests/test_extras.py",
    )
    assert_ok(result)
    assert passed(result) == 2
    assert re.search(rf"^pytest-uv: {version} .*, {version}\+cli ", result.stdout, re.M)
    assert (sample_project / ".pytest-uv" / f"py{version}+cli").is_dir()


def test_extra_workers_split_each_version(sample_project):
    result = run_pytest(
        sample_project, f"--python-versions={','.join(VERSIONS)}", "-n", "4"
    )
    assert_ok(result)
    assert passed(result) == SAMPLE_TESTS * len(VERSIONS)
    assert "(4 workers)" in result.stdout


def test_freed_worker_moves_to_the_version_with_tests_left(sample_project):
    """The light version collects nothing, and last, which must not fail the run."""
    light, heavy = VERSIONS[:2]
    (sample_project / "tests" / "test_unbalanced.py").write_text(
        "import sys, time\n"
        "import pytest\n"
        f"heavy = '{heavy}' == '%d.%d' % sys.version_info[:2]\n"
        "if not heavy:\n"
        "    time.sleep(1)\n"
        "    pytest.skip('light', allow_module_level=True)\n"
        "@pytest.mark.parametrize('i', range(60))\n"
        "def test_heavy(i):\n"
        "    time.sleep(0.1)\n"
    )
    result = run_pytest(
        sample_project,
        f"--python-versions={light},{heavy}",
        "-n2",
        "-v",
        "tests/test_unbalanced.py",
    )
    assert_ok(result)
    assert passed(result) == 60
    ran_on = set(re.findall(r"^\[(gw\d+)\] .*PASSED", result.stdout, re.M))
    assert ran_on == {"gw1", "gw2"}


@pytest.mark.parametrize("locked", [False, True], ids=["pip", "sync"])
def test_deps_matrix(sample_project, locked):
    (sample_project / "tests" / "test_deps.py").write_text(
        "from importlib.metadata import version\n\n\n"
        "def test_pinned(python_deps):\n"
        '    assert version("six").startswith(python_deps["six"])\n'
    )
    if locked:
        lock = subprocess.run(
            [shutil.which("uv"), "lock"],
            cwd=sample_project,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
        assert lock.returncode == 0, lock.stderr
    version = VERSIONS[0]
    result = run_pytest(
        sample_project,
        f"--python-versions={version}",
        "--deps=six=1.16,1.17",
        "tests/test_deps.py",
    )
    assert_ok(result)
    assert passed(result) == 2
    assert f"{version}~six-1.16" in result.stdout
    assert (sample_project / ".pytest-uv" / f"py{version}~six-1.17").is_dir()


def test_concurrent_runs_share_venvs(sample_project):
    versions = f"--python-versions={','.join(VERSIONS)}"
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: run_pytest(sample_project, versions), range(2))
        )
    for result in results:
        assert_ok(result)


def total_coverage(result: subprocess.CompletedProcess[str]) -> str:
    match = re.search(r"^TOTAL .* (\d+%)$", result.stdout, re.M)
    assert match, result.stdout
    return match.group(1)


def test_coverage_combines_versions(coverage_project):
    """Each version covers its own branch; the combined report has no misses."""
    result = run_pytest(
        coverage_project, "--python-versions=3.12,3.13", "--cov", "--cov-fail-under=100"
    )
    assert_ok(result)
    assert total_coverage(result) == "100%"


def test_coverage_survives_a_late_worker(coverage_project):
    """A worker that starts after another finished must not erase its data."""
    (coverage_project / "tests" / "test_heavy.py").write_text(
        "import sys, time\n"
        "import pytest\n"
        "@pytest.mark.parametrize('i', range(60 * (sys.version_info >= (3, 13))))\n"
        "def test_heavy(i):\n"
        "    time.sleep(0.1)\n"
    )
    result = run_pytest(
        coverage_project, "--python-versions=3.12,3.13", "-n2", "-v", "--cov"
    )
    assert_ok(result)
    assert "[gw2]" in result.stdout
    assert total_coverage(result) == "100%"


def test_coverage_single_version_misses_other_branch(coverage_project):
    result = run_pytest(coverage_project, "--python-versions=3.13", "--cov")
    assert_ok(result)
    assert total_coverage(result) != "100%"
