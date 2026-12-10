"""Unit tests for pytest_uv.plugin (no uv calls: envs are faked)."""

from __future__ import annotations

import os
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import xdist.plugin
import xdist.workermanage

from pytest_uv import plugin
from pytest_uv.envs import Env


@pytest.fixture
def project(pytester):
    pytester.makepyprojecttoml(
        """
        [project]
        name = "demo"
        requires-python = ">=3.11"
        """
    )
    return pytester


@pytest.fixture
def fake_envs(monkeypatch):
    """Replace prepare_envs; records its arguments and returns fake envs."""
    calls = []

    def prepare(versions, settings, *, extras, deps, uv, log):
        calls.append(
            SimpleNamespace(
                versions=versions, extras=extras, deps=deps, settings=settings, log=log
            )
        )
        envs = [
            Env(
                version=v,
                python=Path(),
                full_version=f"{v}.1",
                sys_path=(f"/venvs/py{v}/lib/python{v}", f"/venvs/py{v}/site-packages"),
                extras=e,
                deps=d,
            )
            for v in versions
            for e in extras
            for d in deps
        ]
        return [
            replace(env, python=settings.venv_dir / f"py{env.label}" / "bin" / "python")
            for env in envs
        ]

    monkeypatch.setattr(plugin, "prepare_envs", prepare)
    monkeypatch.setenv("UV", "uv")
    return calls


@pytest.fixture
def restore_xdist_sys_path():
    saved = list(xdist.workermanage._sys_path)
    yield
    xdist.workermanage._sys_path[:] = saved


class TestOptionValidation:
    @pytest.mark.parametrize(
        ("args", "message"),
        [
            (["--dist", "load"], "--dist load cannot be combined"),
            (["--dist", "loadscope"], "--dist loadscope cannot be combined"),
            (["--tx", "popen"], "--tx cannot be combined"),
            (["-n", "2", "--tx", "popen"], "--tx cannot be combined"),
            (["-n", "0", "--tx", "popen"], "--tx cannot be combined"),
            (["--pdb"], "--pdb does not work"),
            (["-p", "no:xdist"], "requires pytest-xdist"),
        ],
    )
    def test_rejected(self, project, args, message):
        result = project.runpytest("--python-versions=3.12", *args)
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines([f"*{message}*"])

    @pytest.mark.parametrize("args", [[], ["-n", "0"], ["--dist", "each"]])
    def test_accepted(self, project, fake_envs, restore_xdist_sys_path, args):
        config = project.parseconfigure("--python-versions=3.12", *args)
        assert config.option.dist == "each"
        assert len(config.option.tx) == 1

    def test_pdb_hint_uses_venv_dir(self, pytester):
        pytester.makepyprojecttoml('[tool.pytest-uv]\nvenv-dir = "envs"\n')
        result = pytester.runpytest("--python-versions=3.12", "--pdb")
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        expected = plugin.python_bin_path(Path("envs") / "py3.X")
        result.stderr.fnmatch_lines([f"*{expected} -m pytest*"])

    def test_xdist_disabled_without_option(self, project):
        project.makepyfile("def test_a(): pass\n")
        result = project.runpytest_subprocess("-p", "no:xdist")
        result.assert_outcomes(passed=1)

    def test_xdist_disabled_with_option(self, project):
        result = project.runpytest_subprocess(
            "-p", "no:xdist", "--python-versions=3.12"
        )
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*requires pytest-xdist*"])

    def test_plain_xdist_unaffected(self, project, fake_envs):
        project.makepyfile("def test_a(): pass\ndef test_b(): pass\n")
        result = project.runpytest("-n", "2")
        result.assert_outcomes(passed=2)
        assert fake_envs == []

    def test_bad_version_is_usage_error(self, project, fake_envs):
        result = project.runpytest("--python-versions=nope")
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*invalid Python version 'nope'*"])

    def test_declared_without_config(self, project, fake_envs):
        result = project.runpytest("--python-versions=declared")
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*requires [[]tool.pytest-uv[]].versions*"])

    def test_no_versions_matched(self, project, fake_envs, monkeypatch):
        monkeypatch.setattr(plugin, "resolve_versions", lambda *a: [])
        result = project.runpytest("--python-versions=auto")
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*no Python versions matched*"])


