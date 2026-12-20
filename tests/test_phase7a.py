"""EONET coverage, shadow-only score and batched weather regressions."""
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from osint_mundo.context import prune_retired_context
from osint_mundo.eonet import API, disaster_points, parse_catalogue, shadow_score
from osint_mundo.history import FORMULA_VERSION, PART_KEYS, slim_history
from osint_mundo.validate import health_report
from osint_mundo.weather import CITIES, CURRENT, DAILY, collect_weather, forecast_url, parse_forecasts

NOW = datetime(2026, 12, 20, 20, tzinfo=timezone.utc).timestamp()


def event(n, fire=False):
    return {"id": f"EONET_{n}", "title": f"Event {n}",
            "categories": [{"title": "Wildfires" if fire else "Floods"}],
            "geometry": [{"coordinates": [-9, 38]}]}


def test_eonet_display_limit_does_not_limit_full_counts():
    payload = {"events": [event(i, i >= 30) for i in range(50)]}
    payload["events"].append(event(49, True))
    display, coverage = parse_catalogue(payload)
    assert "limit" not in parse_qs(urlsplit(API).query)
    assert len(display) == coverage["displayed"] == 30
    assert coverage["unique_events"] == 50 and coverage["wildfires"] == 20
    assert coverage["duplicates"] == 1
    assert not any(row["cat"] == "Wildfires" for row in display)


def test_eonet_missing_is_not_zero_and_real_empty_valid():
    _, coverage = parse_catalogue({"events": []})
    assert coverage["unique_events"] == 0
    for bad in ({}, {"events": None}, {"events": [event(1), event(1, True)]}):
        try:
            parse_catalogue(bad)
        except ValueError:
            continue
        raise AssertionError("malformed catalogue accepted")


def test_shadow_historical_comparison_is_versioned_and_isolated():
    name = PART_KEYS["disasters"]
    parts = {name: disaster_points(0, 0, 30, 0), PART_KEYS["space"]: 1}
    v4 = dict(parts)
    eonet = {"unique_events": 50, "wildfires": 20}
    result = shadow_score(parts, 3, {"coverage": 100}, eonet, 0, 0)
    assert result["base_version"] == FORMULA_VERSION == 4
    assert result["index"] == 5 and result["delta"] == 2
    assert parts == v4
    old = {"t": "2026-12-19", "index": 3, "v": 4}
    new = {**old, "shadow": result}
    assert slim_history([old, new]) == [old, new]
    partial = shadow_score(parts, 3, {"coverage": 95, "provisional": True}, eonet, 0, 0)
    assert partial["provisional"] and partial["status"] == "provisional"
    missing = shadow_score(parts, 3, {"coverage": 88, "stale": ["disasters"]}, eonet, 0, 0)
    assert missing["index"] is None and missing["delta"] is None


def test_prune_only_retired_context():
    state = {"socioeconomic": {"SM.POP.REFG": {"old": True}, "SM.POP.TOTL": {"rows": [1]},
                               "migr_asyappctza": {"rows": [2]}}, "other": 1}
    prune_retired_context(state)
    assert set(state["socioeconomic"]) == {"SM.POP.TOTL", "migr_asyappctza"}
    assert state["other"] == 1
    prune_retired_context(state)


def forecast(city):
    _, lat, lon = city
    dates = [(datetime.fromtimestamp(NOW, timezone.utc) + timedelta(days=i)).date().isoformat()
             for i in range(7)]
    daily = {field: [12] * 7 for field in DAILY.values()}
    daily.update(time=dates, sunrise=[d + "T07:11" for d in dates],
                 sunset=[d + "T17:20" for d in dates])
    return {"latitude": lat, "longitude": lon, "current": {field: 10 for field in CURRENT.values()},
            "daily": daily}


def test_weather_batch_and_location_validation():
    query = parse_qs(urlsplit(forecast_url()).query)
    assert len(query["latitude"][0].split(",")) == 8
    assert query["timezone"] == ["auto"]
    payload = [forecast(city) for city in CITIES]
    results = parse_forecasts(payload)
    assert len(results) == 8 and results[-1]["name"] == "Ponta Delgada"
    payload[1], payload[5] = payload[5], payload[1]
    result = parse_forecasts(payload)
    assert len(result) == 6 and not {"Porto", "Braga"} & {row["name"] for row in result}


def test_weather_retry_after_retains_cache_and_avoids_repeated_requests():
    from unittest.mock import patch

    calls = []
    stamp = [NOW]

    def fetch(url, timeout):
        if "rainviewer" in url:
            return {"radar": {"past": []}}
        calls.append(url)
        if len(calls) == 1:
            return [forecast(city) for city in CITIES]
        raise HTTPError(url, 429, "limited", {"Retry-After": "10800"}, None)

    with patch("osint_mundo.weather.fetch_json", fetch):
        first = collect_weather([], clock=lambda: stamp[0])
        stamp[0] += 3600
        second = collect_weather([], first["weather_status"], first["weather"], lambda: stamp[0])
        assert all(row["stale"] for row in second["weather"])
        assert second["weather"][0]["fetched"] == NOW
        assert second["weather_status"]["next_attempt"] == stamp[0] + 10800
        stamp[0] += 3600
        third = collect_weather([], second["weather_status"], second["weather"], lambda: stamp[0])
    assert len(calls) == 2 and third["weather_status"]["last_error"] == "rate_limited"


def test_weather_partial_keeps_previous_city_timestamp():
    from unittest.mock import patch

    payload = [forecast(city) for city in CITIES]
    old = [{**row, "fetched": NOW - 3600} for row in parse_forecasts(payload)]
    payload[0]["daily"]["temperature_2m_max"] = []
    errors = []
    with patch("osint_mundo.weather.fetch_json", side_effect=[payload, {}]):
        result = collect_weather(errors, {}, old, lambda: NOW)
    assert result["weather"][0]["name"] == "Lisboa"
    assert result["weather"][0]["stale"] and result["weather"][0]["fetched"] == NOW - 3600
    assert result["weather_status"]["count"] == 7
    assert result["weather_status"]["missing_regions"] == ["Lisboa"] and errors
    health = health_report(result, datetime.fromtimestamp(NOW, timezone.utc))
    assert health["sources"]["open_meteo_cities"]["status"] == "partial"


def test_shadow_archive_keeps_old_history_unchanged():
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from osint_mundo.storage import read_history, record_snapshot

    old = {"t": "2026-12-19T20:00:00+00:00", "index": 30, "v": 4}
    later = {"t": "2026-12-20T20:00:00+00:00", "index": 30, "v": 4,
             "shadow": {"version": "4-eonet-coverage-1", "index": 31}}
    with TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache.json"
        record_snapshot(cache, {"history": [old]})
        record_snapshot(cache, {"history": [{**old, "shadow": later["shadow"]}, later]})
        assert read_history(cache) == [old, later]
