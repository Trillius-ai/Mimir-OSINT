import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from osint_mundo.historical_backfill import (  # noqa: E402
    SOURCE_FEASIBILITY,
    daily_series_walk_forward,
    observation,
    source_rating_as_of,
    usable_for_feature,
    walk_forward,
)


def test_future_revision_not_usable_for_feature():
    obs = observation("usgs", "2026-01-01T00:00:00+00:00",
                      "2026-02-01T00:00:00+00:00", 6.1)
    assert not usable_for_feature(obs, "2026-01-15T00:00:00+00:00")
    assert usable_for_feature(obs, "2026-02-02T00:00:00+00:00")
    assert observation("x", "2026-01-02T00:00:00+00:00",
                       "2026-01-01T00:00:00+00:00", 1) is None


def test_walk_forward_history_excludes_future_and_outcome_separate():
    obs = [observation("gdelt", f"2026-01-0{d}T00:00:00+00:00",
                       f"2026-01-0{d}T01:00:00+00:00", d)
           for d in range(1, 9)]
    seen = []

    def feature(history, issued):
        seen.append([o["value"] for o in history])
        return 0.4, 0.3, {"n": len(history)}

    def outcome(future, issued, deadline):
        return int(any(o["value"] > 6 for o in future)), "2026-01-09T00:00:00+00:00", None

    result = walk_forward("quota", obs, ["2026-01-03T02:00:00+00:00"], 7,
                          feature, outcome)
    assert seen == [[1, 2, 3]]
    row = result["rows"][0]
    assert row["outcome"] == 1 and row["cohort_kind"] == "backfill_walk_forward"
    assert row["history_max_available_at"] <= row["created"]


def test_daily_walk_forward_nonoverlap_and_incomplete_indeterminate():
    start = date(2026, 1, 1)
    daily = [{"date": (start + timedelta(days=i)).isoformat(),
              "value": 1 if i % 10 == 0 else 0,
              "complete": i < 45} for i in range(50)]
    result = daily_series_walk_forward(
        "sismo7", daily, 7,
        lambda values: (0.5, 0.4, {"history_days": len(values)}),
        lambda future: int(sum(future) > 0), min_history_days=30)
    issued = [r for r in result["rows"] if r["status"] == "issued"]
    assert issued and all(r["features"]["history_days"] >= 30 for r in issued)
    assert result["summary"]["validated"] is False
    assert any(r["outcome"] is None for r in issued)  # cobertura incompleta


def test_source_rating_as_of_excludes_future_factcheck():
    rows = [{"source": "bbc.com", "topic": "conflict",
             "claim_at": "2026-01-01T00:00:00+00:00",
             "adjudicated_at": "2026-03-01T00:00:00+00:00",
             "outcome": "inaccurate"}]
    early = source_rating_as_of(rows, "2026-02-01T00:00:00+00:00")
    late = source_rating_as_of(rows, "2026-04-01T00:00:00+00:00")
    assert early["denominators"]["resolved_n"] == 0
    assert early["denominators"]["future_adjudication"] == 1
    assert late["sources"][0]["accuracy_raw"] == 0
    assert late["sources"][0]["state"] == "insuficiente"


def test_feasibility_matrix_covers_requested_sources():
    assert {"headline_archive_local", "gdelt_doc", "ucdp_candidate",
            "usgs_fdsn", "markets_yahoo", "omie_day_ahead",
            "fact_check"} <= set(SOURCE_FEASIBILITY)


def test_update_from_existing_180d_snapshot_separate_cohorts():
    from datetime import datetime, timezone

    from osint_mundo.historical_backfill import update_historical_backfill
    start = date(2026, 7, 1)
    daily = [{"date": (start + timedelta(days=i)).isoformat(),
              "m6": 1 if i % 3 == 0 else 0,
              "kev": 1 if i % 5 == 0 else 0}
             for i in range(0, 180, 2)]  # sparse: dias em falta = 0 na janela
    state = {"backfill": {"from": "2026-07-01", "to": "2026-12-27",
                          "window_days": 180, "fetched_at": "2026-12-28T00:00:00+00:00",
                          "daily": daily}}
    result = update_historical_backfill(state, datetime(2026, 12, 29, tzinfo=timezone.utc))
    assert state["historical_backfill"] is result
    assert result["shadow"] and not result["validated"] and not result["alerts"]
    assert result["denominators"]["daily_n"] == 180
    assert result["cohorts"]["sismo7"]["summary"]["resolved"] >= 15
    assert result["cohorts"]["sismo7"]["rows"][0]["cohort_kind"] == "backfill_walk_forward"
    assert result["source_rating_as_of"]["denominators"]["resolved_n"] == 0


def test_importer_spacing_cache_resume_and_429_stop():
    from datetime import datetime, timezone
    from urllib.error import HTTPError

    from osint_mundo.historical_import import HistoricalImporter
    sleeps, calls = [], []

    def fake_json(url, timeout=45):
        calls.append(url)
        if "earthquake" in url:
            return {"features": []}
        if "finance" in url:
            return {"chart": {"result": [{"timestamp": [1735689600],
                    "indicators": {"quote": [{"close": [100.0]}]}}]}}
        return {"vulnerabilities": []}

    def fake_text(url, timeout=45):
        calls.append(url)
        raise HTTPError(url, 429, "rate", {"Retry-After": "120"}, None)

    importer = HistoricalImporter({}, fake_json, fake_text,
                                  sleep=sleeps.append, clock=lambda: 1000.0)
    state = importer.step(datetime(2026, 12, 29, tzinfo=timezone.utc),
                          max_requests=8)
    # Fase 44: 10 activos de mercado; 8 pedidos nao chegam ao OMIE.
    assert state["status"] == "running" and importer.requests == 8
    importer = HistoricalImporter(state, fake_json, fake_text,
                                  sleep=sleeps.append, clock=lambda: 1000.0)
    state = importer.step(datetime(2026, 12, 29, tzinfo=timezone.utc),
                          max_requests=8)
    assert state["status"] == "rate_limited" and state["retry_at"] == 1120.0
    assert sleeps and all(gap == 2.0 for gap in sleeps)
    assert state["sources"]["usgs_m6"]["status"] == "complete"
    assert state["sources"]["omie_pt"]["cursor"] == "2025-12-30"
    # Resume antes retry: zero pedidos novos; cache concluida preservada.
    calls.clear()
    again = HistoricalImporter(state, fake_json, fake_text,
                               sleep=sleeps.append, clock=lambda: 1001.0)
    assert again.step(datetime(2026, 12, 29, tzinfo=timezone.utc))["status"] == "rate_limited_wait"
    assert calls == []
