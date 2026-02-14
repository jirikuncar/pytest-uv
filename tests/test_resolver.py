"""Unit tests for pytest_uv.resolver."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from packaging.version import Version

from pytest_uv.resolver import parse_uv_python_list, resolve_versions


class TestExplicitMode:
    def test_comma_separated(self):
        result = resolve_versions("3.11,3.12", {})
        assert result == ["3.11", "3.12"]

    def test_comma_separated_three(self):
        result = resolve_versions("3.11,3.12,3.13", {})
        assert result == ["3.11", "3.12", "3.13"]

    def test_single_version(self):
        result = resolve_versions("3.12", {})
        assert result == ["3.12"]

    def test_sorted_output(self):
        result = resolve_versions("3.13,3.11,3.12", {})
        assert result == ["3.11", "3.12", "3.13"]

    def test_strips_whitespace(self):
        result = resolve_versions(" 3.11 , 3.12 ", {})
        assert result == ["3.11", "3.12"]

    def test_deduplicates(self):
        result = resolve_versions("3.12,3.12,3.11", {})
        assert result == ["3.11", "3.12"]


class TestDeclaredMode:
    def test_reads_from_pyproject(self):
        pyproject = {"tool": {"pytest-uv": {"versions": ["3.11", "3.12", "3.13"]}}}
        result = resolve_versions("declared", pyproject)
        assert result == ["3.11", "3.12", "3.13"]

    def test_sorts_versions(self):
        pyproject = {"tool": {"pytest-uv": {"versions": ["3.13", "3.11"]}}}
        result = resolve_versions("declared", pyproject)
        assert result == ["3.11", "3.13"]

    def test_missing_config_raises(self):
        with pytest.raises(ValueError, match="requires.*versions"):
            resolve_versions("declared", {})

    def test_missing_tool_section_raises(self):
        with pytest.raises(ValueError, match="requires.*versions"):
            resolve_versions("declared", {"tool": {}})


class TestAutoMode:
    @patch("pytest_uv.resolver.get_installed_versions")
    def test_filters_by_specifier(self, mock_installed):
        mock_installed.return_value = [
            Version("3.10.5"),
            Version("3.11.4"),
            Version("3.12.8"),
            Version("3.13.2"),
            Version("3.14.0"),
        ]
        pyproject = {"project": {"requires-python": ">=3.11,<3.14"}}
        result = resolve_versions("auto", pyproject)
        assert result == ["3.11", "3.12", "3.13"]

    @patch("pytest_uv.resolver.get_installed_versions")
    def test_deduplicates_patches(self, mock_installed):
        mock_installed.return_value = [
            Version("3.12.6"),
            Version("3.12.8"),
            Version("3.13.1"),
        ]
        pyproject = {"project": {"requires-python": ">=3.12"}}
        result = resolve_versions("auto", pyproject)
        assert result == ["3.12", "3.13"]

    @patch("pytest_uv.resolver.get_installed_versions")
    def test_no_match_returns_empty(self, mock_installed):
        mock_installed.return_value = [Version("3.10.5")]
        pyproject = {"project": {"requires-python": ">=3.12"}}
        result = resolve_versions("auto", pyproject)
        assert result == []

    def test_missing_requires_python_raises(self):
        with pytest.raises(ValueError, match="requires-python"):
            resolve_versions("auto", {})

    def test_missing_project_section_raises(self):
        with pytest.raises(ValueError, match="requires-python"):
            resolve_versions("auto", {"project": {}})


class TestUnknownMode:
    def test_raises(self):
        with pytest.raises(ValueError, match="Unknown.*bogus"):
            resolve_versions("bogus", {})


class TestParseUvPythonList:
    def test_standard_output(self):
        output = """\
cpython-3.12.8-linux-x86_64-gnu    /home/user/.local/share/uv/python/cpython-3.12.8-linux-x86_64-gnu/bin/python3
cpython-3.13.2-linux-x86_64-gnu    /home/user/.local/share/uv/python/cpython-3.13.2-linux-x86_64-gnu/bin/python3
"""
        result = parse_uv_python_list(output)
        assert result == [Version("3.12.8"), Version("3.13.2")]

    def test_macos_format(self):
        output = """\
cpython-3.12.8-macos-aarch64-none    /Users/user/Library/Application Support/uv/python/cpython-3.12.8-macos-aarch64-none/bin/python3
"""
        result = parse_uv_python_list(output)
        assert result == [Version("3.12.8")]

    def test_empty_output(self):
        assert parse_uv_python_list("") == []
        assert parse_uv_python_list("   \n  \n") == []

    def test_ignores_non_matching_lines(self):
        output = """\
some-header-line
cpython-3.12.8-linux-x86_64-gnu    /path/to/python
not-a-version    /some/path
"""
        result = parse_uv_python_list(output)
        assert result == [Version("3.12.8")]
