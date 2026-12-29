import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).parents[1]))
from osint_mundo.historical_backfill import update_historical_backfill  # noqa: E402
from osint_mundo.historical_import import HistoricalImporter  # noqa: E402
from osint_mundo.market_assets import MARKET_ASSETS  # noqa: E402

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
START = NOW.date() - timedelta(days=364)


def _yahoo_payload(symbol):
    # Uma sessao por dia util; Bitcoin todos os dias do ano.
    days, day = [], START
    while day <= NOW.date():
        if symbol == "BTC-USD" or day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return {"chart": {"result": [{
        "meta": {"symbol": symbol, "currency": "USD"},
        "timestamp": [int(datetime(d.year, d.month, d.day,
                                    tzinfo=timezone.utc).timestamp())
                      for d in days],
        "indicators": {"quote": [{"close": [100.0] * len(days)}]}}]}}


def _fake(calls):
    def fake_json(url, timeout=45):
        calls.append(url)
        if "earthquake" in url:
            return {"metadata": {"generated": 1}, "features": []}
        if "finance" in url:
            from urllib.parse import unquote
            symbol = unquote(url.split("/chart/")[1].split("?")[0])
            return _yahoo_payload(symbol)
        return {"catalogVersion": "2026.1", "vulnerabilities": []}

    def fake_text(url, timeout=45):
        calls.append(url)
        return "2026;1;2;3;4\n"
    return fake_json, fake_text


def test_registry_covers_live_chart_and_backfill_assets():
    assert [a.name for a in MARKET_ASSETS] == [
        "S&P 500", "Dow Jones", "Nasdaq", "Petróleo WTI", "Ouro",
        "EUR/USD", "Bitcoin", "VIX", "Gás natural", "Trigo"]
    template = (Path(__file__).parents[1] / "osint_mundo" / "templates"
                / "index.html").read_text()
    for asset in MARKET_ASSETS:
        assert f'value="{asset.name}"' in template


def test_importer_all_assets_rate_capped_checkpoint_resume():
    calls, sleeps = [], []
    fake_json, fake_text = _fake(calls)
    importer = HistoricalImporter({}, fake_json, fake_text,
                                  sleep=sleeps.append, clock=lambda: 1000.0)
    state = importer.step(NOW)  # tecto 8 pedidos/passo
    assert importer.requests == 8 and len(sleeps) == 7
    done = [s for s, v in state["sources"].items()
            if v.get("status") == "complete"]
    assert len(done) == 8 and state["status"] == "running"
    # Ciclo seguinte retoma do checkpoint sem repetir concluidas.
    importer2 = HistoricalImporter(state, fake_json, fake_text,
                                   sleep=lambda _: None, clock=lambda: 2000.0)
    state = importer2.step(NOW)
    for asset in MARKET_ASSETS:
        item = state["sources"][asset.source]
        assert item["status"] == "complete" and item["unit"] == asset.unit
        assert item["observed_days"] > 240
        assert len(item["provenance"]["dataset_hash"]) == 64
    bitcoin = state["sources"]["markets_bitcoin"]
    assert bitcoin["observed_days"] == 365
    assert bitcoin["expected_days"] == 365  # calendar_days
    spx = state["sources"]["markets_spx"]
    # Fixture sem feriados: esperado = dias uteis; real fica abaixo.
    assert spx["expected_days"] == spx["observed_days"]
    assert spx["coverage"][0]["complete"] is None
    finance_calls = [u for u in calls if "finance" in u]
    assert len(finance_calls) == len(MARKET_ASSETS)  # sem refetch


def test_schema_v2_sources_preserved_only_missing_fetched():
    window = f"{START.isoformat()}/{NOW.date().isoformat()}"
    checkpoint = {"window": window, "schema_version": 2,
                  "status": "complete", "sources": {
                      "markets_spx": {"status": "complete", "window": window,
                                      "schema_version": 2, "daily": []},
                      "markets_wti": {"status": "complete", "window": window,
                                      "schema_version": 2, "daily": []}}}
    calls = []
    fake_json, fake_text = _fake(calls)
    importer = HistoricalImporter(checkpoint, fake_json, fake_text,
                                  sleep=lambda _: None, clock=lambda: 1000.0)
    state = importer.step(NOW)
    assert state["schema_version"] == 3
    assert state["upgraded_from_schema"] == 2
    assert not any("%5EGSPC" in u or "CL%3DF" in u for u in calls)
    assert state["sources"]["markets_spx"]["schema_version"] == 2


def test_429_stops_step_and_keeps_checkpoint():
    def limited(url, timeout=45):
        raise HTTPError(url, 429, "slow down", {"Retry-After": "120"}, None)
    importer = HistoricalImporter({}, limited, limited,
                                  sleep=lambda _: None, clock=lambda: 1000.0)
    state = importer.step(NOW)
    assert state["status"] == "rate_limited"
    assert state["retry_at"] == 1120.0 and importer.requests == 1


def test_market_backfill_denominators_cohorts_only_defined():
    sources = {}
    for asset in MARKET_ASSETS[:3]:
        sources[asset.source] = {
            "status": "complete", "unit": asset.unit, "observed_days": 251,
            "expected_days": 261, "daily": [], "coverage": [],
            "provenance": {"dataset_hash": "x" * 64}}
    state = {"historical_import": {"status": "running", "sources": sources}}
    result = update_historical_backfill(state, NOW)
    market = result["market_backfill"]
    assert market["assets_n"] == 10 and market["complete_n"] == 3
    assert market["observed_total"] == 753
    assert market["expected_total"] == 783
    assert "Bitcoin" in market["missing"] and len(market["missing"]) == 7
    assert market["cohorts_defined"] == ["drawdown7", "petroleo7"]
    assert market["assets"]["gold"]["cohort"] is None
    assert result["version"] == 3 and not result["validated"]
