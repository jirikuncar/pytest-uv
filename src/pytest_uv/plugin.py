"""pytest plugin: run the test suite once per Python version via uv and xdist."""

from __future__ import annotations

import os
import shutil
import sys
import threading
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from .envs import (
    Env,
    Log,
    Settings,
    env_label,
    prepare_envs,
    python_bin_path,
    self_requirement,
)
from .resolver import DepsSet, ExtrasSet, resolve_deps, resolve_extras, resolve_versions


@dataclass
class _State:
    versions: list[str]
    extras: list[ExtrasSet] = field(default_factory=lambda: [()])
    deps: list[DepsSet] = field(default_factory=lambda: [()])
    workers_per_env: int = 1
    envs: dict[str, Env] = field(default_factory=dict)
    sys_path_head: list[str] = field(default_factory=list)
    xdist_sys_path: list[str] | None = None
    original_sys_path: list[str] = field(default_factory=list)


_STATE = pytest.StashKey[_State]()
_USER_TX = pytest.StashKey[bool]()


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("uv", "Multi-version testing with uv")
    group.addoption(
        "--python-versions",
        dest="python_versions",
        default=None,
        metavar="VERSIONS",
        help=(
            "Run the whole test suite once per Python version, each in its own "
            "uv-managed venv and xdist worker. VERSIONS is 'auto' (installed "
            "versions matching requires-python), 'declared' ([tool.pytest-uv] "
            "versions) or a list like '3.12,3.13'. With -n N, every environment "
            "gets N divided by the number of environments workers, each running "
            "a share of the tests. Not combinable with --dist other than 'each'."
        ),
    )
    group.addoption(
        "--extras",
        dest="python_extras",
        default=None,
        metavar="SETS",
        help=(
            "With --python-versions, run every version once per set of the "
            "project's extras. SETS is 'declared' ([tool.pytest-uv] extras) or "
            "a list like '-,postgres,postgres+redis', where '+' joins extras "
            "and '-' is the set without extras."
        ),
    )
    group.addoption(
        "--deps",
        dest="python_deps",
        action="append",
        default=None,
        metavar="PACKAGE=VERSIONS",
        help=(
            "With --python-versions, run every version once per version of a "
            "dependency, e.g. --deps django=4.2,5.2 ('4.2' means 4.2.*, "
            "anything else is one specifier clause such as '>=5'). Repeat for more "
            "packages to multiply them, or pass 'declared' ([tool.pytest-uv.deps])."
        ),
    )


