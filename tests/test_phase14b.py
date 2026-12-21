import json
import sys

import pytest

from osint_mundo.market_model import _estimate, analyse, main
from tests.test_phase14a import add, at


def run(key, minute=60):
    return analyse(*key, "^IXIC", "^GSPC", at(minute).isoformat())


def test_known_fit_no_hindsight(tmp_path):
    for day in range(3, 33):
        t = -1440 * day
        x = day % 5 - 2
        add(tmp_path, t, title="Old")
        add(tmp_path, t + 60, 101 + 2 * x, 100 + x, title="Old")
    add(tmp_path, -1440, 100, 100, title="Old")
    add(tmp_path, -1380, 300, 103, title="Old")
    add(tmp_path, -60, 80, 100, title="Prior")
    key = add(tmp_path, 0)
    add(tmp_path, 60, 105, 101, title="Another")
    add(tmp_path, 90, 800, 110, title="Future")
    before = key[0].read_bytes()
    result = run(key)
    assert key[0].read_bytes() == before
    row = result["windows"][1]
    assert row["prior"]["asset_pct"] == 25
    model = row["model"]
    assert model["status"] == "estimated" and model["n"] == 30
    assert model["beta"] == pytest.approx(2)
    assert model["alpha_pct"] == pytest.approx(1)
    assert model["expected_pct"] == 3 and model["abnormal_pp"] == 2
    assert model["extrapolated"] is False
    assert result["causal_attribution"] is False
    assert [r["title"] for r in result["contemporaneous"]["revisions"]] == ["Prior", "Another"]
    assert result["windows"][2]["model"]["status"] == "pending"


def test_short_and_missing(tmp_path):
    key = add(tmp_path, 0)
    add(tmp_path, 60, 103, 101)
    windows = run(key)["windows"]
    assert windows[0]["model"]["status"] == "no_aligned_quotes"
    assert windows[1]["model"] == {"n": 0, "minimum": 30, "status": "insufficient_history"}
    assert windows[1]["post"]["spread_pp"] == 2
    assert windows[1]["prior"]["status"] == "no_baseline"


def test_minimum_and_flat():
    sample = [(0, 1, str(i)) for i in range(30)]
    assert _estimate(sample[:-1], {})["status"] == "insufficient_history"
    assert _estimate(sample, {})["status"] == "flat_benchmark"
    sample[0] = (1, 2, "0")
    assert _estimate(sample, {"asset_pct": 5, "benchmark_pct": 3})["extrapolated"]


def test_late_context_and_revision(tmp_path):
    key = add(tmp_path, 0)
    add(tmp_path, 30, delay=1, title="Revision")
    assert not run(key, 30)["contemporaneous"]["revisions"]
    item, = run(key, 31)["contemporaneous"]["revisions"]
    assert item["same_article"] and item["offset_minutes"] == 31


def test_missing_metadata_excluded(tmp_path):
    add(tmp_path, -4320, currency="EUR", title="Prior")
    add(tmp_path, -4260, currency="EUR", title="Prior")
    key = add(tmp_path, 0)
    add(tmp_path, 60, 108, 102)
    assert run(key)["windows"][1]["model"]["n"] == 0


def test_cli(tmp_path, monkeypatch, capsys):
    path, rev = add(tmp_path, 0)
    monkeypatch.setattr(sys, "argv", ["cli", str(path), "--revision", rev, "--asset", "^IXIC",
                                      "--benchmark", "^GSPC", "--as-of", at(0).isoformat()])
    main()
    assert json.loads(capsys.readouterr().out)["windows"][0]["model"]["status"] == "pending"
    with pytest.raises(ValueError):
        analyse(path, rev, "X", "X", at(30).isoformat())
