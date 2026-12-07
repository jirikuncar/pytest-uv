"""Unit tests for pytest_uv.resolver."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from packaging.version import Version

from pytest_uv.resolver import (
    dep_requirement,
    parse_uv_python_list,
    resolve_deps,
    resolve_extras,
    resolve_versions,
)


class TestExplicitMode:
    @pytest.mark.parametrize(
        ("mode", "expected"),
        [
            ("3.12", ["3.12"]),
            ("3.11,3.12,3.13", ["3.11", "3.12", "3.13"]),
            ("3.13,3.11,3.12", ["3.11", "3.12", "3.13"]),
            (" 3.11 , 3.12 ,", ["3.11", "3.12"]),
            ("3.12,3.12,3.11", ["3.11", "3.12"]),
            ("3.10,3.9", ["3.9", "3.10"]),
            ("3.14t,3.14", ["3.14", "3.14t"]),
            ("3.15.0b4", ["3.15.0b4"]),
            ("pypy3.11", ["pypy3.11"]),
        ],
    )
    def test_parses(self, mode, expected):
        assert resolve_versions(mode, {}) == expected

    @pytest.mark.parametrize("mode", ["bogus", "../3.12", "3.12/x", "3 .12"])
    def test_rejects_malformed(self, mode):
        with pytest.raises(ValueError, match="invalid Python version"):
            resolve_versions(mode, {})


class TestDeclaredMode:
    def test_reads_and_sorts(self):
        pyproject = {"tool": {"pytest-uv": {"versions": ["3.13", "3.11", "3.12"]}}}
        assert resolve_versions("declared", pyproject) == ["3.11", "3.12", "3.13"]

    @pytest.mark.parametrize(
        "pyproject", [{}, {"tool": {}}, {"tool": {"pytest-uv": {}}}]
    )
    def test_missing_config_raises(self, pyproject):
        with pytest.raises(ValueError, match="requires.*versions"):
            resolve_versions("declared", pyproject)

    def test_non_string_entries_raise(self):
        pyproject = {"tool": {"pytest-uv": {"versions": [3.10, 3.11]}}}
        with pytest.raises(ValueError, match="must be a list of strings"):
            resolve_versions("declared", pyproject)

    def test_string_instead_of_list_raises(self):
        pyproject = {"tool": {"pytest-uv": {"versions": "3.12"}}}
        with pytest.raises(ValueError, match="must be a list"):
            resolve_versions("declared", pyproject)


class TestAutoMode:
    @patch("pytest_uv.resolver.get_installed_versions")
    def test_filters_by_specifier_and_dedupes(self, mock_installed):
        mock_installed.return_value = [
            Version(v) for v in ("3.10.5", "3.11.4", "3.12.6", "3.12.8", "3.14.0")
        ]
        pyproject = {"project": {"requires-python": ">=3.11,<3.14"}}
        assert resolve_versions("auto", pyproject) == ["3.11", "3.12"]

    @patch("pytest_uv.resolver.get_installed_versions")
    def test_no_match_returns_empty(self, mock_installed):
        mock_installed.return_value = [Version("3.10.5")]
        pyproject = {"project": {"requires-python": ">=3.12"}}
        assert resolve_versions("auto", pyproject) == []

    @patch("pytest_uv.resolver.get_installed_versions")
    def test_passes_uv_path(self, mock_installed):
        mock_installed.return_value = []
        resolve_versions("auto", {"project": {"requires-python": ">=3"}}, "/bin/uv")
        mock_installed.assert_called_once_with("/bin/uv")

    @pytest.mark.parametrize("pyproject", [{}, {"project": {}}])
    def test_missing_requires_python_raises(self, pyproject):
        with pytest.raises(ValueError, match="requires-python"):
            resolve_versions("auto", pyproject)


def _entry(version, implementation="cpython", variant="default"):
    return {
        "key": f"{implementation}-{version}-linux-x86_64-gnu",
        "version": version,
        "implementation": implementation,
        "variant": variant,
        "path": f"/py/{version}/bin/python",
    }


class TestParseUvPythonList:
    def test_keeps_final_cpython_default_builds(self):
        output = json.dumps(
            [
                _entry("3.13.2"),
                _entry("3.12.8"),
                _entry("3.14.0", variant="freethreaded"),
                _entry("3.13.2", variant="debug"),
                _entry("3.15.0b4"),
                _entry("3.16.0a1"),
                _entry("3.11.9", implementation="pypy"),
                _entry("3.11.9", implementation="graalpy"),
            ]
        )
        assert parse_uv_python_list(output) == [Version("3.13.2"), Version("3.12.8")]

    def test_empty_output(self):
        assert parse_uv_python_list("") == []
        assert parse_uv_python_list("[]") == []

    def test_skips_entries_with_bad_version(self):
        output = json.dumps([{"implementation": "cpython"}, _entry("garbage")])
        assert parse_uv_python_list(output) == []


_EXTRAS_PROJECT = {
    "project": {"optional-dependencies": {"postgres": [], "redis": [], "My_Extra": []}}
}


class TestResolveExtras:
    def test_none_is_single_empty_set(self):
        assert resolve_extras(None, {}) == [()]

    @pytest.mark.parametrize(
        ("mode", "expected"),
        [
            ("-", [()]),
            ("-,postgres", [(), ("postgres",)]),
            ("redis+postgres, postgres", [("postgres", "redis"), ("postgres",)]),
            ("postgres+redis,redis+postgres,", [("postgres", "redis")]),
            ("My_Extra", [("my-extra",)]),
        ],
    )
    def test_explicit(self, mode, expected):
        assert resolve_extras(mode, _EXTRAS_PROJECT) == expected

    def test_declared(self):
        pyproject = {
            **_EXTRAS_PROJECT,
            "tool": {"pytest-uv": {"extras": [[], ["redis", "postgres"]]}},
        }
        assert resolve_extras("declared", pyproject) == [(), ("postgres", "redis")]

    @pytest.mark.parametrize(
        ("mode", "pyproject", "message"),
        [
            ("declared", _EXTRAS_PROJECT, "requires \\[tool.pytest-uv\\].extras"),
            ("declared", {"tool": {"pytest-uv": {"extras": ["a"]}}}, "list of lists"),
            ("postgres+", _EXTRAS_PROJECT, "invalid extra ''"),
            ("post gres", _EXTRAS_PROJECT, "invalid extra"),
            (",", _EXTRAS_PROJECT, "no extras sets"),
            ("mysql", _EXTRAS_PROJECT, "unknown extras mysql;.*my-extra, postgres"),
            ("x", {"project": {}}, "unknown extras x;.*defines none"),
        ],
    )
    def test_invalid(self, mode, pyproject, message):
        with pytest.raises(ValueError, match=message):
            resolve_extras(mode, pyproject)

    @pytest.mark.parametrize(
        "pyproject", [{}, {"project": {"dynamic": ["optional-dependencies"]}}]
    )
    def test_unchecked_without_static_extras(self, pyproject):
        assert resolve_extras("anything", pyproject) == [("anything",)]


class TestResolveDeps:
    def test_none_is_single_empty_set(self):
        assert resolve_deps(None, {}) == [()]

    def test_product_of_packages(self):
        assert resolve_deps(["django=4.2,5.2", "Pydantic=2.5"], {}) == [
            (("django", "4.2"), ("pydantic", "2.5")),
            (("django", "5.2"), ("pydantic", "2.5")),
        ]

    def test_specifiers_and_duplicates(self):
        assert resolve_deps(["django=4.2, 4.2,~=5.0,<6"], {}) == [
            (("django", "4.2"),),
            (("django", "~=5.0"),),
            (("django", "<6"),),
        ]

    def test_comma_always_separates_cells(self):
        assert resolve_deps(["django=>=4.2,<5"], {}) == [
            (("django", ">=4.2"),),
            (("django", "<5"),),
        ]

    def test_declared(self):
        pyproject = {"tool": {"pytest-uv": {"deps": {"django": ["4.2", "5.2"]}}}}
        assert resolve_deps(["declared"], pyproject) == [
            (("django", "4.2"),),
            (("django", "5.2"),),
        ]

    @pytest.mark.parametrize(
        ("modes", "pyproject", "message"),
        [
            (["django"], {}, "expected 'declared' or a list"),
            (["declared"], {}, "requires \\[tool.pytest-uv.deps\\]"),
            (
                ["declared"],
                {"tool": {"pytest-uv": {"deps": {"django": "4.2"}}}},
                "must map package names",
            ),
            (["django=4.2", "Django=5"], {}, "django more than once"),
            (["django="], {}, "no versions for django"),
            (["dja ngo=4"], {}, "invalid package name"),
            (["django=not a version"], {}, "invalid version"),
            (["django=[x]"], {}, "invalid version"),
            (["django=4.2.*"], {}, "invalid version '4.2.\\*'"),
            (["django=4.2rc1"], {}, "invalid version"),
        ],
    )
    def test_errors(self, modes, pyproject, message):
        with pytest.raises(ValueError, match=message):
            resolve_deps(modes, pyproject)

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("4.2", "django==4.2.*"),
            ("4.2.1", "django==4.2.1.*"),
            ("~=5.0", "django~=5.0"),
            ("==4.2.*", "django==4.2.*"),
        ],
    )
    def test_requirement(self, value, expected):
        assert dep_requirement("django", value) == expected
