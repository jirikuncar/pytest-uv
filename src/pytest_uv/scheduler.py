"""xdist scheduler that shares a fixed number of workers between environments."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

# A worker starts a test only once it knows the next one, so it needs two to run
# and neither can be taken back.
MIN_AHEAD = 2
MAX_AHEAD = 64
SLOW_TEST = 0.05


@dataclass
class _Worker:
    """``todo`` and ``sent`` hold indices into the environment's ``tests``."""

    env: _EnvQueue
    started: float | None
    todo: deque[int] = field(default_factory=deque)
    sent: list[int] = field(default_factory=list)
    to_local: list[int] | None = None
    to_env: list[int] | None = None
    collected: bool = False
    last_duration: float = 0.0


@dataclass
class _EnvQueue:
    """The tests of one environment and the workers running them."""

    python: str
    tests: list[str] | None = None
    orphans: deque[int] = field(default_factory=deque)
    workers: dict[Any, _Worker] = field(default_factory=dict)
    startup: float = 0.0
    pace: float | None = None
    recalling: Any = None
    mismatch: bool = False

    @property
    def waiting(self) -> int:
        """Tests not sent to a worker yet."""
        return len(self.orphans) + sum(len(w.todo) for w in self.workers.values())

    @property
    def movable(self) -> int:
        """Tests another worker could still run."""
        sent = (len(w.sent) - MIN_AHEAD for w in self.workers.values())
        return self.waiting + sum(n for n in sent if n > 0)


