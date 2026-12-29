"""Registo canonico dos activos de mercado (fase 44).

Uma so lista alimenta cotacoes live, historico do grafico e backfill
historico. Antes divergiam: live 10 activos, grafico 7, backfill 2
(S&P/WTI) -- o backfill parecia nao cobrir o stock market.
"""
from collections import namedtuple

MarketAsset = namedtuple(
    "MarketAsset", "key source symbol name unit")
# unit=sessions: denominador dias uteis, feriados desconhecidos
# (complete=None). Bitcoin negoceia todos os dias: calendar_days.
MARKET_ASSETS = (
    MarketAsset("spx", "markets_spx", "^GSPC", "S&P 500", "sessions"),
    MarketAsset("dow", "markets_dow", "^DJI", "Dow Jones", "sessions"),
    MarketAsset("nasdaq", "markets_nasdaq", "^IXIC", "Nasdaq", "sessions"),
    MarketAsset("wti", "markets_wti", "CL=F", "Petróleo WTI", "sessions"),
    MarketAsset("gold", "markets_gold", "GC=F", "Ouro", "sessions"),
    MarketAsset("eurusd", "markets_eurusd", "EURUSD=X", "EUR/USD", "sessions"),
    MarketAsset("bitcoin", "markets_bitcoin", "BTC-USD", "Bitcoin",
                "calendar_days"),
    MarketAsset("vix", "markets_vix", "^VIX", "VIX", "sessions"),
    MarketAsset("gas", "markets_gas", "NG=F", "Gás natural", "sessions"),
    MarketAsset("wheat", "markets_wheat", "ZW=F", "Trigo", "sessions"),
)
MARKET_ASSET_SOURCES = tuple(asset.source for asset in MARKET_ASSETS)
