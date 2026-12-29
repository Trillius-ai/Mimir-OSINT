import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from osint_mundo.event_map import build_event_map, build_fase45, update_event_map  # noqa: E402

NOW = datetime(2026, 12, 29, 18, tzinfo=timezone.utc)
RAW = [
    {"title": "US strikes drone warehouses in Havana", "type": "strike",
     "actor": "United States", "target": "Cuba", "country": "Cuba",
     "location_name": "Havana", "lat": 23.11, "lon": -82.36,
     "location_precision": "locality", "reported_at": "2026-12-28T12:00:00Z",
     "url": "https://example.com/a", "cluster": "wire1"},
    {"title": "Strikes drone warehouses in Havana", "type": "strike",
     "actor": "United States", "target": "Cuba", "country": "Cuba",
     "reported_at": "2026-12-28T13:00:00Z",
     "url": "https://other.example/b", "cluster": "wire1"},
    {"title": "Official statement on Havana strikes", "type": "diplomatic",
     "actor": "Cuba", "target": "United States", "country": "Cuba",
     "reported_at": "2026-12-29T09:00:00Z", "primary": True,
     "url": "https://gov.example/c", "cluster": "gov-cu"},
    {"title": "Unlocated threat report", "type": "threat",
     "reported_at": "2026-12-29T10:00:00Z", "url": "https://x.example/d"},
    {"title": "Naval exercise near Gibraltar", "type": "exercise",
     "country": "Spain", "lat": 36.1, "lon": -5.4,
     "location_precision": "locality", "reported_at": "2026-12-29T08:00:00Z",
     "url": "https://navy.example/e", "primary": True, "cluster": "navy"},
]


def _out():
    return build_fase45(
        RAW, now=NOW,
        country_signals={"Cuba": {"comercio_pt": 12, "energia_pt": None,
                                  "seguranca": 40},
                         "Spain": {"comercio_pt": None}},
        traffic={"Estreito de Gibraltar": {"ais_ships": 80,
                                           "baseline_ships": 100}})


def test_dedupe_and_denominators():
    d = _out()["event_map"]["denominators"]
    assert d["scanned"] == 5
    assert d["deduped_reports"] == 1
    assert d["events"] == 4


def test_unlocated_never_mapped_or_invented():
    em = _out()["event_map"]
    assert em["denominators"]["unlocated"] == 2
    assert all(e["lat"] is None for e in em["unlocated"])
    assert all(e["lat"] is not None for e in em["points"])


def test_same_cluster_not_corroboration():
    strike = [e for e in _out()["event_map"]["points"]
              if e["type"] == "strike"][0]
    assert strike["reports"] == 2
    assert strike["confidence"]["components"]["independent_clusters"] == 1
    assert strike["confidence"]["status"] == "unverified"
    assert strike["confidence"]["is_probability"] is False


def test_country_exposure_absence_not_zero():
    profs = {p["country"]: p for p in _out()["country_profiles"]["profiles"]}
    assert profs["Cuba"]["portugal_exposure"]["status"] == "observed"
    assert profs["Cuba"]["portugal_exposure"]["values"]["energia_pt"] is None
    assert profs["Spain"]["portugal_exposure"]["status"] == "insufficient"
    assert profs["Cuba"]["events_as_target"] >= 1


def test_chokepoint_traffic_and_unknown():
    cps = {c["name"]: c for c in _out()["chokepoints"]["chokepoints"]}
    gib = cps["Estreito de Gibraltar"]
    assert gib["nearby_events"] == 1
    assert gib["traffic_deviation_pct"] == -20.0
    suez = cps["Canal do Suez"]
    assert suez["ais_ships"] is None  # ausência nunca zero
    assert suez["status"] == "unknown"


def test_shadow_no_alerts_and_empty():
    out = _out()
    assert out["shadow"] is True
    assert out["alerts"] is False
    assert out["validated"] is False
    em = build_event_map([], now=NOW)
    assert em["denominators"]["scanned"] == 0
    assert em["points"] == []


def test_update_from_existing_state_no_invented_coordinates():
    state = {
        "escalation_events": [{
            "actor": "United States", "target": "Cuba", "kind": "strike",
            "title": "US strikes warehouses in Cuba",
            "ts": "2026-12-29T10:00:00+00:00",
            "sources": [{"url": "https://bbc.com/x", "domain": "bbc.com"},
                        {"url": "https://theguardian.com/y",
                         "domain": "theguardian.com"}]}],
        "war_events": [{
            "a1": "Russia", "a2": "Ukraine", "root": "19", "mentions": 12,
            "place": "Kharkiv, Ukraine", "country": "Ukraine",
            "lat": 49.99, "lon": 36.23, "ts": "20261229110000"}],
        "quakes": [{"mag": 5.4, "place": "Azores, Portugal", "lat": 38.7,
                    "lon": -27.2, "time": "2026-12-29T12:00:00+00:00",
                    "url": "https://earthquake.usgs.gov/x"}],
        "emsc": [{"mag": 5.3, "place": "Azores, Portugal", "lat": 38.71,
                  "lon": -27.21, "time": "2026-12-29T12:00:20+00:00",
                  "url": "https://seismicportal.eu/x"}],
        "alerts": [], "events": [], "cyber": [],
        "ships": [{"lat": 36.0, "lon": -6.0, "kind": "Combustível"}],
        "ship_source_status": {"status": "ok"},
        "mil": [{"lat": 36.2, "lon": -5.8}],
    }
    result = update_event_map(state, NOW)
    assert state["fase45"] is result
    assert result["inputs"]["war_events"] == 1
    em = result["event_map"]
    strike = [e for e in em["unlocated"] if e["type"] == "strike"][0]
    assert strike["lat"] is None  # manchete sem coordenadas não ganha centróide
    assert strike["confidence"]["status"] == "corroborated"
    quake = [e for e in em["points"] if e["type"] == "earthquake"][0]
    assert quake["reports"] == 2
    assert quake["confidence"]["status"] == "primary_corroborated"
    gib = [c for c in result["chokepoints"]["chokepoints"]
           if c["name"] == "Estreito de Gibraltar"][0]
    assert gib["ais_ships"] == 1 and gib["adsb_aircraft"] == 1
    assert gib["traffic_deviation_pct"] is None  # sem baseline declarada
    profiles = {p["country"]: p
                for p in result["country_profiles"]["profiles"]}
    assert profiles["Cuba"]["portugal_exposure"]["status"] == "insufficient"
    assert result["alerts"] is False and result["validated"] is False


def test_template_has_eventos_tab():
    template = (Path(__file__).parents[1] / "osint_mundo" / "templates"
                / "index.html").read_text()
    assert 'data-tab="eventos"' in template
    assert 'id="panel-eventos"' in template
    assert 'id="event-map"' in template
    assert 'id="country-profiles"' in template
    assert 'id="chokepoints"' in template
