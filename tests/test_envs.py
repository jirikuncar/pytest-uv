"""Unit tests for pytest_uv.envs (uv calls are faked)."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.request import url2pathname

import pytest

from pytest_uv import envs
from pytest_uv._lock import file_lock
from pytest_uv.envs import (
    STAMP_NAME,
    Settings,
    compute_fingerprint,
    default_install_args,
    env_command,
    prepare_envs,
    python_bin_path,
    read_stamp,
    self_requirement,
)


def _settings(root: Path, **table) -> Settings:
    return Settings.from_pyproject({"tool": {"pytest-uv": table}}, root)


@pytest.fixture
def project(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'demo'\n")
    return tmp_path


class FakeUv:
    """Stands in for envs._run: records commands, answers the probe."""

    def __init__(self, root: Path, missing=()):
        self.root = root
        self.calls: list[tuple[list[str], dict[str, str] | None]] = []
        self.missing = list(missing)

    def __call__(self, cmd, cwd, env, log, prefix):
        self.calls.append((cmd, env))
        if cmd[1:3] == ["-I", "-c"]:
            site = str(Path(cmd[0]).parent.parent / "lib" / "site-packages")
            Path(site).mkdir(parents=True, exist_ok=True)
            result = {"python": "3.12.4", "sys_path": [site], "missing": self.missing}
            self.missing = []
            return json.dumps(result) + "\n"
        if cmd[1] == "venv":
            python = python_bin_path(Path(cmd[-1]))
            python.parent.mkdir(parents=True, exist_ok=True)
            python.touch()
        return ""

    @property
    def uv_commands(self):
        return [cmd[1:] for cmd, _ in self.calls if cmd[0] == "uv"]


@pytest.fixture
def fake_uv(project, monkeypatch):
    fake = FakeUv(project)
    monkeypatch.setattr(envs, "_run", fake)
    return fake


class TestPythonBinPath:
    def test_unix_path(self):
        with patch.object(sys, "platform", "linux"):
            assert python_bin_path(Path("/env")) == Path("/env/bin/python")

    def test_windows_path(self):
        with patch.object(sys, "platform", "win32"):
            assert python_bin_path(Path("/env")) == Path("/env/Scripts/python.exe")


class TestSettings:
    def test_defaults(self, project):
        settings = Settings.from_pyproject({}, project)
        assert settings.venv_dir == project / ".pytest-uv"
        assert settings.sync_args == ()
        assert settings.install_args == ("-e", ".")

    def test_paths_resolve_from_root(self, project):
        settings = _settings(project, **{"venv-dir": "build/venvs"})
        assert settings.venv_dir == project / "build" / "venvs"
        assert settings.lockfile == project / "uv.lock"

    def test_custom_args(self, project):
        settings = _settings(
            project, **{"sync-args": ["--all-extras"], "install-args": ["-r", "r.txt"]}
        )
        assert settings.sync_args == ("--all-extras",)
        assert settings.install_args == ("-r", "r.txt")

    @pytest.mark.parametrize(
        "table",
        [
            {"sync-args": "--all-extras"},
            {"install-args": [1]},
            {"venv-dir": 3},
            {"venv-dir": ""},
        ],
    )
    def test_invalid_values(self, project, table):
        with pytest.raises(pytest.UsageError, match=r"\[tool.pytest-uv\]"):
            _settings(project, **table)


class TestDefaultInstallArgs:
    def test_plain_project(self, project):
        assert default_install_args({}, project) == ["-e", "."]

    def test_test_extra_and_groups(self, project):
        pyproject = {
            "project": {"optional-dependencies": {"test": ["pytest"]}},
            "dependency-groups": {"dev": [], "test": [], "docs": []},
        }
        assert default_install_args(pyproject, project) == [
            "-e",
            ".[test]",
            "--group",
            "test",
            "--group",
            "dev",
        ]

    def test_no_project_files(self, tmp_path):
        assert default_install_args({}, tmp_path) == []


class TestEnvCommand:
    def test_sync_with_lockfile(self, project):
        (project / "uv.lock").write_text("")
        settings = _settings(project, **{"sync-args": ["--no-dev"]})
        assert env_command("3.12", settings) == [
            "sync",
            "--frozen",
            "--python",
            "3.12",
            "--no-dev",
        ]

    def test_pip_install_without_lockfile(self, project):
        assert env_command("3.12", _settings(project)) == ["pip", "install", "-e", "."]

    def test_sync_extras(self, project):
        (project / "uv.lock").write_text("")
        settings = _settings(project, **{"sync-args": ["--no-dev"]})
        assert env_command("3.12", settings, ("pg", "redis")) == [
            "sync",
            "--frozen",
            "--python",
            "3.12",
            "--extra",
            "pg",
            "--extra",
            "redis",
            "--no-dev",
        ]

    @pytest.mark.parametrize(
        ("extras", "target"), [(("pg",), ".[test,pg]"), (("test",), ".[test]")]
    )
    def test_pip_extras_join_default_target(self, project, extras, target):
        pyproject = {"project": {"optional-dependencies": {"test": [], "pg": []}}}
        settings = Settings.from_pyproject(pyproject, project)
        assert env_command("3.12", settings, extras) == ["pip", "install", "-e", target]

    def test_pip_extras_reject_custom_install_args(self, project):
        settings = _settings(project, **{"install-args": ["-e", "."]})
        with pytest.raises(pytest.UsageError, match="custom .*install-args"):
            env_command("3.12", settings, ("pg",))


class TestComputeFingerprint:
    def test_stable(self, project):
        assert compute_fingerprint(project, "3.12", ["x"]) == compute_fingerprint(
            project, "3.12", ["x"]
        )

    def test_short_hex(self, project):
        fp = compute_fingerprint(project, "3.12", [])
        assert len(fp) == 16
        int(fp, 16)

    @pytest.mark.parametrize(
        "change",
        [
            lambda root: (root / "pyproject.toml").write_text("changed"),
            lambda root: (root / "uv.lock").write_text("lock"),
        ],
    )
    def test_changes_with_project_files(self, project, change):
        before = compute_fingerprint(project, "3.12", [])
        change(project)
        assert compute_fingerprint(project, "3.12", []) != before

    @pytest.mark.parametrize(
        "args", [["-r", "req.txt"], ["--requirement=req.txt"], ["-c", "req.txt"]]
    )
    def test_changes_with_referenced_files(self, project, args):
        (project / "req.txt").write_text("a")
        before = compute_fingerprint(project, "3.12", ["pip", "install", *args])
        (project / "req.txt").write_text("b")
        assert compute_fingerprint(project, "3.12", ["pip", "install", *args]) != before

    def test_changes_with_version_and_args(self, project):
        base = compute_fingerprint(project, "3.12", ["a"])
        assert compute_fingerprint(project, "3.13", ["a"]) != base
        assert compute_fingerprint(project, "3.12", ["b"]) != base


class TestReadStamp:
    def _env(self, tmp_path, stamp):
        env_path = tmp_path / "py3.12"
        python = python_bin_path(env_path)
        python.parent.mkdir(parents=True)
        python.touch()
        if stamp is not None:
            (env_path / STAMP_NAME).write_text(
                stamp if isinstance(stamp, str) else json.dumps(stamp)
            )
        return env_path

    def test_valid(self, tmp_path):
        stamp = {
            "fingerprint": "abc",
            "version": "3.12",
            "python": "3.12.4",
            "sys_path": [str(tmp_path), str(tmp_path / "python312.zip")],
        }
        env = read_stamp(self._env(tmp_path, stamp), "abc")
        assert env is not None
        assert env.version == "3.12"
        assert env.full_version == "3.12.4"
        assert env.sys_path == (str(tmp_path), str(tmp_path / "python312.zip"))

    @pytest.mark.parametrize(
        "stamp",
        [
            None,
            "abc",
            "{not json",
            {"fingerprint": "other", "sys_path": []},
            {"fingerprint": "abc"},
            {"fingerprint": "abc", "sys_path": ["/nonexistent/lib/python3.12"]},
        ],
    )
    def test_stale(self, tmp_path, stamp):
        assert read_stamp(self._env(tmp_path, stamp), "abc") is None


class TestPrepareEnvs:
    def test_install_path(self, project, fake_uv):
        settings = _settings(project)
        [env] = prepare_envs(["3.12"], settings)

        env_path = project / ".pytest-uv" / "py3.12"
        python = python_bin_path(env_path)
        assert fake_uv.uv_commands == [
            ["venv", "--clear", "--python", "3.12", str(env_path)],
            ["pip", "install", "--python", str(python), "-e", "."],
        ]
        assert env.python == python
        assert env.full_version == "3.12.4"
        assert env.version == "3.12"
        stamp = json.loads((env_path / STAMP_NAME).read_text())
        assert stamp["sys_path"] == list(env.sys_path)
        assert stamp["python"] == "3.12.4"
        assert (project / ".pytest-uv" / ".gitignore").read_text() == "*\n"

    def test_sync_path_targets_venv(self, project, fake_uv, monkeypatch):
        monkeypatch.setenv("VIRTUAL_ENV", "/controller/.venv")
        (project / "uv.lock").write_text("lock")
        prepare_envs(["3.13"], _settings(project, **{"sync-args": ["--group", "x"]}))

        env_path = project / ".pytest-uv" / "py3.13"
        uv_calls = [(cmd, env) for cmd, env in fake_uv.calls if cmd[0] == "uv"]
        assert [cmd[1:] for cmd, _ in uv_calls] == [
            ["venv", "--clear", "--python", "3.13", str(env_path)],
            ["sync", "--frozen", "--python", "3.13", "--group", "x"],
        ]
        sync_env = uv_calls[1][1]
        assert sync_env["UV_PROJECT_ENVIRONMENT"] == str(env_path)
        assert "VIRTUAL_ENV" not in sync_env

    def test_no_install_args_skips_pip(self, project, fake_uv):
        prepare_envs(["3.12"], _settings(project, **{"install-args": []}))
        assert [c[0] for c in fake_uv.uv_commands] == ["venv"]

    def test_installs_missing_runner_packages(self, project, fake_uv, monkeypatch):
        monkeypatch.setattr(envs, "self_requirement", lambda v: ["pytest-uv==1.0"])
        fake_uv.missing = ["pytest", "xdist", "pytest_uv"]
        prepare_envs(["3.12"], _settings(project, **{"install-args": []}))

        python = python_bin_path(project / ".pytest-uv" / "py3.12")
        assert fake_uv.uv_commands[-1] == [
            "pip",
            "install",
            "--python",
            str(python),
            "pytest",
            "pytest-xdist",
            "pytest-uv==1.0",
        ]
        probes = [cmd for cmd, _ in fake_uv.calls if cmd[1:2] == ["-I"]]
        assert len(probes) == 2

    def test_reuses_fresh_env(self, project, fake_uv):
        settings = _settings(project)
        first = prepare_envs(["3.12"], settings)
        fake_uv.calls.clear()
        assert prepare_envs(["3.12"], settings) == first
        assert fake_uv.calls == []

    def test_rebuilds_when_pyproject_changes(self, project, fake_uv):
        settings = _settings(project)
        prepare_envs(["3.12"], settings)
        (project / "pyproject.toml").write_text("[project]\nname = 'other'\n")
        fake_uv.calls.clear()
        prepare_envs(["3.12"], settings)
        assert fake_uv.uv_commands[0][:2] == ["venv", "--clear"]

    def test_several_versions_keep_order(self, project, fake_uv):
        result = prepare_envs(["3.11", "3.12", "3.13"], _settings(project))
        assert [e.version for e in result] == ["3.11", "3.12", "3.13"]
        assert [e.python.parent.parent.name for e in result] == [
            "py3.11",
            "py3.12",
            "py3.13",
        ]

    def test_extras_get_own_venvs(self, project, fake_uv):
        (project / "uv.lock").write_text("lock")
        settings = _settings(project)
        result = prepare_envs(["3.12", "3.13"], settings, extras=[(), ("a", "b")])

        assert [(e.label, e.python.parent.parent.name) for e in result] == [
            ("3.12", "py3.12"),
            ("3.12+a+b", "py3.12+a+b"),
            ("3.13", "py3.13"),
            ("3.13+a+b", "py3.13+a+b"),
        ]
        syncs = sorted(c[3:] for c in fake_uv.uv_commands if c[0] == "sync")
        assert syncs == [
            ["3.12"],
            ["3.12", "--extra", "a", "--extra", "b"],
            ["3.13"],
            ["3.13", "--extra", "a", "--extra", "b"],
        ]
        fake_uv.calls.clear()
        assert prepare_envs(["3.12", "3.13"], settings, extras=[(), ("a", "b")]) == (
            result
        )
        assert fake_uv.calls == []

    def test_invalid_extras_build_nothing(self, project, fake_uv):
        settings = _settings(project, **{"install-args": ["."]})
        with pytest.raises(pytest.UsageError):
            prepare_envs(["3.12"], settings, extras=[(), ("a",)])
        assert fake_uv.calls == []

    def test_deps_get_own_venvs_and_install_after_sync(self, project, fake_uv):
        (project / "uv.lock").write_text("lock")
        settings = _settings(project)
        deps = [(("django", "4.2"),), (("django", ">=5,<6"),)]
        result = prepare_envs(["3.12"], settings, deps=deps)

        names = [e.python.parent.parent.name for e in result]
        assert names[0] == "py3.12~django-4.2"
        assert names[1].startswith("py3.12~django")
        assert "<" not in names[1]
        assert [e.deps for e in result] == deps
        installs = [c[4:] for c in fake_uv.uv_commands if c[:2] == ["pip", "install"]]
        assert ["django==4.2.*"] in installs
        assert ["django>=5,<6"] in installs
        assert sum(c[:2] == ["pip", "check"] for c in fake_uv.uv_commands) == 2
        fake_uv.calls.clear()
        assert prepare_envs(["3.12"], settings, deps=deps) == result
        assert fake_uv.calls == []

    def test_deps_join_pip_install_without_lockfile(self, project, fake_uv):
        prepare_envs(["3.12"], _settings(project), deps=[(("django", "4.2"),)])
        install = [c for c in fake_uv.uv_commands if c[:2] == ["pip", "install"]]
        assert install[0][-3:] == ["-e", ".", "django==4.2.*"]

    def test_changing_deps_rebuilds(self, project, fake_uv):
        settings = _settings(project)
        prepare_envs(["3.12"], settings, deps=[(("django", "4.2"),)])
        fake_uv.calls.clear()
        prepare_envs(["3.12"], settings, deps=[(("django", "4.2"),)])
        assert fake_uv.calls == []
        (project / ".pytest-uv" / "py3.12~django-4.2" / STAMP_NAME).write_text("{}")
        prepare_envs(["3.12"], settings, deps=[(("django", "4.2"),)])
        assert fake_uv.calls


class TestRun:
    def test_failure_raises_usage_error_with_stderr(self, tmp_path):
        cmd = [sys.executable, "-c", "import sys; sys.exit('boom from uv')"]
        with pytest.raises(pytest.UsageError, match="exit code 1(.|\n)*boom from uv"):
            envs._run(cmd, tmp_path, None, None, "")

    def test_captures_stdout(self, tmp_path):
        out = envs._run([sys.executable, "-c", "print('hi')"], tmp_path, None, None, "")
        assert out == "hi\n"

    def test_streams_to_log(self, tmp_path):
        lines = []
        cmd = [
            sys.executable,
            "-c",
            "import sys; print('a', flush=True); print('b', file=sys.stderr)",
        ]
        out = envs._run(cmd, tmp_path, None, lines.append, "[py3.12] ")
        assert lines == ["[py3.12] a", "[py3.12] b"]
        assert "a\n" in out

    def test_streaming_failure_includes_output(self, tmp_path):
        cmd = [sys.executable, "-c", "import sys; print('why'); sys.exit(2)"]
        with pytest.raises(pytest.UsageError, match="exit code 2(.|\n)*why"):
            envs._run(cmd, tmp_path, None, lambda line: None, "")


class TestSelfRequirement:
    def _dist(self, requires_python=">=3.11", direct_url=None, version="1.2.3"):
        dist = MagicMock()
        dist.metadata = {"Requires-Python": requires_python}
        dist.version = version
        dist.read_text.return_value = json.dumps(direct_url) if direct_url else None
        return dist

    def _call(self, dist, python_version="3.12.4"):
        with patch.object(envs.importlib.metadata, "distribution", return_value=dist):
            return self_requirement(python_version)

    def test_pinned_release(self):
        assert self._call(self._dist()) == ["pytest-uv==1.2.3"]

    def test_editable_checkout(self):
        url = {"url": "file:///src/pytest-uv", "dir_info": {"editable": True}}
        assert self._call(self._dist(direct_url=url)) == [
            "-e",
            url2pathname("/src/pytest-uv"),
        ]

    def test_direct_url(self):
        url = {"url": "https://example.invalid/p.whl", "archive_info": {}}
        assert self._call(self._dist(direct_url=url)) == [
            "pytest-uv @ https://example.invalid/p.whl"
        ]

    def test_skipped_outside_requires_python(self):
        assert self._call(self._dist(), "3.10.14") == []

    def test_prerelease_python_allowed(self):
        assert self._call(self._dist(), "3.15.0b4") == ["pytest-uv==1.2.3"]


class TestFileLock:
    def test_serialises_holders(self, tmp_path):
        lock = tmp_path / "x.lock"
        events = []

        def hold(name):
            with file_lock(lock):
                events.append(f"{name}-in")
                time.sleep(0.05)
                events.append(f"{name}-out")

        threads = [threading.Thread(target=hold, args=(n,)) for n in "ab"]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert events[0][0] == events[1][0]
        assert events[2][0] == events[3][0]