class TestConfigure:
    def test_one_worker_per_version(self, project, fake_envs, restore_xdist_sys_path):
        config = project.parseconfigure("--python-versions=3.13,3.11")
        venvs = project.path / ".pytest-uv"
        assert config.option.tx == [
            f"popen//python={venvs / 'py3.11' / 'bin' / 'python'}",
            f"popen//python={venvs / 'py3.13' / 'bin' / 'python'}",
        ]
        assert config.option.dist == "each"
        assert fake_envs[0].versions == ["3.11", "3.13"]

    def test_one_worker_per_version_and_extras(
        self, pytester, fake_envs, restore_xdist_sys_path
    ):
        pytester.makepyprojecttoml(
            """
            [project]
            name = "demo"
            optional-dependencies = {pg = [], redis = []}
            """
        )
        config = pytester.parseconfigure(
            "--python-versions=3.12", "--extras=-,redis+pg"
        )
        venvs = pytester.path / ".pytest-uv"
        assert config.option.tx == [
            f"popen//python={venvs / 'py3.12' / 'bin' / 'python'}",
            f"popen//python={venvs / 'py3.12+pg+redis' / 'bin' / 'python'}",
        ]
        assert fake_envs[0].extras == [(), ("pg", "redis")]
        assert plugin.pytest_report_header(config) == (
            "pytest-uv: 3.12 (3.12.1), 3.12+pg+redis (3.12.1)"
        )

    def test_extras_without_versions(self, project):
        with pytest.raises(pytest.UsageError, match="--extras requires"):
            project.parseconfigure("--extras=-")

    def test_unknown_extra(self, project, fake_envs):
        result = project.runpytest("--python-versions=3.12", "--extras=pg")
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*pytest-uv: unknown extras pg*"])

    @pytest.mark.parametrize(
        ("args", "dist"),
        [(["--python-versions=3.12"], "each"), ([], "no")],
    )
    def test_early_dist_each(self, project, args, dist):
        """pytest-cov reads --dist before pytest_configure sets it."""
        config = project.parseconfig(*args)
        assert config.known_args_namespace.dist == dist

    @pytest.mark.parametrize(
        ("args", "restarts"),
        [([], "8"), (["--max-worker-restart=1"], "1")],
    )
    def test_caps_worker_restarts(
        self, project, fake_envs, restore_xdist_sys_path, args, restarts
    ):
        """A worker that cannot start would otherwise be replaced forever."""
        config = project.parseconfigure("--python-versions=3.12,3.13", *args)
        assert config.option.maxworkerrestart == restarts

    def test_paths_resolve_from_rootdir(
        self, project, fake_envs, restore_xdist_sys_path, monkeypatch
    ):
        sub = project.mkdir("tests")
        monkeypatch.chdir(sub)
        project.parseconfigure("--python-versions=3.12")
        settings = fake_envs[0].settings
        assert settings.root == project.path
        assert settings.venv_dir == project.path / ".pytest-uv"

    def test_venv_dir_setting(self, pytester, fake_envs, restore_xdist_sys_path):
        pytester.makepyprojecttoml('[tool.pytest-uv]\nvenv-dir = "build/envs"\n')
        pytester.parseconfigure("--python-versions=3.12")
        assert fake_envs[0].settings.venv_dir == pytester.path / "build" / "envs"

    def test_log_only_when_verbose(self, project, fake_envs, restore_xdist_sys_path):
        project.parseconfigure("--python-versions=3.12")
        project.parseconfigure("--python-versions=3.12", "-v")
        assert fake_envs[0].log is None
        assert callable(fake_envs[1].log)

    def test_collect_only_skips_env_preparation(self, project, fake_envs):
        result = project.runpytest("--python-versions=3.12,3.13", "--collect-only")
        assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
        result.stdout.fnmatch_lines(["pytest-uv: 3.12, 3.13"])
        assert fake_envs == []

    def test_noop_on_worker(self, project, fake_envs):
        config = project.parseconfig("--python-versions=3.12")
        config.workerinput = {"workerid": "gw0"}
        plugin.pytest_configure(config)
        assert fake_envs == []


def _node(config, python, shard="0"):
    return SimpleNamespace(
        config=config,
        gateway=SimpleNamespace(spec=SimpleNamespace(python=python, shard=shard)),
        workerinput={},
    )


