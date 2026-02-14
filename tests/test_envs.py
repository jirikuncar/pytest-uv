"""Unit tests for pytest_uv.envs."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import call, patch

import pytest

from pytest_uv.envs import compute_fingerprint, prepare_envs, python_bin_path


class TestPythonBinPath:
    def test_unix_path(self):
        with patch.object(sys, "platform", "linux"):
            result = python_bin_path(Path("/env"))
            assert result == Path("/env/bin/python")

    def test_windows_path(self):
        with patch.object(sys, "platform", "win32"):
            result = python_bin_path(Path("/env"))
            assert result == Path("/env/Scripts/python.exe")


class TestComputeFingerprint:
    def test_changes_with_pyproject(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'foo'")
        fp1 = compute_fingerprint()

        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'bar'")
        fp2 = compute_fingerprint()

        assert fp1 != fp2

    def test_changes_with_lockfile(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'foo'")
        fp1 = compute_fingerprint()

        (tmp_path / "uv.lock").write_text("lockfile-contents")
        fp2 = compute_fingerprint()

        assert fp1 != fp2

    def test_stable_when_unchanged(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'foo'")
        assert compute_fingerprint() == compute_fingerprint()

    def test_returns_16_char_hex(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("x")
        fp = compute_fingerprint()
        assert len(fp) == 16
        assert all(c in "0123456789abcdef" for c in fp)


class TestPrepareEnvs:
    @patch("pytest_uv.envs.subprocess.run")
    def test_creates_venv_and_installs(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")

        venv_dir = str(tmp_path / ".pytest-uv")
        result = prepare_envs(["3.12"], venv_dir, {})

        calls = mock_run.call_args_list
        # 1) uv python install
        assert calls[0][0][0] == ["uv", "python", "install", "3.12"]
        # 2) uv venv --python <ver> <path>
        assert calls[1][0][0][:3] == ["uv", "venv", "--python"]
        assert "3.12" in calls[1][0][0]
        # 3) uv pip install --python <bin> (project deps)
        pip_call = calls[2][0][0]
        assert pip_call[:3] == ["uv", "pip", "install"]
        assert "--python" in pip_call
        # 4) uv pip install --python <bin> pytest pytest-xdist
        assert "pytest" in calls[3][0][0]
        assert "pytest-xdist" in calls[3][0][0]
        assert "--python" in calls[3][0][0]

        assert len(result) == 1
        assert "py3.12" in result[0]

    @patch("pytest_uv.envs.subprocess.run")
    def test_uses_pip_install_without_lockfile(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")
        # No uv.lock

        venv_dir = str(tmp_path / ".pytest-uv")
        pyproject = {"tool": {"pytest-uv": {"install-args": ["-e", ".[dev]"]}}}
        result = prepare_envs(["3.12"], venv_dir, pyproject)

        calls = mock_run.call_args_list
        # First call: uv python install
        assert calls[0][0][0] == ["uv", "python", "install", "3.12"]
        # Second call: uv venv
        assert calls[1][0][0][:3] == ["uv", "venv", "--python"]
        # Third call: uv pip install with custom args
        pip_call = calls[2][0][0]
        assert pip_call[:3] == ["uv", "pip", "install"]
        assert "-e" in pip_call
        assert ".[dev]" in pip_call
        # Fourth call: uv pip install pytest pytest-xdist
        assert "pytest" in calls[3][0][0]

    @patch("pytest_uv.envs.subprocess.run")
    def test_default_install_args_without_config(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")
        # No uv.lock

        venv_dir = str(tmp_path / ".pytest-uv")
        result = prepare_envs(["3.12"], venv_dir, {})

        calls = mock_run.call_args_list
        # [0] = uv python install, [1] = uv venv, [2] = uv pip install
        pip_call = calls[2][0][0]
        assert "-e" in pip_call
        assert ".[test]" in pip_call

    @patch("pytest_uv.envs.subprocess.run")
    def test_skips_when_stamp_fresh(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")

        venv_dir = str(tmp_path / ".pytest-uv")
        env_path = Path(venv_dir) / "py3.12"
        env_path.mkdir(parents=True)

        # Create a fake python binary
        bin_path = python_bin_path(env_path)
        bin_path.parent.mkdir(parents=True, exist_ok=True)
        bin_path.touch()

        # Write a matching stamp
        stamp = env_path / ".multipy-stamp"
        stamp.write_text(compute_fingerprint())

        result = prepare_envs(["3.12"], venv_dir, {})

        # No subprocess calls should be made
        mock_run.assert_not_called()
        assert len(result) == 1

    @patch("pytest_uv.envs.subprocess.run")
    def test_resyncs_when_pyproject_changes(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")

        venv_dir = str(tmp_path / ".pytest-uv")
        env_path = Path(venv_dir) / "py3.12"
        env_path.mkdir(parents=True)

        bin_path = python_bin_path(env_path)
        bin_path.parent.mkdir(parents=True, exist_ok=True)
        bin_path.touch()

        # Write a stale stamp
        stamp = env_path / ".multipy-stamp"
        stamp.write_text("stale-fingerprint")

        result = prepare_envs(["3.12"], venv_dir, {})

        # Should have called subprocess to recreate
        assert mock_run.call_count >= 2

    @patch("pytest_uv.envs.subprocess.run")
    def test_returns_correct_paths(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")

        venv_dir = str(tmp_path / ".pytest-uv")
        result = prepare_envs(["3.11", "3.12"], venv_dir, {})

        assert len(result) == 2
        assert "py3.11" in result[0]
        assert "py3.12" in result[1]
        for p in result:
            assert p.endswith("python") or p.endswith("python.exe")

    @patch("pytest_uv.envs.subprocess.run")
    def test_xdist_always_installed(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")
        (tmp_path / "uv.lock").write_text("lock")

        venv_dir = str(tmp_path / ".pytest-uv")
        prepare_envs(["3.12"], venv_dir, {})

        # Find the call that installs pytest + pytest-xdist
        xdist_calls = [
            c for c in mock_run.call_args_list
            if "pytest-xdist" in str(c)
        ]
        assert len(xdist_calls) == 1
