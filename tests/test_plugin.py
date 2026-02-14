"""Unit tests for pytest_uv.plugin."""

from __future__ import annotations

import warnings
from unittest.mock import MagicMock, patch

import pytest

from pytest_uv.plugin import (
    _build_tx_specs,
    pytest_addoption,
    pytest_configure,
    pytest_configure_node,
)


class TestAddOption:
    def test_registers_option(self):
        parser = MagicMock()
        group = MagicMock()
        parser.getgroup.return_value = group

        pytest_addoption(parser)

        parser.getgroup.assert_called_once_with("uv", "Multi-version testing with uv")
        group.addoption.assert_called_once()
        args, kwargs = group.addoption.call_args
        assert args[0] == "--python-versions"
        assert kwargs["dest"] == "python_versions"


def _make_controller_config(**overrides):
    """Create a mock config that looks like a controller (no workerinput)."""
    config = MagicMock()
    # MagicMock auto-creates any attribute, so hasattr(config, "workerinput")
    # is always True.  Delete it so the worker guard doesn't trigger.
    del config.workerinput
    for k, v in overrides.items():
        setattr(config, k, v)
    return config


class TestPytestConfigure:
    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_noop_without_flag(self, mock_load, mock_resolve, mock_prepare):
        config = _make_controller_config()
        config.getoption.return_value = None

        pytest_configure(config)

        mock_load.assert_not_called()
        mock_resolve.assert_not_called()
        mock_prepare.assert_not_called()

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_noop_on_worker(self, mock_load, mock_resolve, mock_prepare):
        config = MagicMock()  # MagicMock has workerinput → looks like a worker
        config.getoption.return_value = "3.12"

        pytest_configure(config)

        mock_load.assert_not_called()
        mock_resolve.assert_not_called()
        mock_prepare.assert_not_called()

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_defaults_dist_each(self, mock_load, mock_resolve, mock_prepare):
        mock_load.return_value = {}
        mock_resolve.return_value = ["3.12"]
        mock_prepare.return_value = ["/path/to/py3.12"]

        config = _make_controller_config()
        config.getoption.return_value = "3.12"
        config.option.dist = "no"
        config.option.numprocesses = None

        pytest_configure(config)

        assert config.option.dist == "each"

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_respects_explicit_dist(self, mock_load, mock_resolve, mock_prepare):
        mock_load.return_value = {}
        mock_resolve.return_value = ["3.12"]
        mock_prepare.return_value = ["/path/to/py3.12"]

        config = _make_controller_config()
        config.getoption.return_value = "3.12"
        config.option.dist = "load"
        config.option.numprocesses = None

        pytest_configure(config)

        assert config.option.dist == "load"

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_tx_specs_generated(self, mock_load, mock_resolve, mock_prepare):
        mock_load.return_value = {}
        mock_resolve.return_value = ["3.11", "3.12", "3.13"]
        mock_prepare.return_value = [
            "/venvs/py3.11/bin/python",
            "/venvs/py3.12/bin/python",
            "/venvs/py3.13/bin/python",
        ]

        config = _make_controller_config()
        config.getoption.return_value = "3.11,3.12,3.13"
        config.option.dist = "no"
        config.option.numprocesses = None

        pytest_configure(config)

        assert config.option.tx == [
            "popen//python=/venvs/py3.11/bin/python",
            "popen//python=/venvs/py3.12/bin/python",
            "popen//python=/venvs/py3.13/bin/python",
        ]

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_raises_on_no_versions(self, mock_load, mock_resolve, mock_prepare):
        mock_load.return_value = {}
        mock_resolve.return_value = []

        config = _make_controller_config()
        config.getoption.return_value = "auto"

        with pytest.raises(pytest.UsageError, match="No matching Python versions"):
            pytest_configure(config)

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_stores_version_mapping(self, mock_load, mock_resolve, mock_prepare):
        mock_load.return_value = {}
        mock_resolve.return_value = ["3.12", "3.13"]
        mock_prepare.return_value = [
            "/venvs/py3.12/bin/python",
            "/venvs/py3.13/bin/python",
        ]

        config = _make_controller_config()
        config.getoption.return_value = "3.12,3.13"
        config.option.dist = "no"
        config.option.numprocesses = None

        pytest_configure(config)

        assert config._multipy_versions == {
            "/venvs/py3.12/bin/python": "3.12",
            "/venvs/py3.13/bin/python": "3.13",
        }

    @patch("pytest_uv.plugin.prepare_envs")
    @patch("pytest_uv.plugin.resolve_versions")
    @patch("pytest_uv.plugin._load_pyproject")
    def test_numprocesses_set_to_zero(self, mock_load, mock_resolve, mock_prepare):
        mock_load.return_value = {}
        mock_resolve.return_value = ["3.12"]
        mock_prepare.return_value = ["/path/to/py3.12"]

        config = _make_controller_config()
        config.getoption.return_value = "3.12"
        config.option.dist = "no"
        config.option.numprocesses = None

        pytest_configure(config)

        assert config.option.numprocesses == 0


