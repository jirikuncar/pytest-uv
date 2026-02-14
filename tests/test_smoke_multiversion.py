"""Smoke test: verify multi-version dispatch actually works end-to-end.

Run with:
    uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v
"""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.integration


def test_version_is_at_least_312():
    assert sys.version_info[:2] >= (3, 12)


def test_version_string_format():
    v = f"{sys.version_info.major}.{sys.version_info.minor}"
    assert v in ("3.12", "3.13", "3.14")


def test_stdlib_available():
    import json
    import pathlib

    assert json.dumps({"ok": True})
    assert pathlib.Path(".").exists()
