import pytest

from osint_mundo.asset_context import select_assets
from osint_mundo.market_events import study
from tests.test_phase16b import save
from tests.test_phase18b import refresh


@pytest.mark.parametrize("title,expected", [
    ("Bloqueio do Estreito de Ormuz", ["CL=F", "NG=F"]),
    ("Shipping through the Strait of Hormuz", ["CL=F", "NG=F"]),
    ("Guerra na Ucrânia", ["ZW=F", "NG=F"]),
    ("Missiles strike Ukrainian port", ["ZW=F", "NG=F"]),
    ("Tensões comerciais entre EUA e China", ["^GSPC", "^IXIC"]),
    ("Trade war escalates", ["^GSPC", "^IXIC"]),
    ("Fed corta os juros", ["EURUSD=X", "GC=F"]),
    ("Federal Reserve holds interest rates", ["EURUSD=X", "GC=F"]),
])
def test_routes(title, expected):
    matches = select_assets(title)
    assert [m["asset"] for m in matches] == expected
    assert all(m["hypothesis"] and m["proxy"] and not m["causal_attribution"] and m["matched"] in title
               for m in matches)


@pytest.mark.parametrize("title", [
    "Ukraine wins football match", "Mapa do Estreito de Ormuz", "Tarifas de eletricidade",
    "Fed funds research", "Trade war?", "Fed may cut rates", "Ucrânia nega invasão",
    "Guerra comercial é um boato", "Ukraine wins. War elsewhere", "Fed " + "x"*100 + " cuts rates",
])
def test_abstain(title):
    assert select_assets(title) == []


def test_order():
    matches = select_assets("Trade war hits Bitcoin and Nasdaq Composite")
    assert [m["asset"] for m in matches] == ["BTC-USD", "^IXIC", "^GSPC"]
    assert matches[-1]["hypothesis"]
    assert [m["asset"] for m in select_assets("BCE mantém taxas de juro")] == ["EURUSD=X", "GC=F"]
    assert [m["asset"] for m in select_assets("WTI rises despite no blockade in Strait of Hormuz")] == ["CL=F"]


def test_report(tmp_path):
    path = save(tmp_path, 0, ("x", "Trade tensions rise as Fed cuts rates"))
    queue, result = refresh(tmp_path, 60)
    item, = result["asset_context"]
    assert item["omitted"] == 2 and len(item["comparisons"]) == 2
    for comparison in item["comparisons"]:
        market = comparison["market"]
        assert comparison["hypothesis"] and market == study(
            path, item["revision"], comparison["asset"], market["benchmark"], queue["as_of"])
    assert not result["affects_risk"] and sum(result["coverage"].values()) == 4
