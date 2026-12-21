import json

import pytest

from osint_mundo import impact_queue
from osint_mundo.impact_brief import brief
from osint_mundo.review_queue import refresh_queue
from tests.test_phase14a import at
from tests.test_phase18a import fixture


def refresh(root, minute):
    cache = root / "cache"
    queue = refresh_queue(cache, at(minute))
    impact_queue.refresh_impacts(cache, queue)
    target = root / "mimir-impact-briefs.json"
    assert target.stat().st_mode & 0o077 == 0
    return queue, json.loads(target.read_text())


def test_equivalence(tmp_path, monkeypatch):
    path, _, _ = fixture(tmp_path)
    before = path.read_bytes()
    calls = []
    original = impact_queue.graph

    def counted(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(impact_queue, "graph", counted)
    queue, result = refresh(tmp_path, 30)
    assert len(calls) == 1
    assert len(result["reports"]) == len(queue["packets"]) == 2
    for report, packet in zip(result["reports"], queue["packets"]):
        assert report == brief(path, queue["start"], queue["as_of"], packet["seed"], "^IXIC", "^GSPC")
        assert report["claim_confidence"] == "unassessed"
    assert result["coverage"] == dict(observed=1, pending=7, unavailable=0)
    assert path.read_bytes() == before
    assert refresh(tmp_path, 30)[1] == result
    assert refresh(tmp_path, 60)[1]["coverage"]["unavailable"] > 0
    assert refresh(tmp_path, 1600)[1]["reports"] == []


def test_config_and_failure(tmp_path, monkeypatch):
    fixture(tmp_path)
    monkeypatch.setenv("MIMIR_IMPACT_ASSET", "^DJI")
    _, result = refresh(tmp_path, 30)
    assert result["asset"] == "^DJI" and not result["coverage"]["observed"]
    monkeypatch.setenv("MIMIR_IMPACT_ASSET", "^GSPC")
    with pytest.raises(ValueError):
        refresh(tmp_path, 60)
    assert json.loads((tmp_path / "mimir-impact-briefs.json").read_text()) == result
    assert json.loads((tmp_path / "mimir-review-queue.json").read_text())["as_of"] == at(60).isoformat()
