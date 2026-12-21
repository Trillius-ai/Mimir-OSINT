"""Headline-based instrument selection, independent of price availability."""
import re
import unicodedata

from .asset_hypotheses import hypotheses
from .market_events import study

# The matching order within a symbol favours explicit names over proxies.
RULES = (
    ("CL=F", "wti", r"wti|west texas intermediate"),
    ("CL=F", "oil_proxy", r"brent crude|crude oil|petróleo|oil prices?|oil exports?|oil supply|oil embargo"),
    ("NG=F", "natural_gas_proxy", r"natural gas|gás natural|lng|gnl"),
    ("GC=F", "gold_proxy", r"gold prices?|gold futures|gold bullion|gold reserves|preço do ouro|"
                           r"reservas de ouro|ouro (?:sobe|desce|atinge|recua|valoriza)|gold (?:rises|falls|hits)"),
    ("ZW=F", "wheat_proxy", r"wheat|trigo"),
    ("EURUSD=X", "eur_usd", r"eur\s*[/\-]?\s*usd|euro (?:face ao|contra o) dólar|euro against the dollar"),
    ("EURUSD=X", "euro_policy_proxy", r"bce|ecb|banco central europeu|european central bank"),
    ("BTC-USD", "bitcoin", r"bitcoin|btc"),
    ("^IXIC", "nasdaq_composite", r"nasdaq composite"),
    ("^IXIC", "nasdaq_proxy", r"nasdaq"),
    ("^GSPC", "sp500", r"s\s*&\s*p\s*500"),
    ("^DJI", "dow", r"dow jones|djia"),
    ("^VIX", "vix", r"vix"),
)
OTHER_OIL = re.compile(r"\b(?:olive|palm|cooking|vegetable|sunflower|soybean|coconut|fish|seed) oil\b", re.I)
PATTERNS = [(symbol, rule, re.compile(r"(?<!\w)(?:" + pattern + r")(?!\w)", re.I))
            for symbol, rule, pattern in RULES]


def select_assets(title):
    text = unicodedata.normalize("NFC", " ".join(title.split()))
    matches = {}
    for symbol, rule, pattern in PATTERNS:
        match = pattern.search(OTHER_OIL.sub(lambda m: " " * len(m.group()), text) if rule == "oil_proxy" else text)
        if match and symbol not in matches:
            matches[symbol] = (rule.endswith("_proxy"), match.start(), rule, match.group())
    explicit = [dict(asset=symbol, rule=rule, matched=term, proxy=proxy)
                for symbol, (proxy, _, rule, term) in sorted(matches.items(), key=lambda pair: pair[1])]
    return explicit + hypotheses(text, matches)


def asset_context(path, report):
    general = report["market"]
    revision = report["revision"]
    matches = select_assets(general["event"]["title"])
    comparisons = []
    for match in matches[:2]:
        asset = match["asset"]
        benchmark = general["benchmark"] if asset != general["benchmark"] else general["asset"]
        if (asset, benchmark) == (general["asset"], general["benchmark"]):
            result = general
        else:
            result = study(path, revision, asset, benchmark, report["as_of"])
        comparisons.append(dict(**match, market=result))
    return dict(revision=revision, comparisons=comparisons, omitted=max(0, len(matches)-2))
