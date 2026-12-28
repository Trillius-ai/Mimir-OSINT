"""Estado sintético válido, partilhado pelos testes (sem rede)."""
import copy
from datetime import datetime, timedelta, timezone

import pytest

NOW = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)


def make_state(now=NOW):
    """Estado mínimo mas completo e válido, como uma recolha boa produziria."""
    war_ts = (now - timedelta(hours=2)).strftime("%Y%m%d%H%M%S")
    return {
        "updated": (now - timedelta(minutes=10)).isoformat(),
        "errors": [],
        "quakes": [{"mag": 5.4, "place": "Azores", "lat": 38.7, "lon": -27.2,
                    "time": (now - timedelta(hours=3)).isoformat(), "tsunami": False}],
        "news": [{"title": "Ceasefire talks resume", "url": "https://example.com",
                  "domain": "reuters.com", "country": "", "cat": "Conflito",
                  "corroboration": 2, "trusted": True, "credibility": "corroborada"}],
        "markets": [{"name": "S&P 500", "close": 6900.0, "open": 6950.0},
                    {"name": "VIX", "close": 24.0, "open": 23.0}],
        "alerts": [{"title": "Flood", "level": "Orange", "lat": 40.0, "lon": -8.0}],
        "events": [{"title": "Wildfire", "cat": "Wildfires", "lat": 39.0, "lon": -120.0}],
        "cyber": [{"cve": "CVE-2026-0001", "added": "2026-12-15", "ransomware": False}],
        "war_events": [
            {"id": "1", "ts": war_ts, "root": "19", "mentions": 10, "armed": True,
             "lat": 48.0, "lon": 37.0, "country": "Ukraine"},
            {"id": "2", "ts": war_ts, "root": "20", "mentions": 5, "armed": True,
             "lat": 15.0, "lon": 44.0, "country": "Yemen"},
        ],
        "tension": {
            "index": 54, "level": "Elevado", "v": 3,
            "parts": {"Conflitos ativos (War Map)": 17.2,
                      "Sinais cruzados (anomalia + Polymarket)": 0.8,
                      "Manchetes de conflito (30 dias)": 4.0,
                      "Desastres e alertas": 5.0,
                      "Mercados em queda": 8.7,
                      "Movimentos militares": 7.4,
                      "Cibersegurança": 4.0,
                      "Espaço": 1.0,
                      "Bens essenciais": 6.0,
                      "Ar e mar": 0.4},
            "detail": {"war24_events": 2, "war_countries": 2, "war_escalation": 1.0,
                       "mil_total": 1, "mil_hot": 1,
                       "mil_regions": {"Europa": 1, "Médio Oriente": 0,
                                       "Ásia-Pacífico": 0, "Américas": 0, "Outros": 0},
                       "mil_hot_boxes": {"Médio Oriente": 0, "Europa de Leste": 1,
                                         "Ásia-Pacífico": 0},
                       "mil_esc_z": None,
                       "news_share30": 13.19, "news_articles30": 70853},
        },
        "history": [{
            "t": (now - timedelta(minutes=10)).isoformat(), "index": 54, "v": 3,
            "parts": {"war": 17.2, "cross": 0.8, "news": 4.0, "disasters": 5.0,
                      "markets": 8.7, "military": 7.4, "cyber": 4.0, "space": 1.0,
                      "essentials": 6.0, "airsea": 0.4},
            "inputs": {"war24": 2, "mil_total": 1, "mil_hot": 1},
            "fresh_s": {"war": 900, "military": 120},
            "stale": [],
        }],
        "forecasts": [{"id": "tensao7-2026-12-16", "created": now.isoformat(),
                       "prob": 0.4, "baseline": 0.35, "outcome": None,
                       "resolve_at": (now + timedelta(days=7)).isoformat()}],
        "forecast_score": {"resolved": 0, "open": 1, "brier": None, "brier_baseline": None},
        "forecast_candidates": [
            {"id": "tensao7-" + now.date().isoformat(), "topic": "tensao7",
             "date": now.date().isoformat(), "status": "issued", "reason": None,
             "prob": 0.4, "baseline": 0.35, "features": {"quality_coverage": 96.2}},
            {"id": "quotarss7-" + now.date().isoformat(), "topic": "quotarss7",
             "date": now.date().isoformat(), "status": "issued", "reason": None,
             "prob": 0.3, "baseline": 0.3, "features": {"rss_share": 20.0, "rss_denominator": 50}}],
        "rss_quota": {"share": 20.0, "conflict_n": 10, "denominator": 50, "domains": 6,
                      "top_domain_share": 0.3, "duplicate_copies": 2, "sufficient": True,
                      "fetched_at": now.isoformat(), "method": "rss_unique_titles_24h_v1"},
        "ucdp_candidate": {"version": "26.0.10", "events_n": 1000, "deaths_best": 2000,
                           "countries_n": 40, "period_from": "2026-10-01", "period_to": "2026-10-31",
                           "lag_days": 50, "fetched_at": now.isoformat()},
        "signals": [{"name": "Petroleiros em Hormuz", "value": 12, "z": 0.5}],
        "composite": {"hot": 0, "domains": []},
        "electricity_offers": {
            "fetched": (now - timedelta(hours=1)).timestamp(),
            "count": 282, "median_annual": 554.72,
            "top": [{"entity": "EDP Comercial", "offer": "Digital", "kwh": 0.1337,
                     "pot_day": 0.3478, "annual": 461.20, "extra_services": 0}]},
        "market_history": {
            "fetched": (now - timedelta(hours=1)).timestamp(),
            "series": {"S&P 500": [[int((now - timedelta(days=2)).timestamp()), 6950.0],
                                   [int((now - timedelta(days=1)).timestamp()), 6900.0]]}},
        "news_conflict_30d": {"fetched": (now - timedelta(hours=1)).timestamp(),
                              "articles": 70853, "days": 28, "share": 13.19, "share7": 13.13},
        "satellites": [{"name": "ISS (ZARYA)", "ecc": 0.0005, "inc": 51.6}],
        "satellites_fetched": (now - timedelta(hours=1)).timestamp(),
        "space_weather": {"kp": 1.33},
        "asteroids": [{"des": "2026 XN7", "lunar": 1.1}],
        "air_quality": {"european_aqi": 30, "pm2_5": 5.4},
        "marine": {"wave_height": 2.5, "sea_surface_temperature": 16.4},
        "electricity": {"pt_now": 185.0, "pt_min": 164.6, "pt_max": 242.4, "pt_avg": 198.4},
        "food": {"index": 132.0, "change_pct": -1.3},
        "polymarket": [{"title": "Ceasefire?", "prob": 0.42}],
        "mil": [{"hex": "abc", "lat": 50.0, "lon": 30.0}],
        "mil_count": 1,
        "mil_stats": {"total": 1, "hot": 1,
                      "hot_boxes": {"Médio Oriente": 0, "Europa de Leste": 1,
                                    "Ásia-Pacífico": 0},
                      "regions": {"Europa": 1, "Médio Oriente": 0,
                                  "Ásia-Pacífico": 0, "Américas": 0, "Outros": 0},
                      "fetched": (now - timedelta(minutes=2)).timestamp()},
        "ships": [{"mmsi": 123, "lat": 36.0, "lon": -6.0, "kind": "Combustível"}],
        "mil_tracks": {"abc": [[50.0, 30.0, (now - timedelta(minutes=5)).timestamp()]]},
        "ship_tracks": {"123": [[36.0, -6.0, (now - timedelta(minutes=5)).timestamp()]]},
    }


@pytest.fixture
def now():
    return NOW


@pytest.fixture
def good_state():
    return copy.deepcopy(make_state())
