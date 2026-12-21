"""Explainable editorial selection for local review only."""
import re

from .forecast_eval import timestamp

ECONOMIC = re.compile(
    r"\b(?:inflation|inflação|recessão|recession|pib|gdp|oil|crude|petróleo|natural gas|gás natural|"
    r"tariffs?|tarifas?|interest rates?|taxas? de juros?|monetary policy|política monetária|"
    r"bolsas?|stock markets?|bond yields?|default|dívida soberana|sovereign debt|"
    r"desemprego|unemployment|embargo|exports?|exportações|imports?|importações)\b")
GEOPOLITICAL = re.compile(
    r"\b(?:guerra|war|invasion|invasão|missiles?|mísseis|míssil|airstrikes?|ceasefire|cessar-fogo|"
    r"sanctions?|sanções|sanção|troops?|tropas|nato|otan|golpe de estado|coup|embargo|"
    r"blockade|bloqueio naval|nuclear|armed conflict|conflito armado)\b")


def select(index, differences, snapshot):
    disputed = {rev for group in differences for alt in group["alternatives"] for rev in alt["revisions"]}
    ranks = {}
    articles = set()
    start = timestamp(snapshot["start"])
    present = {c["cycle"]: max(timestamp(c["ingested"]), timestamp(c["cycle"]))
               for c in snapshot["cycles"] if c["status"] == "present"}
    latest = {}
    for versions in snapshot["articles"].values():
        for rev, version in versions.items():
            times = [present[s["cycle"]] for s in version["sightings"] if s["cycle"] in present]
            if times:
                latest[rev] = max(times)
    for rev in sorted(latest, key=lambda r: (latest[r], r), reverse=True):
        row = index[rev]
        published = timestamp(row["published"])
        if row["publication_after_cutoff"] or (published and published < start):
            continue
        if row["article"] in articles:
            continue
        articles.add(row["article"])
        reasons = []
        if ECONOMIC.search(row["wording"]):
            reasons.append("economic")
        if GEOPOLITICAL.search(row["wording"]):
            reasons.append("geopolitical")
        if rev in disputed:
            reasons.append("disagreement")
        ranks[rev] = reasons

    def order(rev):
        reasons = ranks[rev]
        domains = len(reasons) - int("disagreement" in reasons)
        return domains, "disagreement" in reasons, timestamp(index[rev]["available"]), rev

    selected = {}
    titles = set()
    for rev in sorted(ranks, key=order, reverse=True):
        row = index[rev]
        if row["wording"] in titles:
            continue
        titles.add(row["wording"])
        selected[rev] = ranks[rev] or ["recency"]
        if len(selected) == 20:
            break
    return selected