@pytest.hookimpl(hookwrapper=True)
def pytest_load_initial_conftests(early_config: pytest.Config) -> Any:
    """Announce ``--dist each`` before plugins such as pytest-cov read it.

    pytest-cov picks its distributed mode from ``-n``/``--dist`` here, well
    before ``pytest_configure`` sets ``dist``.
    """
    namespace = early_config.known_args_namespace
    if getattr(namespace, "python_versions", None) is not None and (
        getattr(namespace, "dist", "no") == "no"
    ):
        namespace.dist = "each"
    yield


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_cmdline_main(config: pytest.Config) -> Any:
    """Keep ``-n`` from turning ``--dist`` into ``load`` before we see it.

    xdist's own ``pytest_cmdline_main`` does that for any ``-n``; here ``-n``
    sets the number of workers per environment instead. ``--tx`` is noted
    first, since xdist overwrites it for ``-n``.
    """
    if hasattr(config, "workerinput"):
        return (yield)
    config.stash[_USER_TX] = bool(config.getoption("tx", None))
    if (
        config.getoption("python_versions", None) is not None
        and config.getoption("dist", "no") == "no"
    ):
        config.option.dist = "each"
    return (yield)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Resolve versions, prepare venvs and point xdist at them.

    Runs tryfirst so ``tx``/``dist`` are set before xdist's trylast
    ``pytest_configure`` decides whether to start a distributed session.
    xdist's ``pytest_cmdline_main`` has already run, so ``-n`` is resolved.
    """
    if hasattr(config, "workerinput"):
        return
    mode = config.getoption("python_versions", default=None)
    extras_mode = config.getoption("python_extras", default=None)
    deps_modes = config.getoption("python_deps", default=None)
    if mode is None:
        for option, value in (("--extras", extras_mode), ("--deps", deps_modes)):
            if value is not None:
                raise pytest.UsageError(
                    f"pytest-uv: {option} requires --python-versions"
                )
        return

    root = config.rootpath
    pyproject = _load_pyproject(root)
    settings = Settings.from_pyproject(pyproject, root)
    _check_options(config, settings)
    uv = _find_uv()
    try:
        versions = resolve_versions(mode, pyproject, uv)
        extras = resolve_extras(extras_mode, pyproject)
        deps = resolve_deps(deps_modes, pyproject)
    except ValueError as exc:
        raise pytest.UsageError(f"pytest-uv: {exc}") from exc
    if not versions:
        raise pytest.UsageError(
            f"pytest-uv: no Python versions matched --python-versions={mode}"
        )

    state = _State(versions=versions, extras=extras, deps=deps)
    config.stash[_STATE] = state
    if config.option.collectonly:
        return

    xdist_sys_path = _xdist_sys_path()
    envs = prepare_envs(
        versions, settings, extras=extras, deps=deps, uv=uv, log=_make_log(config)
    )
    state.envs = {str(env.python): env for env in envs}
    state.xdist_sys_path = xdist_sys_path
    state.original_sys_path = list(xdist_sys_path)
    state.sys_path_head = _sys_path_head(state.original_sys_path)

    state.workers_per_env = _workers_per_env(config, envs)
    if state.workers_per_env == 1:
        config.option.tx = [f"popen//python={env.python}" for env in envs]
    else:
        config.option.tx = [
            f"popen//python={env.python}//shard={shard}"
            for env in envs
            for shard in range(state.workers_per_env)
        ]
    config.option.dist = "each"
    if config.option.maxworkerrestart is None:
        config.option.maxworkerrestart = str(4 * len(config.option.tx))


def _workers_per_env(config: pytest.Config, envs: list[Env]) -> int:
    """Workers per environment from ``-n``: at least one, the rest split evenly."""
    requested = config.getoption("numprocesses", None)
    if not isinstance(requested, int) or requested <= 0:
        return 1
    maximum = config.getoption("maxprocesses", None)
    per_env = max(1, min(requested, maximum or requested) // len(envs))
    if per_env > 1:
        for env in envs:
            if not self_requirement(env.full_version):
                raise pytest.UsageError(
                    f"pytest-uv: -n needs pytest-uv in every environment, but "
                    f"Python {env.full_version} is outside its Requires-Python; "
                    "drop -n or that version."
                )
    return per_env


def _check_options(config: pytest.Config, settings: Settings) -> None:
    if not config.pluginmanager.hasplugin("xdist"):
        raise pytest.UsageError(
            "pytest-uv: --python-versions requires pytest-xdist "
            "(is it disabled with -p no:xdist?)"
        )
    dist = config.getoption("dist", "no")
    if dist not in ("no", "each"):
        raise pytest.UsageError(
            f"pytest-uv: --dist {dist} cannot be combined with "
            "--python-versions, which always uses --dist each."
        )
    if config.stash.get(_USER_TX, False):
        raise pytest.UsageError(
            "pytest-uv: --tx cannot be combined with --python-versions, "
            "which creates one worker per version itself."
        )
    if config.getoption("usepdb", False):
        python = python_bin_path(settings.venv_dir / "py3.X")
        try:
            python = python.relative_to(settings.root)
        except ValueError:
            pass
        raise pytest.UsageError(
            "pytest-uv: --pdb does not work in xdist workers. Run the test "
            f"in that version's environment instead: {python} -m pytest <test> --pdb"
        )


def _xdist_sys_path() -> list[str]:
    """The list xdist sends to popen workers as their ``sys.path``.

    xdist (3.0 to at least 3.8) freezes the controller's ``sys.path`` in
    ``xdist.plugin._sys_path`` and ``WorkerController.setup`` sends it to
    every popen worker right after ``pytest_configure_node``. We rewrite it
    in place per node so each worker keeps its own venv's ``sys.path``.
    """
    import xdist.workermanage

    value = getattr(xdist.workermanage, "_sys_path", None)
    if not isinstance(value, list):
        raise pytest.UsageError(
            "pytest-uv: unsupported pytest-xdist version (no "
            "xdist.workermanage._sys_path); workers cannot be isolated."
        )
    return value


def _sys_path_head(controller_sys_path: list[str]) -> list[str]:
    """Entries the controller has on top of its environment.

    That is the script directory (or cwd for ``python -m pytest``) and
    ``PYTHONPATH``, which workers should keep; the rest is replaced by the
    worker venv's own paths.
    """
    head = controller_sys_path[:0] if sys.flags.safe_path else controller_sys_path[:1]
    if sys.flags.ignore_environment:
        return head
    pythonpath = {
        os.path.normcase(os.path.abspath(p))
        for p in os.environ.get("PYTHONPATH", "").split(os.pathsep)
        if p
    }
    for entry in controller_sys_path[len(head) :]:
        if os.path.normcase(os.path.abspath(entry)) not in pythonpath:
            break
        head.append(entry)
    return head


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node: Any) -> None:
    """Give the worker its version and its venv's ``sys.path``."""
    state = node.config.stash.get(_STATE, None)
    if state is None or state.xdist_sys_path is None:
        return
    env = state.envs.get(str(node.gateway.spec.python))
    if env is None:
        return
    node.workerinput["python_version"] = env.version
    node.workerinput["python_extras"] = list(env.extras)
    node.workerinput["python_deps"] = dict(env.deps)
    if state.workers_per_env > 1:
        node.workerinput["python_shard"] = [
            int(node.gateway.spec.shard),
            state.workers_per_env,
        ]
    state.xdist_sys_path[:] = [*state.sys_path_head, *env.sys_path]