class EnvScheduling:
    """Run every environment's tests once, keeping ``max_workers`` workers busy.

    Each worker owns a contiguous run of its environment's tests, which keeps
    module fixtures together, and takes half of the longest run left when its
    own is done. The runs stay on the controller, only a few tests are sent
    ahead, and those are recalled when another worker would otherwise idle.

    When an environment has nothing left to hand out, its workers stop and
    ``max_workers`` is filled up again with workers for the environment that
    has the most work left per worker, if that pays for their startup.
    """

    def __init__(
        self, config: pytest.Config, pythons: Sequence[str], max_workers: int | None
    ) -> None:
        self.config = config
        self.envs = {python: _EnvQueue(python) for python in pythons}
        self.max_workers = max_workers
        self.workers: dict[Any, _Worker] = {}
        self._session = config.pluginmanager.getplugin("dsession")
        self._spawned: dict[Any, float] = {}
        self._start = time.perf_counter()
        self._crashed: _EnvQueue | None = None
        self._finished: list[Any] = []

    @property
    def nodes(self) -> list[Any]:
        return list(self.workers)

    @property
    def collection_is_completed(self) -> bool:
        return any(env.tests is not None for env in self.envs.values())

    @property
    def tests_finished(self) -> bool:
        return all(self._handed_out(env) for env in self.envs.values())

    @property
    def has_pending(self) -> bool:
        return any(w.sent or w.todo for w in self.workers.values())

    def add_node(self, node: Any) -> None:
        env = self.envs[_python(node)]
        started = self._spawned.pop(node, None if env.startup else self._start)
        self.workers[node] = env.workers[node] = _Worker(env, started)

    def add_node_collection(
        self, node: Any, collection: Sequence[str], group_names: Any = None
    ) -> None:
        worker = self.workers[node]
        env = worker.env
        if worker.started is not None:
            env.startup = time.perf_counter() - worker.started
        if env.tests is None:
            env.tests = list(collection)
            env.orphans.extend(range(len(env.tests)))
        elif list(collection) != env.tests:
            local = sorted(range(len(collection)), key=collection.__getitem__)
            shared = sorted(range(len(env.tests)), key=env.tests.__getitem__)
            if [collection[i] for i in local] != [env.tests[i] for i in shared]:
                self._report_mismatch(env, node, collection)
                node.shutdown()
                if not any(w.collected for w in env.workers.values()):
                    env.orphans.clear()
                return
            worker.to_local = _mapping(shared, local)
            worker.to_env = _mapping(local, shared)
        worker.collected = True
        self._count_tests()

    def schedule(self) -> None:
        # Later workers would redraw xdist's startup line over the test progress.
        if hasattr(self._session, "trdist"):
            self._session.trdist._isatty = False
        for env in self.envs.values():
            self._feed(env)
        self._fill_free_slots()

    def mark_test_complete(
        self, node: Any, item_index: int, duration: float = 0
    ) -> None:
        worker = self.workers[node]
        env = worker.env
        worker.sent.remove(*_translate([item_index], worker.to_env))
        worker.last_duration = duration
        env.pace = duration if env.pace is None else 0.8 * env.pace + 0.2 * duration
        self._feed(env)
        self._fill_free_slots()

    def mark_test_pending(self, item: str) -> None:
        """Run a test again, e.g. for pytest-rerunfailures after a crash."""
        env = self._crashed
        assert env is not None
        assert env.tests is not None
        env.orphans.appendleft(env.tests.index(item))
        self._feed(env)

    def remove_pending_tests_from_node(self, node: Any, indices: Sequence[int]) -> None:
        """Take back recalled tests; none if the worker already got to them."""
        worker = self.workers[node]
        env = worker.env
        env.recalling = None
        back = _translate(indices, worker.to_env)
        worker.sent = [i for i in worker.sent if i not in back]
        env.orphans.extend(back)
        self._feed(env)

    def remove_node(self, node: Any) -> str | None:
        """Forget a worker; return the test it crashed on, if any."""
        worker = self.workers.pop(node)
        env = worker.env
        del env.workers[node]
        if env.recalling is node:
            env.recalling = None
        crashed = worker.sent.pop(0) if worker.sent else None
        env.orphans.extendleft(reversed([*worker.sent, *worker.todo]))
        self._feed(env)
        if hasattr(node, "workeroutput"):
            self._finished.append(node)
            self._fill_free_slots(leaving=node)
        if crashed is None:
            return None
        self._crashed = env
        assert env.tests is not None
        return env.tests[crashed]

    def _handed_out(self, env: _EnvQueue) -> bool:
        if env.tests is None or env.recalling is not None:
            return False
        held = MIN_AHEAD if self.max_workers else len(env.tests)
        return not env.orphans and not any(
            w.todo or len(w.sent) > held for w in env.workers.values()
        )

    def _feed(self, env: _EnvQueue) -> None:
        """Top up the environment's workers, or stop them once all is handed out."""
        ready = [
            (node, worker)
            for node, worker in env.workers.items()
            if worker.collected and not node.shutting_down
        ]
        ready.sort(key=lambda pair: len(pair[1].sent))
        for node, worker in ready:
            self._top_up(env, node, worker)
        if self._handed_out(env):
            for node in env.workers:
                if not node.shutting_down:
                    node.shutdown()
        elif not env.waiting and env.recalling is None and len(ready) > 1:
            if any(len(worker.sent) < MIN_AHEAD for _, worker in ready):
                self._recall(env, *max(ready, key=lambda pair: len(pair[1].sent)))

    def _recall(self, env: _EnvQueue, node: Any, worker: _Worker) -> None:
        movable = worker.sent[MIN_AHEAD:]
        if movable:
            indices = _translate(movable[len(movable) // 2 :], worker.to_local)
            if _send(node.send_steal, indices):
                env.recalling = node

    def _top_up(self, env: _EnvQueue, node: Any, worker: _Worker) -> None:
        if self.max_workers is None:
            ahead = len(env.tests or ())
        elif worker.last_duration >= SLOW_TEST:
            ahead = MIN_AHEAD
        else:
            share = env.waiting // len(env.workers)
            ahead = min(max(MIN_AHEAD, share), MAX_AHEAD)
        if len(worker.sent) > max(1, ahead // 2):
            return
        batch: list[int] = []
        while len(worker.sent) + len(batch) < ahead:
            if not worker.todo and not self._refill(env, worker):
                break
            batch.append(worker.todo.popleft())
        if batch:
            if _send(node.send_runtest_some, _translate(batch, worker.to_local)):
                worker.sent += batch
            else:
                worker.todo.extendleft(reversed(batch))

    def _refill(self, env: _EnvQueue, worker: _Worker) -> bool:
        """Give a worker the orphaned tests or half of the longest run left."""
        if env.orphans:
            worker.todo, env.orphans = env.orphans, worker.todo
            return True
        longest = max((w.todo for w in env.workers.values()), key=len)
        for _ in range((len(longest) + 1) // 2):
            worker.todo.appendleft(longest.pop())
        return bool(worker.todo)

    def _fill_free_slots(self, leaving: Any = None) -> None:
        self._stop_finished()
        session = self._session
        if self.max_workers is None or session.shuttingdown or session.shouldstop:
            return
        while True:
            active = [n for n in session._active_nodes if n is not leaving]
            if len(active) >= self.max_workers:
                return
            counts = dict.fromkeys(self.envs, 0)
            for node in active:
                counts[_python(node)] += 1
            env = max(self.envs.values(), key=lambda e: _gain(e, counts[e.python]))
            if _gain(env, counts[env.python]) <= 0:
                return
            self._spawn(env)

    def _stop_finished(self) -> None:
        """End the processes of finished workers, which xdist keeps to the end.

        A closed channel means that the worker has also run its cleanup.
        """
        for node in [n for n in self._finished if n.channel.isclosed()]:
            self._finished.remove(node)
            node.ensure_teardown()

    def _spawn(self, env: _EnvQueue) -> None:
        import execnet

        session = self._session
        spec = execnet.XSpec(worker_spec(env.python))
        started = time.perf_counter()
        node = session.nodemanager.setup_node(spec, session.queue.put)
        self._spawned[node] = started
        session._active_nodes.add(node)

    def _count_tests(self) -> None:
        """Let pytest's progress and exit status see every environment's tests.

        xdist counts only the last collection, which may be an empty one.
        """
        ids = {test for env in self.envs.values() for test in env.tests or ()}
        self._session._session.testscollected = len(ids)

    def _report_mismatch(
        self, env: _EnvQueue, node: Any, collection: Sequence[str]
    ) -> None:
        from xdist.report import report_collection_diff

        if env.mismatch:
            return
        env.mismatch = True
        assert env.tests is not None
        message = report_collection_diff(
            env.tests,
            list(collection),
            f"another worker of {env.python}",
            node.gateway.id,
        )
        report = pytest.CollectReport(node.gateway.id, "failed", message, [])
        self.config.hook.pytest_collectreport(report=report)


def worker_spec(python: str) -> str:
    """The xdist ``--tx`` spec of a worker running on ``python``."""
    return f"popen//python={python}"


def split_workers(total: int, envs: int) -> list[int]:
    """Workers each environment starts with: at least one, the rest shared evenly."""
    base, rest = divmod(total, envs)
    return [max(1, base + (i < rest)) for i in range(envs)]


def _gain(env: _EnvQueue, workers: int) -> float:
    """Work left per worker, or 0 if another worker would start too late to help."""
    if env.mismatch or env.pace is None:
        return 0.0
    left = env.movable * env.pace
    return left / workers if workers and left > 2 * workers * env.startup else 0.0


def _python(node: Any) -> str:
    return str(node.gateway.spec.python)


def _send(send: Callable[[list[int]], None], indices: list[int]) -> bool:
    """Send to a worker, unless it just died and xdist has yet to tell us."""
    try:
        send(indices)
    except OSError:
        return False
    return True


def _translate(indices: Sequence[int], mapping: list[int] | None) -> list[int]:
    return [mapping[i] for i in indices] if mapping else list(indices)


def _mapping(source: list[int], target: list[int]) -> list[int]:
    result = [0] * len(source)
    for i, j in zip(source, target):
        result[i] = j
    return result
