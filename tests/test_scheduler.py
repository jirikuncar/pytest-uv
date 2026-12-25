from collections import Counter
from types import SimpleNamespace

import pytest

from pytest_uv import scheduler
from pytest_uv.scheduler import EnvScheduling, split_workers

STARTUP = 0.5


class Simulation:
    """xdist's session and workers on a virtual clock."""

    def __init__(self, monkeypatch, suites, max_workers, crash=None, reorder=False):
        monkeypatch.setattr(
            scheduler, "time", SimpleNamespace(perf_counter=lambda: self.now)
        )
        self.now = 0.0
        self.events = []
        self.suites = suites
        self.crash = crash
        self.reorder = reorder
        self.ran = {env: Counter() for env in suites}
        self.reports = []
        self.ids = iter(())
        self.crash_delay = 0.05
        self.peak = self.started = self.stopped = 0
        self.session = SimpleNamespace(
            shuttingdown=False,
            shouldstop=False,
            queue=SimpleNamespace(put=None),
            nodemanager=SimpleNamespace(
                setup_node=lambda spec, putevent: Node(self, spec.python),
            ),
            _active_nodes=set(),
            _session=SimpleNamespace(testscollected=0),
        )
        config = SimpleNamespace(
            pluginmanager=SimpleNamespace(getplugin=lambda name: self.session),
            hook=SimpleNamespace(
                pytest_collectreport=lambda report: self.reports.append(report)
            ),
        )
        self.sched = EnvScheduling(config, list(suites), max_workers)
        for env, count in zip(suites, split_workers(max_workers or 0, len(suites))):
            for _ in range(count):
                self.session._active_nodes.add(Node(self, env))

    def at(self, delay, action):
        self.events.append((self.now + delay, action))
        self.events.sort(key=lambda e: e[0])

    def run(self):
        while self.session._active_nodes:
            self.now, action = self.events.pop(0)
            action()
            self.peak = max(self.peak, len(self.session._active_nodes))
        assert self.sched.tests_finished
        return self.now


class Node:
    def __init__(self, sim, python):
        self.sim, self.python = sim, python
        self.gateway = SimpleNamespace(
            id=f"gw{sim.started}", spec=SimpleNamespace(python=python)
        )
        self.tests = None
        self.reverse = sim.reorder and sim.started % 2 == 1
        self.shutting_down = self.dead = False
        self.channel = SimpleNamespace(isclosed=lambda: True)
        self.queue, self.held, self.running = [], [], False
        sim.started += 1
        sim.at(0, lambda: sim.sched.add_node(self))
        sim.at(STARTUP, self.collected)

    def collected(self):
        self.tests = next(self.sim.ids, None) or list(self.sim.suites[self.python])
        if self.reverse:
            self.tests.reverse()
        self.sim.sched.add_node_collection(self, self.tests)
        self.sim.sched.schedule()
        self.advance()

    def send_runtest_some(self, indices):
        if self.dead:
            raise OSError("cannot send (already closed?)")
        self.queue += indices
        self.advance()

    def send_steal(self, indices):
        if self.dead:
            raise OSError("cannot send (already closed?)")
        taken = indices if set(indices) <= set(self.queue) else []
        self.queue = [i for i in self.queue if i not in taken]
        self.sim.at(
            0, lambda: self.sim.sched.remove_pending_tests_from_node(self, taken)
        )

    def ensure_teardown(self):
        self.sim.stopped += 1

    def shutdown(self):
        self.shutting_down = True
        self.sim.at(0, self.advance)

    def advance(self):
        while self.queue and len(self.held) < 2:
            self.held.append(self.queue.pop(0))
        if (
            self.dead
            or self.running
            or self.tests is None
            or self not in self.sim.session._active_nodes
        ):
            return
        if len(self.held) == 2 or (self.held and self.shutting_down):
            self.running = True
            test = self.tests[self.held[0]]
            self.sim.at(self.sim.suites[self.python][test], self.completed)
        elif self.shutting_down and not self.held:
            self.workeroutput = {}
            assert self.sim.sched.remove_node(self) is None
            self.sim.session._active_nodes.remove(self)

    def completed(self):
        index = self.held.pop(0)
        test = self.tests[index]
        self.running = False
        self.sim.ran[self.python][test] += 1
        if test == self.sim.crash:
            self.sim.crash = None
            self.dead = True
            self.sim.at(self.sim.crash_delay, lambda: self.errordown(test))
            return
        duration = self.sim.suites[self.python][test]
        self.sim.sched.mark_test_complete(self, index, duration)
        self.advance()

    def errordown(self, test):
        self.shutting_down = True
        assert self.sim.sched.remove_node(self) == test
        self.sim.session._active_nodes.add(Node(self.sim, self.python))
        self.sim.session._active_nodes.remove(self)