def pytest_unconfigure(config: pytest.Config) -> None:
    state = config.stash.get(_STATE, None)
    if state is not None and state.xdist_sys_path is not None:
        state.xdist_sys_path[:] = state.original_sys_path


def pytest_report_header(config: pytest.Config) -> str | None:
    state = config.stash.get(_STATE, None)
    if state is None:
        return None
    if state.envs:
        listed = [f"{e.label} ({e.full_version})" for e in state.envs.values()]
    else:
        listed = [
            env_label(v, e, d)
            for v in state.versions
            for e in state.extras
            for d in state.deps
        ]
    header = "pytest-uv: " + ", ".join(listed)
    if state.workers_per_env > 1:
        header += f" ({state.workers_per_env} workers each)"
    return header


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """On a worker that shares its environment, keep every n-th test by node id.

    Ranking by node id, not collection order, keeps the shards disjoint when
    workers collect the same tests in a different order (hash seeds, sets).
    """
    shard = getattr(config, "workerinput", {}).get("python_shard")
    if shard is None:
        return
    index, count = shard
    by_id = sorted(range(len(items)), key=lambda i: items[i].nodeid)
    mine = {i for rank, i in enumerate(by_id) if rank % count == index}
    deselected = [item for i, item in enumerate(items) if i not in mine]
    items[:] = [item for i, item in enumerate(items) if i in mine]
    config.hook.pytest_deselected(items=deselected)


@pytest.fixture(scope="session")
def python_version(request: pytest.FixtureRequest) -> str | None:
    """The version this worker was started for (e.g. ``"3.13"``).

    ``None`` when not running under ``--python-versions``.
    """
    return _worker_python_version(request.config)


@pytest.fixture(scope="session")
def python_extras(request: pytest.FixtureRequest) -> tuple[str, ...] | None:
    """The extras this worker's environment was built with (e.g. ``("postgres",)``).

    ``None`` when not running under ``--python-versions``.
    """
    return _worker_python_extras(request.config)


@pytest.fixture(scope="session")
def python_deps(request: pytest.FixtureRequest) -> dict[str, str] | None:
    """The dependency versions this worker was pinned to (e.g. ``{"django": "4.2"}``).

    Empty without ``--deps``; ``None`` when not running under ``--python-versions``.
    """
    workerinput = getattr(request.config, "workerinput", None)
    if workerinput is None or "python_version" not in workerinput:
        return None
    return dict(workerinput.get("python_deps", {}))


def _worker_python_extras(config: Any) -> tuple[str, ...] | None:
    workerinput = getattr(config, "workerinput", None)
    if workerinput is None or "python_version" not in workerinput:
        return None
    return tuple(workerinput.get("python_extras", ()))


def _worker_python_version(config: Any) -> str | None:
    workerinput = getattr(config, "workerinput", None)
    if workerinput is None:
        return None
    return workerinput.get("python_version")


def _make_log(config: pytest.Config) -> Log | None:
    if config.option.verbose <= 0:
        return None
    lock = threading.Lock()

    def log(line: str) -> None:
        with lock:
            sys.stderr.write(line + "\n")
            sys.stderr.flush()

    return log


def _find_uv() -> str:
    uv = os.environ.get("UV") or shutil.which("uv")
    if not uv:
        raise pytest.UsageError("pytest-uv: uv executable not found on PATH")
    return uv


def _load_pyproject(root: Path) -> dict[str, Any]:
    path = root / "pyproject.toml"
    if not path.exists():
        return {}
    with path.open("rb") as f:
        return tomllib.load(f)
