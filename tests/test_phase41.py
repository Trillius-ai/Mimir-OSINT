import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from osint_mundo.historical_backfill import (  # noqa: E402
    empirical_session_baseline,
    session_series_walk_forward,
    summarize,
    update_historical_backfill,
)
from osint_mundo.historical_import import HistoricalImporter, coverage  # noqa: E402


def _sessions(n=80, start=date(2026, 1, 5)):
    rows, day, value = [], start, 100.0
    while len(rows) < n:
        if day.weekday() < 5:
            value *= 1.01 if len(rows) % 7 == 0 else 0.999
            rows.append({"date": day.isoformat(), "value": round(value, 4),
                         "complete": True,
                         "available_at": day.isoformat() + "T23:59:59+00:00",
                         "provenance_url": "https://example.test/chart"})
        day += timedelta(days=1)
    return rows


def test_session_outcome_resolves_five_sessions_not_calendar():
    result = session_series_walk_forward(
        "petroleo7", _sessions(), 5,
        lambda values: (0.4, 0.3, {"history_sessions": len(values)}),
        lambda future, history: int(future[-1] > 1.03 * history[-1]),
        min_history_sessions=30)
    issued = [r for r in result["rows"] if r["status"] == "issued"]
    assert issued and all(r["outcome"] in (0, 1) for r in issued[:-1])
    assert all(r["horizon_sessions"] == 5 for r in issued)
    assert all(r["future_sessions_n"] == 5 for r in issued[:-1])
    assert result["summary"]["log_loss"] is not None
    assert result["summary"]["baseline_log_loss"] is not None


def test_coverage_clipped_and_sessions_denominator():
    start, end = date(2025, 12, 30), date(2026, 1, 31)
    daily = [{"date": "2025-12-30"}, {"date": "2025-12-31"}]
    rows = coverage(daily, start, end)
    assert rows[0] == {"month": "2025-12", "unit": "calendar_days",
                       "expected_days": 2, "observed_days": 2,
                       "complete": True}
    sessions = coverage(_sessions(10), date(2026, 1, 5), date(2026, 1, 16),
                        unit="sessions")
    assert sessions[0]["expected_weekdays"] == 10
    assert sessions[0]["observed_sessions"] == 10
    assert sessions[0]["complete"] is None  # feriados desconhecidos


def test_empirical_baseline_only_past_windows():
    values = [100.0] * 40 + [110.0] * 10
    baseline, features = empirical_session_baseline(
        values, lambda future, history: int(future[-1] > 1.03 * history[-1]),
        prior=0.3)
    assert features["baseline_windows_n"] == 9
    assert 0.03 < baseline < 0.97


def test_summarize_log_loss_delta():
    summary = summarize([
        {"outcome": 1, "prob": 0.8, "baseline": 0.5},
        {"outcome": 0, "prob": 0.2, "baseline": 0.5}])
    assert summary["log_loss"] < summary["baseline_log_loss"]
    assert summary["log_loss_delta"] < 0


def test_importer_v3_wti_provenance_hash_usgs_revisions():
    calls = []

    def fake_json(url, timeout=45):
        calls.append(url)
        if "earthquake" in url:
            return {"metadata": {"generated": 123}, "features": [{
                "id": "ev1", "properties": {
                    "time": 1767225600000, "updated": 1768000000000,
                    "mag": 6.2, "status": "reviewed",
                    "url": "https://earthquake.usgs.gov/ev1"}}]}
        if "finance" in url:
            return {"chart": {"result": [{
                "meta": {"symbol": "CL=F", "currency": "USD"},
                "timestamp": [1735689600],
                "indicators": {"quote": [{"close": [70.0]}]}}]}}
        return {"catalogVersion": "2026.1", "vulnerabilities": []}

    def fake_text(url, timeout=45):
        calls.append(url)
        return "2026;1;2;3;4\n"

    importer = HistoricalImporter({}, fake_json, fake_text,
                                  sleep=lambda _: None, clock=lambda: 1000.0)
    state = importer.step(datetime(2026, 12, 29, tzinfo=timezone.utc),
                          max_requests=8)  # fase44: WTI e o 5.o pedido
    assert any("CL%3DF" in url for url in calls)
    assert not any("BZ%3DF" in url for url in calls)
    wti = state["sources"]["markets_wti"]
    assert wti["unit"] == "sessions" and wti["schema_version"] == 3
    assert wti["provenance"]["url"].endswith("CL%3DF?range=1y&interval=1d")
    assert len(wti["provenance"]["dataset_hash"]) == 64
    usgs = state["sources"]["usgs_m6"]
    assert usgs["events"][0]["updated_at"] > usgs["events"][0]["event_at"]
    assert usgs["provenance"]["revision_history_complete"] is False
    assert usgs["provenance"]["dataset_hash"]


def test_update_markets_aligned_metadata_and_logloss():
    sessions = _sessions(120)
    state = {"historical_import": {"status": "running", "sources": {
        "markets_wti": {"status": "complete", "unit": "sessions",
                        "observed_days": len(sessions), "expected_days": 130,
                        "daily": [{"date": r["date"], "close": r["value"],
                                   "available_at": r["available_at"],
                                   "provenance_url": r["provenance_url"]}
                                  for r in sessions],
                        "provenance": {"url": "https://example.test/wti",
                                       "dataset_hash": "x" * 64}}}}}
    result = update_historical_backfill(
        state, datetime(2026, 12, 29, tzinfo=timezone.utc))
    cohort = result["cohorts"]["petroleo7"]
    assert cohort["unit"] == "sessions" and cohort["horizon_sessions"] == 5
    assert cohort["alignment"] == "same_question_session_horizon"
    assert cohort["summary"]["resolved"] > 0
    assert cohort["summary"]["log_loss"] is not None
    assert result["import_coverage"]["markets_wti"]["unit"] == "sessions"
    assert result["version"] == 3 and not result["validated"]
