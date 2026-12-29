"""Fase 34: fiabilidade, calibração empírica e resolução arquivada."""
from datetime import datetime, timedelta, timezone

from osint_mundo import forecast
from osint_mundo.forecast_eval import calibration, daily_index_prior
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.rss_quota import compute_rss_quota

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
DEGRADED = {"provisional": True, "coverage": 96.2, "stale": ["news"],
            "carried": [], "unavailable": [], "degraded": {"news": 0.25}}


def _state(**changes):
    state = {
        "forecast_observations": [],
        "tension": {"detail": {"war_escalation": 1, "war24_events": 100,
                               "markets_drawdown": 20, "news_share30": 10,
                               "gdelt_age_hours": 200, "gdelt_weight_factor": 0.25}},
        "composite": {"hot": 2}, "signal_series": [{"oil": 70}],
        "backfill": {"m6_per_day": 0.367, "days": 180, "window_days": 180,
                     "m6_total": 66, "daily": [{"m6": 1 if i % 7 == 0 and i < 147 else 0}
                                               for i in range(175)]},
    }
    state.update(changes)
    return state


def _run(state, monkeypatch, now=NOW, index=45):
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(now, index, [], [], [{"country": "Xland"}] * 18,
                              DEGRADED, quake_complete=True)
    return {f["id"].split("-")[0]: f for f in state.get("forecasts") or []}


def test_shrinkage_and_empirical_baseline_nonoverlap_only(monkeypatch):
    prior = []
    for i, outcome in enumerate([0, 0, 1]):
        start = NOW - timedelta(days=28 - i * 7)
        prior.append({"id": f"drawdown7-prior{i}", "created": start.isoformat(),
                      "resolve_at": (start + timedelta(days=7)).isoformat(),
                      "resolved_at": (start + timedelta(days=7)).isoformat(),
                      "outcome": outcome, "prob": .5, "baseline": .2,
                      "horizon_days": 7, "model_version": 2,
                      "formula_version": FORMULA_VERSION, "question": "x?"})
    # Sobreposta à primeira: não entra no prior (evita contar 7x a mesma semana).
    prior.append({**prior[0], "id": "drawdown7-overlap", "outcome": 1})
    issued = _run(_state(forecasts=prior), monkeypatch)
    f = issued["drawdown7"]
    assert f["features"]["prior_nonoverlap_n"] == 3
    assert f["features"]["prior_nonoverlap_yes"] == 1
    assert f["baseline"] == round((1 + .2 * 20) / 23, 4)
    assert f["features"]["raw_probability"] == 0.75
    assert f["prob"] == round(.5 * .75 + .5 * f["baseline"], 3)


def test_sismo_empirical_windows_below_poisson(monkeypatch):
    issued = _run(_state(), monkeypatch)
    f = issued["sismo7"]
    assert f["features"]["empirical_windows_n"] == 25
    assert f["features"]["empirical_windows_yes"] == 21
    assert f["features"]["raw_probability"] == 0.923
    assert f["baseline"] < f["features"]["raw_probability"]
    assert f["baseline"] < f["prob"] < f["features"]["raw_probability"]


def test_daily_prior_accepts_declared_degraded_only():
    rows = []
    for i in range(8):
        rows.append({"t": (NOW - timedelta(days=8 - i)).isoformat(),
                     "index": None, "index_observed": 60 if i < 4 else 40,
                     "v": FORMULA_VERSION, "coverage": 96.2,
                     "stale": ["news"], "unavailable": [], "provisional": True})
    assert daily_index_prior(rows, NOW, FORMULA_VERSION) == [60] * 4 + [40] * 4
    rows[0]["unavailable"] = ["markets"]
    assert len(daily_index_prior(rows, NOW, FORMULA_VERSION)) == 7


def test_archived_resolution_after_downtime_and_eval_accepts(monkeypatch):
    due = NOW - timedelta(days=2)
    old = {"id": "drawdown7-2026-12-20", "created": (due - timedelta(days=7)).isoformat(),
           "resolve_at": due.isoformat(), "horizon_days": 7, "outcome": None,
           "prob": .4, "baseline": .2, "model_version": 3,
           "formula_version": FORMULA_VERSION, "question": "Drawdown?"}
    obs = {"t": (due + timedelta(hours=3)).isoformat(), "v": FORMULA_VERSION,
           "index_observed": 45, "markets_drawdown": 16.0, "coverage": 96.2,
           "stale": ["news"], "unavailable": [], "countries": {}}
    state = _state(forecasts=[old], forecast_observations=[obs])
    _run(state, monkeypatch)
    assert old["outcome"] == 1
    assert old["resolution_observation_lag_hours"] == 3.0
    result = calibration([old], as_of=NOW)
    assert result["evaluation_version"] == 9
    assert result["cohorts"][0]["resolved"] == 1
    old["resolution_observation_at"] = (due + timedelta(hours=13)).isoformat()
    assert calibration([old], as_of=NOW)["cohorts"][0]["invalid"] == 1


def test_no_archived_observation_indeterminate_after_72h(monkeypatch):
    due = NOW - timedelta(days=4)
    old = {"id": "guerra7-2026-12-18", "created": (due - timedelta(days=7)).isoformat(),
           "resolve_at": due.isoformat(), "horizon_days": 7, "outcome": None,
           "war_from": 100, "prob": .3, "baseline": .3, "model_version": 3,
           "formula_version": FORMULA_VERSION, "question": "Guerra?"}
    state = _state(forecasts=[old])
    _run(state, monkeypatch)
    assert old["outcome"] is None and old["indeterminate"] is True
    assert "±12h" in old["resolution_reason"]


def test_rss_near_duplicate_diagnostic_does_not_change_share():
    rows = [
        {"title": "Ukraine forces strike Russian oil depot overnight",
         "domain": "a.example", "cat": "Conflito", "collector": "rss"},
        {"title": "Ukraine forces strike Russian oil depot overnight!",
         "domain": "b.example", "cat": "Conflito", "collector": "rss"},
        {"title": "Local festival opens in Lisbon this weekend",
         "domain": "c.example", "cat": "Geral", "collector": "rss"},
    ] + [{"title": f"Distinct story number {i} about topic {i}",
          "domain": f"d{i}.example", "cat": "Geral", "collector": "rss"}
         for i in range(20)]
    q = compute_rss_quota(rows, 11, 8, 3, 0, NOW.timestamp())
    assert q["denominator"] == 23
    assert q["near_duplicate_copies"] >= 1
    assert q["effective_denominator"] == q["denominator"] - q["near_duplicate_copies"]
    assert q["share"] == round(2 / 23 * 100, 2)
