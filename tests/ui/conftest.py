"""Testes de UI (Playwright): app local com estado sintético, sem rede externa.

Boas práticas aplicadas:
- estado determinístico reaproveitado de tests/conftest.py, enriquecido com
  os campos que a página consome (histórico, IPMA, radar, ISS, ...);
- todos os pedidos externos da página (Open-Meteo, RainViewer, tradutor,
  MyMemory) são intercetados e respondidos com fixtures — nada sai para a
  internet e o resultado não depende de fontes vivas;
- erros de consola e exceções JS fazem o teste falhar;
- screenshots por viewport/tab para inspeção visual e artifact no CI.
"""
import base64
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip(
    "playwright.sync_api", reason="Playwright não instalado (só dev/CI de UI)")

from osint_mundo import state as state_mod  # noqa: E402
from osint_mundo.event_map import update_event_map  # noqa: E402
from osint_mundo.local_risk import local_risks  # noqa: E402
from osint_mundo.server import Handler  # noqa: E402
from tests.conftest import make_state  # noqa: E402

SCREENSHOTS = Path(os.environ.get(
    "UI_SCREENSHOTS", Path(__file__).parent / "screenshots"))

# PNG transparente 1x1 para os tiles do radar (RainViewer)
_PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")


def _ui_state(now):
    """make_state() + campos extra que a UI lê (senão listas ficam vazias)."""
    st = make_state(now)
    iso = lambda dt: dt.isoformat()  # noqa: E731
    st["history"] = [{"t": iso(now - timedelta(hours=h)), "index": 40 + h, "v": 3}
                     for h in range(24, 0, -1)]
    st["tension_percentile"] = 87
    st["tension"]["detail"].update(
        {"mil_total": 412, "mil_hot": 96, "ships_mil": 3, "vix": 24.0,
         "mil_regions": {"Europa": 180, "Médio Oriente": 40,
                         "Ásia-Pacífico": 32, "Américas": 150, "Outros": 10},
         "mil_esc_z": 1.4,
         "markets_drawdown": 13.1, "markets_ret3m": -9.7})
    st["news"] = [
        {"title": "Ceasefire talks resume in the region", "url": "https://example.com/1",
         "domain": "reuters.com", "country": "Ukraine", "cat": "Conflito",
         "corroboration": 3, "trusted": True, "credibility": "corroborada"},
        {"title": "Markets fall as conflict escalates", "url": "https://example.com/2",
         "domain": "bbc.com", "country": "United Kingdom", "cat": "Economia",
         "corroboration": 1, "trusted": True, "credibility": "fonte conhecida"},
        {"title": "Governo anuncia medidas para a habitação", "url": "https://example.com/3",
         "domain": "publico.pt", "country": "Portugal", "cat": "Política",
         "corroboration": 0, "trusted": True, "credibility": "fonte conhecida"},
    ] * 4
    st["quakes"] = [
        {"mag": 5.4, "place": "Azores, Portugal", "lat": 38.7, "lon": -27.2,
         "time": iso(now - timedelta(hours=3)), "tsunami": False,
         "url": "https://example.com/q1"},
        {"mag": 6.1, "place": "Offshore Maule, Chile", "lat": -36.0, "lon": -73.0,
         "time": iso(now - timedelta(hours=8)), "tsunami": False,
         "url": "https://example.com/q2"},
    ]
    st["alerts"] = [{"title": "Flood in northern Portugal", "level": "Orange",
                     "lat": 41.0, "lon": -8.5, "url": "https://example.com/a1"}]
    st["events"] = [{"title": "Wildfire Marsh 2, Arizona", "cat": "Wildfires",
                     "lat": 39.0, "lon": -120.0, "url": "https://example.com/e1"}]
    st["cyber"] = [{"cve": "CVE-2026-0001", "vendor": "Example", "name": "RCE",
                    "added": "2026-12-15", "ransomware": True}]
    st["ioda"] = [{"country": "Exampleland", "score": 75000}]
    st["markets"] = [
        {"name": "S&P 500", "close": 6900.0, "open": 6950.0},
        {"name": "Nasdaq", "close": 23231.0, "open": 23000.0},
        {"name": "VIX", "close": 24.0, "open": 23.0},
        {"name": "Petróleo WTI", "close": 77.8, "open": 75.0},
        {"name": "Gás natural", "close": 3.94, "open": 4.0},
        {"name": "Trigo", "close": 556.25, "open": 550.0},
    ]
    series = {}
    for name, base in [("Petróleo WTI", 70.0), ("Gás natural", 3.5), ("Trigo", 520.0),
                       ("S&P 500", 7000.0), ("Dow Jones", 48000.0),
                       ("Nasdaq", 24000.0), ("VIX", 20.0)]:
        series[name] = [[int((now - timedelta(days=60 - i)).timestamp()),
                         base * (1 + 0.001 * i)] for i in range(60)]
    st["market_history"] = {"fetched": (now - timedelta(hours=1)).timestamp(),
                            "series": series}
    st["electricity_offers"]["profile"] = "simples 4,6 kVA 2500 kWh/ano"
    st["forecasts"] = [
        {"id": "tensao7", "question": "Índice de tensão acima de 50 em 7 dias?",
         "created": iso(now), "prob": 0.4, "baseline": 0.35, "outcome": None,
         "resolve_at": iso(now + timedelta(days=7))},
        {"id": "guerra7", "question": "Eventos de conflito ativo sobem 20% em 7 dias?",
         "created": iso(now), "prob": 0.746, "baseline": 0.3, "outcome": None,
         "resolve_at": iso(now + timedelta(days=7))},
    ]
    # Tab Previsoes com denominadores reais (auditoria fase 38): registo
    # 35/90 resolvidas, Brier legado pior que baseline, coortes abstain,
    # escalada com unlinked/blocked — sem prometer precisao.
    st["forecasts"].append(
        {"id": "petroleo7", "question": "Petróleo WTI sobe 5% em 7 dias?",
         "created": iso(now), "prob": 0.2, "baseline": 0.3, "outcome": None,
         "resolve_at": iso(now + timedelta(hours=12))})
    st["forecast_score"] = {"resolved": 35, "open": 37, "indeterminate": 18,
                            "brier": 0.3177, "brier_baseline": 0.3014}
    st["forecast_calibration"] = {
        "model_version": 2, "evaluation_version": 9, "validated": False,
        "verdict_counts": {"abstain": 24, "descriptive": 0, "reviewable": 0},
        "cohorts": [{"topic": "sismo7", "model_version": 2,
                     "formula_version": 4, "horizon_days": 7, "resolved": 3,
                     "indeterminate": 0, "verdict": "abstain",
                     "remaining_to_descriptive": {"windows": 29,
                                                  "positives": 5,
                                                  "negatives": 4},
                     "shadow": {"n": 1, "distinct_n": 1, "verdict": "abstain",
                                "brier_delta": None},
                     "non_overlapping": {"resolved": 1, "positives": 1,
                                         "negatives": 0, "brier": 0.8874,
                                         "baseline": 0.8874, "bins": []}}]}
    st["military_escalation"] = {
        "version": 2, "parser_version": 2, "mode": "shadow", "alerts": False,
        "calibrated": False, "validated": False, "verdict": "abstain",
        "denominators": {"headlines_scanned": 58, "typed": 18, "linked": 8,
                         "unlinked": 10},
        "chains_n": 1, "events_n": 8, "issued": 0, "blocked": 1,
        "resolved": 0,
        "remaining_to_descriptive": {"windows": 30, "positives": 5,
                                     "negatives": 5},
        "chains": [{"actor": "United States", "target": "Cuba", "score": 0.0,
                    "prob_7d_shadow": 0.02, "precursors_n": 0, "domains_n": 3,
                    "outcome_strike": True,
                    "sequence": [{"kind": "strike", "ts": iso(now)}]}]}
    st["source_rating"] = {
        "version": 1, "shadow": True, "automatic_exclusion": False,
        "min_adjudicated": 20,
        "denominators": {"registry_n": 12, "observed_n": 2,
                         "headlines_n": 3, "clusters_n": 2,
                         "adjudicated_sources_n": 0},
        "states": {"insuficiente": 12},
        "sources": [
            {"domain": "bbc.com", "name": "BBC", "state": "insuficiente",
             "headlines_n": 2, "cluster": "bbc", "primacy": "secondary",
             "accuracy_shrunk": None, "wilson95": None,
             "adjudicated": {"resolved": 0},
             "flags": ["adjudicacoes_insuficientes"]},
            {"domain": "rtp.pt", "name": "RTP", "state": "insuficiente",
             "headlines_n": 1, "cluster": "rtp", "primacy": "secondary",
             "accuracy_shrunk": None, "wilson95": None,
             "adjudicated": {"resolved": 0},
             "flags": ["adjudicacoes_insuficientes"]}]}
    st["historical_backfill"] = {
        "version": 1, "shadow": True, "validated": False, "window_days": 180,
        "denominators": {"resolved_n": 21, "indeterminate_n": 1,
                         "adjudicated_resolved_n": 0},
        "cohorts": {"sismo7": {"summary": {"resolved": 21, "positives": 18,
                                           "negatives": 3, "indeterminate": 0,
                                           "brier": 0.2, "baseline_brier": 0.21,
                                           "verdict": "abstain"}}}}
    st["anomalies"] = [{"country": "Pakistan", "today": 58, "z": None},
                       {"country": "Ukraine", "today": 31, "z": 2.4}]
    st["signals"] = [{"name": "Petroleiros em Hormuz", "value": 12, "z": 0.5, "extra": ""},
                     {"name": "Aviões militares (Médio Oriente)", "value": 96, "z": None,
                      "extra": ""}]
    st["polymarket"] = [{"title": "Ceasefire in 2026?", "prob": 0.42, "vol24": 123456,
                         "end": "2026-12-31", "url": "https://example.com/p1"}]
    st["ipma"] = [{"level": "orange", "type": "Agitação Marítima", "area": "PTO",
                   "end": iso(now + timedelta(days=2)), "text": "Ondas de 5 a 7 m."}]
    st["radar"] = {"host": "https://tilecache.rainviewer.com",
                   "frames": [{"time": int(now.timestamp()), "path": "/v2/radar/0"}]}
    st["iss"] = {"lat": 12.3, "lon": -45.6, "alt": 437, "vel": 27533,
                 "visibility": "daylight"}
    st["space_alerts"] = [{"code": "ALTK04", "issued": "2026-12-16 12:00"}]
    st["space_weather"] = {"kp": 1.33, "time": iso(now)}
    st["asteroids"] = [{"des": "2026 XN7", "lunar": 1.1, "date": "2026-12-16 21:45",
                        "v": 8.2, "h": 24.1}]
    st["satellites"] = [
        {"name": "ISS (ZARYA)", "epoch": iso(now), "mean_motion": 15.5, "ecc": 0.0005,
         "inc": 51.6, "raan": 120.0, "argp": 40.0, "ma": 80.0},
        {"name": "HST", "epoch": iso(now), "mean_motion": 15.1, "ecc": 0.0003,
         "inc": 28.5, "raan": 200.0, "argp": 10.0, "ma": 150.0},
    ]
    st["air_quality"].update({"pm10": 7.6, "ozone": 59.0, "nitrogen_dioxide": 17.3,
                              "uv_index": 0.1})
    st["marine"].update({"wave_period": 10.9, "wave_max_48h": 2.78})
    st["food"].update({"date": "2026-11", "cereals": 113.6})
    st["fx"] = {"USD": 1.0704, "GBP": 0.83885, "date": "2026-12-16"}
    st["flights_lisbon"] = {"count": 18, "airborne": 14}
    st["mil"] = [{"hex": "abc", "lat": 50.0, "lon": 30.0, "flight": "RCH123",
                  "alt": 30000, "gs": 450, "track": 90}]
    st["ships"] = [{"mmsi": 123, "lat": 36.0, "lon": -6.0, "kind": "Combustível",
                    "name": "EXAMPLE TANKER", "sog": 12, "cog": 80, "length": 250,
                    "dest": "LISBON", "flag": "PT", "zone": "Portugal/Gibraltar"}]
    st["escalation_events"] = [{
        "actor": "United States", "target": "Cuba", "kind": "strike",
        "title": "US strikes warehouses in Cuba", "ts": iso(now),
        "sources": [{"url": "https://bbc.com/x", "domain": "bbc.com"},
                    {"url": "https://theguardian.com/y",
                     "domain": "theguardian.com"}]}]
    st["war_events"] = [{
        "a1": "Russia", "a2": "Ukraine", "root": "19", "mentions": 12,
        "place": "Kharkiv, Ukraine", "country": "Ukraine",
        "lat": 49.99, "lon": 36.23,
        "ts": now.strftime("%Y%m%d%H%M%S"), "armed": True}]
    st["ship_source_status"] = {"status": "ok"}
    update_event_map(st, now)
    # Como em produção (collect.py): risco local canónico calculado no
    # servidor para todas as zonas; a UI já não contém a fórmula (23c).
    # Sem isto a fixture servia um estado que a recolha nunca produz e
    # o cartão local lia sem dados/cobertura 0.
    st["local_risks"] = local_risks(
        st, st["tension"]["parts"], now=now,
        fetched_ok={"quakes", "alerts"})
    st["local_risk"] = st["local_risks"]["Lisboa"]
    return st


