"""Integration tests: require uv and multiple Python versions installed."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "sample_project"


def _has_uv() -> bool:
    return shutil.which("uv") is not None


def _installed_versions() -> list[str]:
    """Get minor versions available from uv."""
    if not _has_uv():
        return []
    try:
        result = subprocess.run(
            ["uv", "python", "list", "--only-installed"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []

    from pytest_uv.resolver import parse_uv_python_list

    versions = parse_uv_python_list(result.stdout)
    return sorted(
        {f"{v.major}.{v.minor}" for v in versions},
        key=lambda v: tuple(int(x) for x in v.split(".")),
    )


def _at_least_two_versions() -> bool:
    return len(_installed_versions()) >= 2


pytestmark = pytest.mark.integration


@pytest.fixture
def sample_project(tmp_path):
    """Copy the sample project to a temp dir and return its path."""
    dest = tmp_path / "sample_project"
    shutil.copytree(FIXTURES, dest)
    return dest


@pytest.mark.skipif(not _has_uv(), reason="uv not installed")
@pytest.mark.skipif(
    not _at_least_two_versions(), reason="Need at least 2 Python versions"
)
class TestEndToEnd:
    def test_e2e_explicit(self, sample_project):
        versions = _installed_versions()[:2]
        version_str = ",".join(versions)

        result = subprocess.run(
            [
                "uv",
                "run",
                "--isolated",
                "pytest",
                "--python-versions",
                version_str,
                "-v",
            ],
            cwd=sample_project,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, (
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )

    def test_each_worker_correct_python(self, sample_project):
        versions = _installed_versions()[:2]
        version_str = ",".join(versions)

        result = subprocess.run(
            [
                "uv",
                "run",
                "--isolated",
                "pytest",
                "--python-versions",
                version_str,
                "--dist",
                "each",
                "-v",
            ],
            cwd=sample_project,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, (
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        # Each version should appear in output
        for v in versions:
            assert f"py{v}" in result.stdout or v in result.stdout

    def test_env_caching(self, sample_project):
        versions = _installed_versions()[:1]
        version_str = ",".join(versions)

        # First run - creates envs
        result1 = subprocess.run(
            [
                "uv",
                "run",
                "--isolated",
                "pytest",
                "--python-versions",
                version_str,
                "-v",
            ],
            cwd=sample_project,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result1.returncode == 0

        # Second run - should reuse cached envs (faster)
        result2 = subprocess.run(
            [
                "uv",
                "run",
                "--isolated",
                "pytest",
                "--python-versions",
                version_str,
                "-v",
            ],
            cwd=sample_project,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result2.returncode == 0
