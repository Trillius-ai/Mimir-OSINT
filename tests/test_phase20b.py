import threading

from osint_mundo import maturity_summary as ms
from tests.test_phase19b import at, build


def test_private_summary(tmp_path):
    path = build(tmp_path)
    before = path.read_bytes()
    data = ms.summary(tmp_path / "cache", at(30))
    assert set(data) == {"as_of", "days", "groups", "levels", "coverage"}
    assert data["groups"] == sum(data["levels"].values()) == 4
    assert data["levels"]["evaluating"] == 1
    assert data["levels"]["insufficient"] == 3
    assert path.read_bytes() == before


def test_window_fallback(tmp_path, monkeypatch):
    build(tmp_path)
    original = ms.compare
    calls = []

    def bounded(*args):
        calls.append(args)
        if len(calls) == 1:
            raise ValueError("too many revisions, narrow the window")
        return original(*args)

    monkeypatch.setattr(ms, "compare", bounded)
    assert ms.summary(tmp_path / "cache", at(30))["days"] == 90


def test_scheduler(monkeypatch):
    tasks = []
    state = {}
    monkeypatch.setattr(ms, "_guard", threading.Lock())
    monkeypatch.setattr(ms, "_next", 0)
    monkeypatch.setattr(ms, "state", state)

    class Worker:
        def __init__(self, target, args, **kwargs):
            self.task = lambda: target(*args)

        def start(self):
            tasks.append(self.task)

    monkeypatch.setattr(ms.threading, "Thread", Worker)
    monkeypatch.setattr(ms, "_validated_once", True)
    monkeypatch.setattr(ms, "summary", lambda *_: {"as_of": "2026-12-21T00:00:00+00:00", "days": 120, "groups": 0, "levels": {k: 0 for k in ms.LEVELS}})
    ms.schedule("cache")
    ms.schedule("cache")
    assert len(tasks) == 1
    tasks[0]()
    ms.schedule("cache")
    assert len(tasks) == 1 and state["maturity_summary"]["groups"] == 0
    monkeypatch.setattr(ms, "_next", 0)

    def fail(*args):
        raise ValueError("archive unavailable")

    monkeypatch.setattr(ms, "summary", fail)
    ms.schedule("cache")
    tasks[1]()
    assert state["maturity_summary"]["as_of"].startswith("2026-12-21") and not ms._guard.locked()
