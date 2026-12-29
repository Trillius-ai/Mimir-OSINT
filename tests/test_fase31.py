"""Fase 31: alternativa GDELT sem registo (RSS + UCDP mensal)."""
from datetime import datetime, timedelta, timezone

from osint_mundo import forecast
from osint_mundo.forecast_eval import model_version_for
from osint_mundo.rss_quota import compute_rss_quota, rss_quota_fresh
from osint_mundo.ucdp import collect_ucdp, discover_candidate_url, parse_candidate_csv

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


def _rows():
    rows = []
    for i in range(30):
        rows.append({"title": f"Story {i}", "domain": f"d{i % 5}.example",
                     "cat": "Conflito" if i < 9 else "Geral", "collector": "rss"})
    rows.append({"title": " story 0 ", "domain": "other.example",
                 "cat": "Conflito", "collector": "rss"})  # cópia exacta
    rows.append({"title": "GDELT only", "domain": "x.example",
                 "cat": "Conflito", "collector": "gdelt"})
    return rows


def test_rss_quota_dedupe_denominator_domains():
    q = compute_rss_quota(_rows(), 11, 8, 2, 1, NOW.timestamp())
    assert q["share"] == 30.0 and q["conflict_n"] == 9 and q["denominator"] == 30
    assert q["domains"] == 5 and q["duplicate_copies"] == 1
    assert q["top_domain_share"] == 0.2 and q["sufficient"] is True
    assert rss_quota_fresh(q, NOW.timestamp()) is True
    assert rss_quota_fresh(q, NOW.timestamp() + 7 * 3600) is False


def test_rss_quota_insufficient_is_none_never_zero():
    q = compute_rss_quota(_rows()[:5], 11, 1, 0, 0, NOW.timestamp())
    assert q["share"] is None and q["sufficient"] is False
    assert compute_rss_quota([], 0, 0, 0, 0, NOW.timestamp())["denominator"] is None


def test_ucdp_discovery_parse_lag_and_cache():
    html = ('<a href="/downloads/candidateged/GEDEvent_v26_0_9.csv">old</a>'
            '<a href="candidateged/GEDEvent_v26_0_10.csv">new</a>')
    url, version = discover_candidate_url(html)
    assert url.endswith("GEDEvent_v26_0_10.csv") and version == "26.0.10"
    csv_text = ("id,country,best,date_start,date_end\n"
                "1,Ukraine,3,2026-10-01,2026-10-01\n"
                "2,Sudan,2,2026-10-31,2026-10-31\n")
    parsed = parse_candidate_csv(csv_text, version, NOW.isoformat())
    assert parsed["events_n"] == 2 and parsed["deaths_best"] == 5
    assert parsed["countries_n"] == 2 and parsed["lag_days"] == 58
    calls = []
    def fetch(u, timeout=None):
        calls.append(u)
        return html if u.endswith("/downloads/") else csv_text
    errors = []
    result = collect_ucdp(None, fetch, NOW.timestamp(), errors)
    assert result["version"] == "26.0.10" and errors == []
    calls.clear()
    assert collect_ucdp(result, fetch, NOW.timestamp() + 86400, errors) == result
    assert calls == []  # cache 7 dias, sem pedidos repetidos


def _state(rss_share=20.0):
    return {
        "forecast_observations": [],
        "tension": {"detail": {"war_escalation": 1, "war24_events": 10,
                               "markets_drawdown": 5, "news_share30": 10,
                               "gdelt_age_hours": 200, "gdelt_weight_factor": 0.25}},
        "composite": {"hot": 0}, "signal_series": [{"oil": 70}],
        "rss_quota": {"share": rss_share, "conflict_n": 10, "denominator": 50,
                      "domains": 6, "top_domain_share": 0.3, "duplicate_copies": 2,
                      "feeds_attempted": 11, "feeds_ok": 8, "feeds_empty": 2,
                      "feeds_error": 1, "sufficient": True,
                      "fetched_at": NOW.isoformat(), "method": "rss_unique_titles_24h_v1"},
        "ucdp_candidate": {"version": "26.0.10", "events_n": 1000,
                           "events_per_day": 32.258, "deaths_best": 2000,
                           "countries_n": 40, "period_from": "2026-10-01",
                           "period_to": "2026-10-31", "lag_days": 58,
                           "fetched_at": NOW.isoformat()},
    }


def test_quotarss7_issues_with_ucdp_context_and_no_quota30(monkeypatch):
    state = _state()
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(NOW, 46, [], [], [], {"provisional": True, "coverage": 96.2,
                              "stale": ["news"], "unavailable": [], "degraded": {"news": 0.25}},
                              quake_complete=True)
    issued = {f["id"].split("-")[0]: f for f in state["forecasts"]}
    assert "quota30" not in issued
    q = issued["quotarss7"]
    assert q["prob"] == q["baseline"] == 0.3 and q["model_version"] == 2
    assert model_version_for("quotarss7") == 2
    assert q["features"]["rss_denominator"] == 50 and q["features"]["rss_domains"] == 6
    assert q["features"]["ucdp_lag_days"] == 58 and q["features"]["ucdp_events_n"] == 1000
    # Resolução só com quota RSS fresca comparável (+5 pp).
    state["rss_quota"] = {**state["rss_quota"], "share": 26.0,
                          "fetched_at": (NOW + timedelta(days=7)).isoformat()}
    forecast.update_forecasts(NOW + timedelta(days=7), 46, [], [], [],
                              {"provisional": True, "coverage": 96.2, "stale": ["news"],
                               "unavailable": [], "degraded": {"news": 0.25}},
                              quake_complete=True)
    q = {f["id"]: f for f in state["forecasts"]}[q["id"]]
    assert q["outcome"] == 1
