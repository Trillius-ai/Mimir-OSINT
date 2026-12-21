import json
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from osint_mundo import review_cli
from osint_mundo.impact_queue import refresh_impacts
from osint_mundo.reliability import refresh_reliability
from osint_mundo.review_assistant import refresh_assistant
from osint_mundo.review_queue import refresh_queue
from tests.test_phase14a import at
from tests.test_phase16b import A, B, save


def build(root, *rows):
    cache = root / "cache"
    save(root, 0, *rows)
    queue = refresh_queue(cache, at(30))
    impacts = refresh_impacts(cache, queue)
    reliability = refresh_reliability(cache, impacts, [])
    before = deepcopy((queue, reliability))
    result = refresh_assistant(cache, queue, reliability)
    assert (queue, reliability) == before
    assert result == refresh_assistant(cache, queue, reliability)
    assert not result["affects_risk"] and not result["factual_verification"]
    assert result["independent_confirmation"] is None
    target = root / "mimir-assistant.json"
    assert target.stat().st_mode & 0o077 == 0
    assert json.loads(target.read_text()) == result
    assert not (root / "mimir-reviews.json").exists()
    return queue, reliability, result["items"]


def test_transitive_copy_and_disagreement(tmp_path):
    queue, _, items = build(tmp_path, ("x", "Lusa: " + A), ("y", A), ("z", "Lusa: " + B))
    assert items[0]["action"] == "check_disagreement"
    item = next(i for i in items if queue["references"][i["seed"]]["host"] == "z.example")
    assert len(item["checks"]) == 3 and item["groups"] == 1
    assert any("direction" in c["differences"] for c in item["checks"])


def test_no_automatic_votes(tmp_path):
    _, _, items = build(tmp_path, ("x", A), ("y", "Lusa: " + A))
    assert items[0]["action"] == "seek_sources"
    assert items[0]["groups"] == 1


def test_cutoff(tmp_path):
    queue, reliability, _ = build(tmp_path, ("x", A))
    seed = queue["packets"][0]["seed"]
    queue["references"][seed]["available"] = at(31).isoformat()
    with pytest.raises(ValueError):
        refresh_assistant(tmp_path / "cache", queue, reliability)
    reliability["as_of"] = at(32).isoformat()
    with pytest.raises(ValueError):
        refresh_assistant(tmp_path / "cache", queue, reliability)


def test_exclude_stale(tmp_path):
    queue, reliability, items = build(tmp_path, ("x", A), ("y", "Petróleo sobe em Portugal hoje"))
    assert items[0]["action"] == "compare_sources"
    queue["references"][items[0]["checks"][1]["revision"]]["batch_states"] = ["stale"]
    result = refresh_assistant(tmp_path / "cache", queue, reliability)
    assert all(i["action"] != "compare_sources" for i in result["items"])


@pytest.mark.parametrize("confirm", ["", "sim"])
def test_human_review(tmp_path, monkeypatch, confirm):
    queue, _, items = build(tmp_path, ("x", A), ("y", "Petróleo sobe em Portugal hoje"))
    seed = items[0]["seed"]
    answers = iter([A, "a", "x", "sim", "documento x", "a", "y", "sim", "documento y", confirm])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=timezone.utc):
            return at(31)

    monkeypatch.setattr(review_cli, "datetime", Clock)
    review_cli.run(tmp_path)
    review_cli.run(tmp_path, seed[:12])
    target = tmp_path / "mimir-reviews.json"
    if not confirm:
        assert not target.exists()
        return
    assert target.stat().st_mode & 0o077 == 0
    assert list(json.loads(target.read_text())) == [seed]
    cache = tmp_path / "cache"
    impacts = refresh_impacts(cache, queue)
    assert refresh_reliability(cache, impacts, [])["reports"][0]["claim"] == "invalid_review"
    impacts = refresh_impacts(cache, refresh_queue(cache, at(35)))
    reports = refresh_reliability(cache, impacts, [])["reports"]
    assert next(r for r in reports if r["revision"] == seed)["claim"] == "corroborated_by_review"


def test_concurrent_change(tmp_path):
    build(tmp_path, ("x", A))
    data, _ = review_cli._load(tmp_path)
    path = tmp_path / "mimir-reviews.json"
    path.write_text('{"existing": {}}')
    with pytest.raises(ValueError):
        review_cli._save(tmp_path, data, "new", {}, ({}, "absent"))
    assert json.loads(path.read_text()) == {"existing": {}}
    path.write_text("{")
    with pytest.raises(ValueError):
        review_cli.run(tmp_path, data["items"][0]["seed"])
    assert path.read_text() == "{"
