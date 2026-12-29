from datetime import datetime, timedelta, timezone

from osint_mundo.credibility import score_news
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.news import categorize, parse_rss, safe_url
from osint_mundo.quality import apply_quality
from osint_mundo.storage import read_history, record_snapshot, save_cache


def test_same_publisher_is_not_independent():
    rows = score_news([
        {"title": "Global markets decline overnight", "domain": "bbc.com"},
        {"title": "Global markets decline overnight", "domain": "www.bbc.co.uk"},
        {"title": "Global markets decline overnight", "domain": "example.org"},
    ])
    assert rows[0]["corroboration"] == 1
    assert rows[0]["verification"] == "não verificada"
    assert rows[0]["credibility"] != "corroborada"


def test_headline_word_boundaries():
    assert categorize("Local bakery wins award") == "Geral"
    assert categorize("Oil markets decline") == "Economia"


def test_news_old_and_unsafe():
    old = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    xml = f"""<rss><channel><item><title>Old report</title><link>https://example.com</link>
    <pubDate>{old}</pubDate></item><item><title>Bad URL</title>
    <link>javascript:alert(1)</link></item></channel></rss>"""
    assert not parse_rss(xml, "example.com")
    assert not safe_url("javascript:alert(1)")


def test_missing_source_preserves_previous_component_and_marks_coverage():
    parts = {"Desastres e alertas": 0}
    previous = {"v": FORMULA_VERSION, "parts": {"Desastres e alertas": 10}}
    updated, quality = apply_quality(parts, ["disasters"], previous)
    assert updated["Desastres e alertas"] == 10
    assert quality["coverage"] == 88
    assert quality["provisional"]
    assert quality["carried"] == ["disasters"]


def test_missing_source_without_history_is_unknown():
    _, quality = apply_quality({"Desastres e alertas": 0}, ["disasters"], {})
    assert quality["unavailable"] == ["disasters"]


def test_cache_atomic_and_sqlite_history(tmp_path):
    p = tmp_path / "cache.json"
    snapshot = {"history": [{"t": "2026-01-01T00:00:00+00:00", "index": 32, "v": 4, "coverage": 88}]}
    save_cache(p, snapshot)
    assert p.exists()
    record_snapshot(p, snapshot)
    record_snapshot(p, snapshot)
    assert read_history(p) == snapshot["history"]


def test_world_bank_context_uses_observation_year():
    from osint_mundo.context import parse_indicator

    rows = parse_indicator([{}, [
        {"countryiso3code": "PRT", "date": "2023", "value": 10},
        {"countryiso3code": "PRT", "date": "2024", "value": None},
        {"countryiso3code": "PRT", "date": "2022", "value": 5},
    ]], "SM.POP.TOTL")
    assert rows[0]["year"] == "2023" and rows[0]["value"] == 10


def test_unknown_does_not_become_carried_on_next_collection():
    parts = {"Desastres e alertas": 0}
    previous = {"v": FORMULA_VERSION, "parts": parts}
    _, quality = apply_quality(parts, ["disasters"], previous, {"unavailable": ["disasters"]})
    assert quality["unavailable"] == ["disasters"]
    assert not quality["carried"]


def test_forecast_missing_unrelated_source_does_not_stop_healthy_domains(monkeypatch):
    from osint_mundo import forecast

    state = {"tension": {"detail": {"markets_drawdown": 20}},
             "signal_series": [{"oil": 70}]}
    monkeypatch.setattr(forecast, "state", state)
    # Hora fixa ao meio-dia: com now() real, correr depois das 23:30 UTC faz
    # now+30min cruzar a meia-noite e criar a previsão diária do dia seguinte.
    now = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
    forecast.update_forecasts(now, 45, [], [], [], {"provisional": True, "stale": ["cyber"]})
    prefixes = {f["id"].split("-")[0] for f in state["forecasts"]}
    assert {"sismo7", "petroleo7", "drawdown7"} <= prefixes
    assert "tensao7" not in prefixes
    assert state["forecast_observations"][-1]["index"] is None
    assert not state["series"]  # compatible with old readers
    forecast.update_forecasts(now + timedelta(minutes=30), 45, [], [], [], {"provisional": False})
    assert sum(f["id"].startswith("sismo7") for f in state["forecasts"]) == 1
    assert any(f["id"].startswith("tensao7") for f in state["forecasts"])


def test_forecast_waits_for_data_and_marks_overdue_indeterminate(monkeypatch):
    from osint_mundo import forecast

    now = datetime.now(timezone.utc)
    f = {"id": "tensao7-old", "created": (now - timedelta(days=7)).isoformat(),
         "prob": .5, "baseline": .5, "outcome": None, "resolve_at": now.isoformat()}
    state = {"forecasts": [f]}
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(now, 45, [], [], [], {"provisional": True, "stale": ["cyber"]})
    assert not f.get("indeterminate")
    forecast.update_forecasts(now + timedelta(hours=73), 45, [], [], [], {"provisional": True, "stale": ["cyber"]})
    assert f["indeterminate"] and f["outcome"] is None


def test_percentile_survives_provisional_index(monkeypatch):
    from osint_mundo import forecast
    from osint_mundo.history import FORMULA_VERSION

    now = datetime.now(timezone.utc)
    state = {"forecast_observations": [
        {"t": (now - timedelta(minutes=30 * (8 - i))).isoformat(),
         "index": value, "v": FORMULA_VERSION, "countries": {}, "m6": 0}
        for i, value in enumerate([10, 20, 30, 40, 50, 60, 70, 80])]}
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(
        now, 45, [], [], [], {"provisional": True, "stale": ["news"]})
    assert state["forecast_observations"][-1]["index"] is None
    assert state["tension_percentile"] == 50  # 4 das 8 observações válidas <= 45
