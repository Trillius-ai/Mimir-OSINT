import copy
import threading

from osint_mundo import maturity_summary as ms
from osint_mundo.deploy_validation import validate
from tests.test_phase19b import at, build


def _data(tmp_path):
    build(tmp_path)
    return ms.summary(tmp_path / "cache", at(30))


def test_valid_summary_passes_deterministically(tmp_path):
    data = _data(tmp_path)
    result = validate(data, copy.deepcopy(data))
    assert result == {"status": "passed", "checks": 12, "failures": []}


def test_inconsistencies_are_codes_only(tmp_path):
    data = _data(tmp_path)
    data["levels"]["insufficient"] += 1
    data["coverage"]["matched_pairs"] = data["coverage"]["observed_events"] + 1
    data["title"] = "private"
    result = validate(data, {})
    assert result["status"] == "failed"
    assert {"levels", "coverage_order", "privacy", "deterministic"} <= set(result["failures"])
    assert "private" not in str(result)


def test_refresh_publishes_validation_and_keeps_previous_on_failure(tmp_path, monkeypatch):
    data = _data(tmp_path)
    state = {}
    monkeypatch.setattr(ms, "_guard", threading.Lock())
    monkeypatch.setattr(ms, "_next", 0)
    monkeypatch.setattr(ms, "_validated_once", False)
    monkeypatch.setattr(ms, "state", state)
    monkeypatch.setattr(ms, "summary", lambda *_: copy.deepcopy(data))
    assert ms._guard.acquire(blocking=False)
    ms._refresh("cache")
    published = state["maturity_summary"]
    assert published["validation"]["status"] == "passed"
    assert published["validation"]["checks"] == 12

    broken = copy.deepcopy(data)
    broken["groups"] += 1
    monkeypatch.setattr(ms, "summary", lambda *_: copy.deepcopy(broken))
    assert ms._guard.acquire(blocking=False)
    ms._refresh("cache")
    assert state["maturity_summary"] is published
    assert not ms._guard.locked()
