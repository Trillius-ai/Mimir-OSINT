import json

import pytest

from osint_mundo.impact_summary import summarize
from tests.test_phase18a import fixture
from tests.test_phase18b import refresh


def test_aggregate(tmp_path):
    fixture(tmp_path)
    queue, impacts = refresh(tmp_path, 30)
    summary = summarize(queue, impacts)
    assert summary["dossiers"] == summary["unassessed"] == 2
    assert summary["coverage"][0] == dict(minutes=30, observed=1, pending=1, missing=0)
    assert summary["sectors"]["food"] >= 1
    assert sum(r["pending"] for r in summary["coverage"]) == 7
    payload = json.dumps(summary)
    for rev, row in queue["references"].items():
        assert rev not in payload and row["url"] not in payload and row["title"] not in payload
    impacts["reports"].reverse()
    with pytest.raises(ValueError):
        summarize(queue, impacts)


def test_empty(tmp_path):
    fixture(tmp_path)
    summary = summarize(*refresh(tmp_path, 1600))
    assert summary["dossiers"] == 0 and not summary["sectors"]