def suite(count, duration=0.1):
    return {f"t{i:04}": duration for i in range(count)}


UNBALANCED = {"a": suite(20), "b": suite(20), "c": suite(400)}


@pytest.mark.parametrize("max_workers", [None, 1, 3, 4, 8, 16])
@pytest.mark.parametrize("reorder", [False, True])
@pytest.mark.parametrize("crash", [None, "t0003", "t0019"])
def test_every_test_runs_once_per_env(monkeypatch, max_workers, reorder, crash):
    suites = {**UNBALANCED, "empty": {}, "one": suite(1)}
    sim = Simulation(monkeypatch, suites, max_workers, crash, reorder)
    sim.run()
    assert sim.ran == {env: Counter(dict.fromkeys(t, 1)) for env, t in suites.items()}
    assert sim.peak <= max(max_workers or 0, len(suites)) + (crash is not None)
    assert sim.session._session.testscollected == 400


def test_workers_move_to_the_heavy_env(monkeypatch):
    sim = Simulation(monkeypatch, UNBALANCED, 4)
    # 44s of tests on 4 workers; staying put would take 20s or more.
    assert sim.run() < 13
    assert sim.peak == 4
    assert sim.stopped >= 2


def test_crash_does_not_stop_workers_from_moving(monkeypatch):
    heavy = {f"heavy{i:03}": 0.1 for i in range(900)}
    suites = {"a": suite(400), "b": suite(400), "c": heavy}
    sim = Simulation(monkeypatch, suites, 3, crash="heavy299")
    sim.run()
    # Three workers, one replacement, and the two freed by a and b.
    assert sim.started >= 6


def test_recall_from_a_worker_that_just_died(monkeypatch):
    sim = Simulation(monkeypatch, {"a": suite(100, 0.01)}, 2, crash="t0010")
    sim.crash_delay = 5
    sim.run()
    assert sim.ran["a"] == Counter(dict.fromkeys(suite(100), 1))


def test_slow_tests_at_the_end_are_shared(monkeypatch):
    slow = {f"slow{i}": 5.0 for i in range(8)}
    sim = Simulation(monkeypatch, {"a": {**suite(300, 0.001), **slow}}, 4)
    assert sim.run() < 17


def test_no_worker_starts_for_little_work(monkeypatch):
    sim = Simulation(monkeypatch, {"a": suite(5), "b": suite(12)}, 2)
    sim.run()
    assert sim.started == 2


def test_without_n_each_env_keeps_one_worker(monkeypatch):
    sim = Simulation(monkeypatch, UNBALANCED, None)
    sim.run()
    assert sim.started == 3


def test_stopped_session_starts_no_workers(monkeypatch):
    sim = Simulation(monkeypatch, UNBALANCED, 4)
    sim.session.shouldstop = "stopping after 1 failures"
    sim.run()
    assert sim.started == 4


def test_modules_stay_on_one_worker(monkeypatch):
    tests = {f"m{m}::t{i:02}": 0.1 for m in range(4) for i in range(25)}
    sim = Simulation(monkeypatch, {"a": tests}, 2)
    seen = {}
    complete = sim.sched.mark_test_complete

    def record(node, index, duration=0):
        seen.setdefault(node.tests[index].partition("::")[0], set()).add(node)
        complete(node, index, duration)

    sim.sched.mark_test_complete = record
    sim.run()
    assert sum(len(nodes) for nodes in seen.values()) <= 5


def test_different_collections_are_an_error(monkeypatch):
    sim = Simulation(monkeypatch, {"a": suite(40)}, 2)
    node = max(sim.session._active_nodes, key=lambda n: n.gateway.id)
    sim.events = [e for e in sim.events if getattr(e[1], "__self__", None) is not node]

    def collect_other():
        node.tests = ["other"]
        sim.sched.add_node_collection(node, node.tests)
        sim.sched.schedule()
        node.advance()

    sim.at(STARTUP, collect_other)
    sim.run()
    assert [r.outcome for r in sim.reports] == ["failed"]
    assert "Different tests were collected" in sim.reports[0].longrepr
    assert sum(sim.ran["a"].values()) == 40


def test_tests_without_a_usable_worker_end_the_run(monkeypatch):
    sim = Simulation(monkeypatch, {"a": suite(40)}, 1, crash="t0003")
    sim.ids = iter([list(suite(40)), ["other"]])
    sim.run()
    assert [r.outcome for r in sim.reports] == ["failed"]


@pytest.mark.parametrize(
    ("total", "envs", "expected"),
    [(0, 2, [1, 1]), (1, 2, [1, 1]), (3, 2, [2, 1]), (9, 2, [5, 4]), (4, 6, [1] * 6)],
)
def test_split_workers(total, envs, expected):
    assert split_workers(total, envs) == expected
