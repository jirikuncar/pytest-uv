"""Smoke test: runs on every worker under --python-versions.

timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration


def test_python_version_matches_interpreter(python_version):
    if python_version is None:
        pytest.skip("not running under --python-versions")
    assert python_version == f"{sys.version_info.major}.{sys.version_info.minor}"


def test_pytest_from_own_venv(python_version):
    if python_version is None:
        pytest.skip("not running under --python-versions")
    assert Path(pytest.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())


def test_plugin_importable():
    import pytest_uv

    assert pytest_uv.__version__