@pytest.fixture(scope="session")
def ui_server():
    saved = dict(state_mod.state)
    state_mod.state.clear()
    state_mod.state.update(_ui_state(datetime.now(timezone.utc)))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    state_mod.state.clear()
    state_mod.state.update(saved)


@pytest.fixture(scope="session")
def browser():
    with playwright_sync.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as exc:  # browser não descarregado neste ambiente
            if os.environ.get("CI"):
                pytest.fail(f"Chromium obrigatório no CI: {exc}")
            pytest.skip(f"Chromium do Playwright indisponível: {exc}")
        yield b
        b.close()


def _mock_external(route):
    """Responde a tudo o que não seja a app local; nada sai para a rede."""
    url = route.request.url
    if ":8091/translate" in url:  # tradutor local (outra porta)
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"translatedText": "[traduzido] manchete",
                                       "source": "en"}))
    elif "geocoding-api.open-meteo.com" in url:
        results = []
        if "name=Porto" in url:
            results = [{"name": "Porto", "latitude": 41.16, "longitude": -8.63,
                        "country_code": "PT", "country": "Portugal",
                        "admin1": "Porto", "population": 231800}]
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"results": results}))
    elif "api.open-meteo.com" in url:
        today = datetime.now(timezone.utc).date()
        days = [(today + timedelta(days=i)).isoformat() for i in range(5)]
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "current": {"temperature_2m": 14.0, "relative_humidity_2m": 70,
                        "apparent_temperature": 13.0, "wind_speed_10m": 12.0,
                        "weather_code": 2, "precipitation": 0.0},
            "daily": {"time": days, "temperature_2m_max": [16, 17, 15, 16, 18],
                      "temperature_2m_min": [9, 10, 8, 9, 11],
                      "precipitation_probability_max": [10, 20, 60, 30, 0],
                      "precipitation_sum": [0, 0, 4.2, 0.5, 0],
                      "weather_code": [2, 1, 61, 3, 0],
                      "wind_speed_10m_max": [18, 15, 30, 20, 12],
                      "uv_index_max": [2, 3, 1, 2, 3],
                      "sunrise": [f"{d}T07:50" for d in days],
                      "sunset": [f"{d}T17:16" for d in days]}}))
    elif "air-quality-api.open-meteo.com" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"current": {"european_aqi": 30, "pm2_5": 5.4, "pm10": 7.6, "ozone": 59.0,
                         "nitrogen_dioxide": 17.3, "uv_index": 0.1}}))
    elif "marine-api.open-meteo.com" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"current": {"wave_height": 2.5, "wave_period": 10.9,
                         "sea_surface_temperature": 16.4},
             "hourly": {"wave_height": [2.5] * 48}}))
    elif "mymemory" in url:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"responseData": {"translatedText": "[fallback] manchete"}}))
    elif url.endswith(".png") or "rainviewer" in url:
        route.fulfill(status=200, content_type="image/png", body=_PNG_1PX)
    else:
        route.abort()


@pytest.fixture
def page_factory(browser, ui_server):
    """Cria páginas com mocks externos e recolha de erros de consola."""
    contexts = []

    def make(viewport, *, touch=False):
        ctx = browser.new_context(
            viewport=viewport, has_touch=touch, is_mobile=touch,
            locale="pt-PT", timezone_id="Europe/Lisbon",
            reduced_motion="reduce")
        contexts.append(ctx)
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda route: route.continue_()
                   if route.request.url.startswith(ui_server) else _mock_external(route))
        page.goto(ui_server + "/")
        # dados carregados e índice renderizado
        page.wait_for_function(
            "() => (document.getElementById('tindex').textContent.trim() === '54')")
        page.wait_for_timeout(400)  # traduções/clima mockados assentam
        return page, errors

    yield make
    for ctx in contexts:
        ctx.close()