class TestWorkersPerEnv:
    def test_one_per_env_by_default(self, project, fake_envs, restore_xdist_sys_path):
        config = project.parseconfigure("--python-versions=3.11,3.12")
        assert len(config.option.tx) == 2
        assert all("//shard=" not in tx for tx in config.option.tx)

    @pytest.mark.parametrize(
        ("args", "per_env"),
        [
            (["-n", "1"], 1),
            (["-n", "3"], 1),
            (["-n", "4"], 2),
            (["-n", "9"], 4),
            (["-n", "8", "--maxprocesses", "4"], 2),
            (["-n", "0"], 1),
        ],
    )
    def test_n_is_split_over_envs(
        self, project, fake_envs, restore_xdist_sys_path, args, per_env
    ):
        config = project.parseconfigure("--python-versions=3.11,3.12", *args)
        assert config.option.dist == "each"
        assert len(config.option.tx) == 2 * per_env
        assert config.option.maxworkerrestart == str(4 * 2 * per_env)

    def test_workers_get_shards(self, project, fake_envs, restore_xdist_sys_path):
        config = project.parseconfigure("--python-versions=3.11,3.12", "-n", "4")
        shards = [tx.rpartition("//shard=")[2] for tx in config.option.tx]
        assert shards == ["0", "1", "0", "1"]
        python = config.option.tx[3].split("//")[1].removeprefix("python=")
        node = _node(config, python, "1")
        plugin.pytest_configure_node(node)
        assert node.workerinput["python_version"] == "3.12"
        assert node.workerinput["python_shard"] == [1, 2]

    def test_header_mentions_workers(self, project, fake_envs, restore_xdist_sys_path):
        config = project.parseconfigure("--python-versions=3.12", "-n", "2")
        assert plugin.pytest_report_header(config).endswith("(2 workers each)")

    def test_env_outside_plugin_range_is_rejected(
        self, project, fake_envs, restore_xdist_sys_path, monkeypatch
    ):
        monkeypatch.setattr(plugin, "self_requirement", lambda version: [])
        result = project.runpytest("--python-versions=3.12", "-n", "2")
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        result.stderr.fnmatch_lines(["*-n needs pytest-uv in every environment*"])


class TestShardCollection:
    @staticmethod
    def _run(shard, count=3, total=8):
        items = [SimpleNamespace(nodeid=f"t{i:02}") for i in range(total)]
        deselected = []
        config = SimpleNamespace(
            workerinput={"python_shard": [shard, count]},
            hook=SimpleNamespace(
                pytest_deselected=lambda items: deselected.extend(items)
            ),
        )
        plugin.pytest_collection_modifyitems(config, items)
        return items, deselected

    def test_shards_partition_the_items(self):
        parts = [[i.nodeid for i in self._run(shard)[0]] for shard in range(3)]
        assert parts == [["t00", "t03", "t06"], ["t01", "t04", "t07"], ["t02", "t05"]]

    def test_order_of_collection_does_not_matter(self):
        def run(shard, order):
            items = [SimpleNamespace(nodeid=f"t{i}") for i in order]
            config = SimpleNamespace(
                workerinput={"python_shard": [shard, 3]},
                hook=SimpleNamespace(pytest_deselected=lambda items: None),
            )
            plugin.pytest_collection_modifyitems(config, items)
            return {item.nodeid for item in items}

        for shard in range(3):
            assert run(shard, range(8)) == run(shard, reversed(range(8)))

    def test_rest_is_reported_deselected(self):
        items, deselected = self._run(1)
        assert sorted(i.nodeid for i in items + deselected) == [
            f"t{i:02}" for i in range(8)
        ]

    def test_untouched_without_shard(self):
        items = [1, 2]
        config = SimpleNamespace(workerinput={})
        plugin.pytest_collection_modifyitems(config, items)
        assert items == [1, 2]
        plugin.pytest_collection_modifyitems(SimpleNamespace(), items)
        assert items == [1, 2]


class TestCmdlineMainWrapper:
    def test_worker_is_left_alone(self):
        config = SimpleNamespace(workerinput={}, option=SimpleNamespace(dist="no"))
        gen = plugin.pytest_cmdline_main(config)
        next(gen)
        assert config.option.dist == "no"


