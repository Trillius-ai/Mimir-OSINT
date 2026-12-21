import json
from copy import deepcopy

import pytest

from osint_mundo.history import FORMULA_VERSION, slim_history
from osint_mundo.impact_summary import summarize
from osint_mundo.reliability import LIMIT, refresh_reliability
from tests.test_phase14a import at
from tests.test_phase18a import fixture
from tests.test_phase18b import refresh


def point(minute, value):
    time = at(minute).isoformat()
    return dict(cycle=time, t=time, index=value, coverage=100, stale=[], v=FORMULA_VERSION)


def setup_case(root):
    _, rev, review = fixture(root)
    queue, impacts = refresh(root, 30)
    return rev, review, queue, impacts, [point(0, 40), point(30, 43)]


def read(root, rev, impacts, points):
    result = refresh_reliability(root / "cache", impacts, points)
    target = root / "mimir-reliability.json"
    assert target.stat().st_mode & 0o077 == 0
    assert json.loads(target.read_text()) == result
    assert not any(result[k] for k in ("affects_risk", "factual_verification", "causal_attribution"))
    assert "example.org" not in target.read_text()
    return next(row for row in result["reports"] if row["revision"] == rev)


def test_review_does_not_change_risk_or_public_summary(tmp_path):
    rev, review, queue, impacts, points = setup_case(tmp_path)
    original = deepcopy((impacts, points))
    public = summarize(queue, impacts)
    row = read(tmp_path, rev, impacts, points)
    assert row["claim"] == "unreviewed"
    assert row["general"]["windows"][0]["status"] == "insufficient_evidence"
    (tmp_path / "mimir-reviews.json").write_text(json.dumps({rev: review}))
    row = read(tmp_path, rev, impacts, points)
    assert row == read(tmp_path, rev, impacts, points)
    assert row["claim"] == "corroborated_by_review"
    first, second, *_ = row["general"]["windows"]
    assert first["spread_pp"] == -1 and first["index_delta"] == 3
    assert first["status"] == "reviewed_context"
    assert second["market_status"] == "pending" and "index_delta" not in second
    assert row["specific"][0]["windows"][0]["status"] == "market_unavailable"
    assert (impacts, points) == original
    assert public == summarize(queue, impacts)
    assert "cycle" not in slim_history(points)[0]


@pytest.mark.parametrize("change", [dict(coverage=90), dict(stale=["markets"]), dict(provisional=True),
                                    dict(index=True), dict(index=float("nan")), dict(v=0),
                                    dict(cycle=None), dict(cycle=at(31).isoformat())])
def test_unusable_risk(tmp_path, change):
    rev, _, _, impacts, points = setup_case(tmp_path)
    points[1].update(change)
    first = read(tmp_path, rev, impacts, points)["general"]["windows"][0]
    assert first["status"] == "risk_unavailable" and "index_delta" not in first


def test_private_review_failures(tmp_path):
    rev, review, _, impacts, points = setup_case(tmp_path)
    path = tmp_path / "mimir-reviews.json"
    for raw in ("{", " " * (LIMIT + 1), "[]"):
        path.write_text(raw)
        assert read(tmp_path, rev, impacts, points)["claim"] == "unreviewed"
    review["evidence"][1]["stance"] = "opposes"
    path.write_text(json.dumps({rev: review}))
    assert read(tmp_path, rev, impacts, points)["claim"] == "conflicting"
    review["reviewed_at"] = at(31).isoformat()
    path.write_text(json.dumps({rev: review}))
    assert read(tmp_path, rev, impacts, points)["claim"] == "invalid_review"