class TestBuildTxSpecs:
    def test_no_n_flag_one_per_version(self):
        config = MagicMock()
        config.option.numprocesses = None

        paths = ["/py3.11/bin/python", "/py3.12/bin/python"]
        versions = ["3.11", "3.12"]
        result = _build_tx_specs(config, paths, versions)

        assert result == [
            "popen//python=/py3.11/bin/python",
            "popen//python=/py3.12/bin/python",
        ]

    @patch("os.cpu_count", return_value=8)
    def test_n_auto_uses_max_of_cpu_and_versions(self, mock_cpu):
        config = MagicMock()
        config.option.numprocesses = "auto"

        paths = ["/py3.11/bin/python", "/py3.12/bin/python"]
        versions = ["3.11", "3.12"]
        result = _build_tx_specs(config, paths, versions)

        # 8 CPUs > 2 versions, so 8 workers, round-robin
        assert len(result) == 8
        assert config.option.numprocesses == 8

    @patch("os.cpu_count", return_value=2)
    def test_n_auto_at_least_num_versions(self, mock_cpu):
        config = MagicMock()
        config.option.numprocesses = "auto"

        paths = ["/py3.11/bin/python", "/py3.12/bin/python", "/py3.13/bin/python"]
        versions = ["3.11", "3.12", "3.13"]
        result = _build_tx_specs(config, paths, versions)

        # 2 CPUs < 3 versions, so 3 workers (one per version)
        assert len(result) == 3
        assert config.option.numprocesses == 3

    def test_n_greater_than_versions_round_robin(self):
        config = MagicMock()
        config.option.numprocesses = 6

        paths = ["/py3.11/bin/python", "/py3.12/bin/python"]
        versions = ["3.11", "3.12"]
        result = _build_tx_specs(config, paths, versions)

        assert len(result) == 6
        # Round-robin: 3.11, 3.12, 3.11, 3.12, 3.11, 3.12
        assert result == [
            "popen//python=/py3.11/bin/python",
            "popen//python=/py3.12/bin/python",
            "popen//python=/py3.11/bin/python",
            "popen//python=/py3.12/bin/python",
            "popen//python=/py3.11/bin/python",
            "popen//python=/py3.12/bin/python",
        ]
        assert config.option.numprocesses == 6

    def test_n_less_than_versions_warns(self):
        config = MagicMock()
        config.option.numprocesses = 2

        paths = ["/py3.11/bin/python", "/py3.12/bin/python", "/py3.13/bin/python"]
        versions = ["3.11", "3.12", "3.13"]

        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = _build_tx_specs(config, paths, versions)

        # Should warn
        assert len(w) == 1
        assert "less than the number of Python versions" in str(w[0].message)

        # Still creates one per version (upgraded to 3)
        assert len(result) == 3
        assert config.option.numprocesses == 3

    def test_n_equal_to_versions(self):
        config = MagicMock()
        config.option.numprocesses = 3

        paths = ["/py3.11/bin/python", "/py3.12/bin/python", "/py3.13/bin/python"]
        versions = ["3.11", "3.12", "3.13"]
        result = _build_tx_specs(config, paths, versions)

        assert len(result) == 3
        assert result == [
            "popen//python=/py3.11/bin/python",
            "popen//python=/py3.12/bin/python",
            "popen//python=/py3.13/bin/python",
        ]


class TestConfigureNode:
    def test_injects_version(self):
        node = MagicMock()
        node.config._multipy_versions = {
            "/venvs/py3.12/bin/python": "3.12",
        }
        node.gateway.spec.python = "/venvs/py3.12/bin/python"
        node.workerinput = {}

        pytest_configure_node(node)

        assert node.workerinput["python_version"] == "3.12"

    def test_unknown_path_sets_unknown(self):
        node = MagicMock()
        node.config._multipy_versions = {
            "/venvs/py3.12/bin/python": "3.12",
        }
        node.gateway.spec.python = "/some/other/python"
        node.workerinput = {}

        pytest_configure_node(node)

        assert node.workerinput["python_version"] == "unknown"

    def test_noop_without_multipy(self):
        node = MagicMock(spec=["config", "gateway", "workerinput"])
        node.config = MagicMock(spec=[])  # No _multipy_versions attribute
        node.workerinput = {}

        # Should not raise
        pytest_configure_node(node)
        assert "python_version" not in node.workerinput
