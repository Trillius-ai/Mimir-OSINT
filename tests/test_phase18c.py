import sqlite3
from contextlib import closing

import pytest

from osint_mundo.asset_context import select_assets
from osint_mundo.evidence import archive_cycle
from osint_mundo.market_events import study
from tests.test_phase14a import at
from tests.test_phase18b import refresh


@pytest.mark.parametrize("title,asset", [
    ("WTI recua", "CL=F"), ("Preço do petróleo dispara", "CL=F"), ("Natural gas exports", "NG=F"),
    ("Preço do ouro sobe", "GC=F"), ("EUR/USD em queda", "EURUSD=X"), ("BCE sobe juros", "EURUSD=X"),
    ("Bitcoin sobe", "BTC-USD"), ("Trigo recua", "ZW=F"), ("S&P 500", "^GSPC"),
    ("Dow Jones", "^DJI"), ("VIX", "^VIX"), ("Nasdaq Composite", "^IXIC")])
def test_mapping(title, asset):
    match, = [item for item in select_assets(title) if not item.get("hypothesis")]
    assert match["asset"] == asset and match["matched"] in title


def test_ambiguous():
    assert not select_assets("Medalha de ouro, gold medal, olive oil prices and gas")
    assert not select_assets("Euro 2028 e futebol")
    assert select_assets("BCE comenta EUR/USD")[0]["rule"] == "eur_usd"


def test_context(tmp_path):
    title = "Gás natural e WTI, petróleo e S&P 500"
    for minute in [0, 30]:
        data = {s: (at(minute).timestamp(), dict(regularMarketTime=at(minute).timestamp(),
                                                regularMarketPrice=100 + (minute if s == "CL=F" else 0),
                                                currency="USD")) for s in ["CL=F", "^IXIC", "^GSPC"]}
        archive_cycle(tmp_path / "cache", at(minute).isoformat(),
                      [dict(title=title, url="https://example.org/a")], "rss", at(minute).timestamp(), data, 43200)
    path = tmp_path / "mimir-evidence.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=cycle")
    _, result = refresh(tmp_path, 30)
    context, = result["asset_context"]
    assert context["omitted"] == 1
    oil, index = context["comparisons"]
    assert oil["market"] == study(path, context["revision"], "CL=F", "^GSPC", at(30).isoformat())
    assert oil["market"]["windows"][0]["asset_pct"] == 30
    assert index["market"]["benchmark"] == "^IXIC"
    assert result["coverage"]["observed"] == 1
    assert refresh(tmp_path, 20)[1]["asset_context"][0]["comparisons"][0]["market"]["windows"][0]["status"] == "pending"


def test_no_substitute_when_quotes_missing(tmp_path):
    from tests.test_phase16b import save

    save(tmp_path, 0, ("x", "Natural gas prices"))
    _, result = refresh(tmp_path, 60)
    match, = result["asset_context"][0]["comparisons"]
    assert match["asset"] == "NG=F" and match["proxy"]
    assert match["market"]["windows"][0]["status"] == "no_baseline"
