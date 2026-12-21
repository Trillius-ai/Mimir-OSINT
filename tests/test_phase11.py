"""Phase 11: simulated alerts never deliver; unknown is not clear."""
from osint_mundo.simulated_alerts import evaluate, update_simulated_alerts

BASE = {"quality": {"coverage": 100, "stale": [], "provisional": False},
        "tension": {"index": 45}, "ipma": [], "quakes": [], "alerts": [],
        "news": [{"title": "Lisboa recebe festival"}],
        "markets": [{"name": n, "close": 100, "open": 100}
                    for n in ("S&P 500", "Nasdaq", "Petróleo WTI")]
                   + [{"name": "VIX", "close": 18, "open": 18}]}


def test_clear_state_full_coverage_no_delivery():
    out = update_simulated_alerts(BASE, observed="2026-12-21T00:00:00+00:00")
    assert out["mode"] == "simulated" and out["delivery_enabled"] is False
    assert out["coverage"] == {"evaluable": 8, "total": 8, "pct": 100, "unknown": []}
    assert not out["events"]


def test_thresholds_would_fire_and_transition_only():
    state = {**BASE, "tension": {"index": 80},
             "ipma": [{"level": "red", "area": "LIS"}],
             "quakes": [{"mag": 5.4, "lat": 38.7, "lon": -27.2}],
             "alerts": [{"level": "Orange", "title": "Flood in Portugal",
                         "lat": 39, "lon": -8}],
             "news": [{"title": "Tempestade atinge Lisboa"}],
             "markets": [{"name": "S&P 500", "close": 96, "open": 100},
                         {"name": "Nasdaq", "close": 100, "open": 100},
                         {"name": "Petróleo WTI", "close": 109, "open": 100},
                         {"name": "VIX", "close": 36, "open": 20}]}
    first = update_simulated_alerts(state, observed="t1")
    assert len(first["events"]) == 8
    again = update_simulated_alerts(state, first, observed="t2")
    assert len(again["events"]) == 8  # no repeats within an episode
    cleared = update_simulated_alerts(BASE, again, observed="t3")
    assert [e["status"] for e in cleared["events"][-8:]] == ["cleared"] * 8


def test_missing_and_stale_are_unknown_and_preserve_episode():
    fired = update_simulated_alerts({**BASE, "tension": {"index": 90}}, observed="t1")
    unknown_state = {"quality": {"coverage": 70, "stale": ["markets", "news"],
                                 "provisional": True}}
    out = update_simulated_alerts(unknown_state, fired, observed="t2")
    assert out["coverage"]["evaluable"] == 0
    assert out["active"]["tension"] is True  # unknown does not clear
    assert len(out["events"]) == 1
    assert evaluate({})["ipma"][0] is None