class TestConfigureNode:
    def test_sends_worker_venv_sys_path(
        self, project, fake_envs, restore_xdist_sys_path, monkeypatch
    ):
        monkeypatch.delenv("PYTHONPATH", raising=False)
        controller = list(xdist.workermanage._sys_path)
        config = project.parseconfigure("--python-versions=3.11,3.12")
        python = config.option.tx[1].removeprefix("popen//python=")

        node = _node(config, python)
        plugin.pytest_configure_node(node)

        assert node.workerinput["python_version"] == "3.12"
        assert node.workerinput["python_extras"] == []
        assert node.workerinput["python_deps"] == {}
        head = [] if sys.flags.safe_path else controller[:1]
        assert xdist.workermanage._sys_path == [
            *head,
            "/venvs/py3.12/lib/python3.12",
            "/venvs/py3.12/site-packages",
        ]
        assert xdist.workermanage._sys_path is xdist.plugin._sys_path

        config._ensure_unconfigure()
        assert xdist.workermanage._sys_path == controller

    def test_unknown_node_untouched(self, project, fake_envs, restore_xdist_sys_path):
        before = list(xdist.workermanage._sys_path)
        config = project.parseconfigure("--python-versions=3.12")
        node = _node(config, "/some/other/python")
        plugin.pytest_configure_node(node)
        assert node.workerinput == {}
        assert xdist.workermanage._sys_path == before

    def test_without_plugin_active(self, project):
        config = project.parseconfigure()
        node = _node(config, sys.executable)
        plugin.pytest_configure_node(node)
        assert node.workerinput == {}


class TestSysPathHead:
    def test_keeps_script_dir_and_pythonpath(self, monkeypatch):
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join(["/a", "", "/b"]))
        script = [] if sys.flags.safe_path else ["/script"]
        path = [*script, "/a", "/b", "/stdlib", "/site-packages"]
        assert plugin._sys_path_head(path) == [*script, "/a", "/b"]

    def test_duplicate_pythonpath_entries(self, monkeypatch):
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join(["/a", "/a", "/a"]))
        script = [] if sys.flags.safe_path else ["/script"]
        path = [*script, "/a", "/stdlib.zip", "/stdlib", "/site-packages"]
        assert plugin._sys_path_head(path) == [*script, "/a"]

    def test_without_pythonpath(self, monkeypatch):
        monkeypatch.delenv("PYTHONPATH", raising=False)
        expected = [] if sys.flags.safe_path else ["/script"]
        assert plugin._sys_path_head(["/script", "/stdlib"]) == expected


class TestPythonVersionFixture:
    def test_none_without_plugin(self, pytester):
        pytester.makepyfile(
            "def test_it(python_version):\n    assert python_version is None\n"
        )
        pytester.runpytest().assert_outcomes(passed=1)

    def test_reads_workerinput(self):
        config = SimpleNamespace(workerinput={"python_version": "3.13"})
        assert plugin._worker_python_version(config) == "3.13"


class TestPythonExtrasFixture:
    def test_none_without_plugin(self, pytester):
        pytester.makepyfile(
            "def test_it(python_extras):\n    assert python_extras is None\n"
        )
        pytester.runpytest().assert_outcomes(passed=1)

    def test_reads_workerinput(self):
        workerinput = {"python_version": "3.13", "python_extras": ["pg"]}
        config = SimpleNamespace(workerinput=workerinput)
        assert plugin._worker_python_extras(config) == ("pg",)


class TestPythonDepsFixture:
    def test_none_without_plugin(self, pytester):
        pytester.makepyfile(
            "def test_it(python_deps):\n    assert python_deps is None\n"
        )
        pytester.runpytest().assert_outcomes(passed=1)


class TestReportHeader:
    def test_lists_deps_cells(self, project, fake_envs, restore_xdist_sys_path):
        config = project.parseconfigure(
            "--python-versions=3.12", "--deps=django=4.2,5.2"
        )
        assert [c.deps for c in fake_envs] == [
            [(("django", "4.2"),), (("django", "5.2"),)]
        ]
        assert plugin.pytest_report_header(config) == (
            "pytest-uv: 3.12~django-4.2 (3.12.1), 3.12~django-5.2 (3.12.1)"
        )

    def test_deps_require_python_versions(self, project):
        result = project.runpytest("--deps=django=4.2")
        assert "--deps requires --python-versions" in result.stderr.str()

    def test_lists_full_versions(self, project, fake_envs, restore_xdist_sys_path):
        config = project.parseconfigure("--python-versions=3.12,3.13")
        assert plugin.pytest_report_header(config) == (
            "pytest-uv: 3.12 (3.12.1), 3.13 (3.13.1)"
        )

    def test_absent_without_flag(self, project):
        assert plugin.pytest_report_header(project.parseconfigure()) is None


def test_find_uv_prefers_env(monkeypatch):
    monkeypatch.setenv("UV", "/custom/uv")
    assert plugin._find_uv() == "/custom/uv"


def test_find_uv_missing(monkeypatch):
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setenv("PATH", str(Path("/nonexistent")))
    with pytest.raises(pytest.UsageError, match="uv executable not found"):
        plugin._find_uv()
