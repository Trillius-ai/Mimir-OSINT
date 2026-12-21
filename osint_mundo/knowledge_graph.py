"""Build a read-only evidence graph from a bounded local archive window."""
import argparse
import hashlib
import json
import re
import sqlite3
import unicodedata

from .corroboration import assess
from .evidence_history import history
from .market_events import study
from .triage import UNCERTAIN, triage

# Curated vocabulary. Avoid ambiguous bare aliases such as "gas", "US" and "REN".
VOCAB = {
    "country:PT": ("Portugal", "portuguese"),
    "country:ES": ("Espanha", "Spain"),
    "country:US": ("Estados Unidos", "United States", "EUA", "USA"),
    "country:CN": ("China",),
    "country:UA": ("Ucrânia", "Ukraine"),
    "country:RU": ("Rússia", "Russia"),
    "country:DE": ("Alemanha", "Germany"),
    "country:FR": ("França", "France"),
    "company:EDP": ("EDP", "Energias de Portugal"),
    "company:GALP": ("Galp", "Galp Energia"),
    "company:REN": ("Redes Energéticas Nacionais",),
    "company:BCP": ("Millennium BCP", "Banco Comercial Português"),
    "resource:crude": ("Petróleo", "crude oil", "Brent crude", "WTI"),
    "resource:gas": ("Gás natural", "natural gas"),
    "resource:wheat": ("Trigo", "wheat"),
    "sector:power": ("Eletricidade", "electricity", "electric power"),
    "sector:energy": ("Energia", "energy"),
    "sector:banking": ("Banca", "banking"),
    "sector:transport": ("Transportes", "transport", "transportation"),
    "sector:food": ("Alimentação", "food industry"),
}
# Questions for investigation only. Never used to update risk or alerts.
ROUTES = {
    "resource:crude": ("sector:transport", "Verificar custos de combustível e transporte em Portugal."),
    "resource:gas": ("sector:power", "Verificar eventual transmissão aos preços da eletricidade em Portugal."),
    "resource:wheat": ("sector:food", "Verificar custos de importação e preços alimentares em Portugal."),
    "company:GALP": ("sector:energy", "Verificar exposição do setor energético português à Galp."),
    "company:EDP": ("sector:power", "Verificar exposição do setor elétrico português à EDP."),
    "company:REN": ("sector:power", "Verificar efeitos na rede elétrica portuguesa."),
    "company:BCP": ("sector:banking", "Verificar exposição da banca portuguesa ao BCP."),
}
CAUTION = re.compile(r"\b(não|nem|nega|desmente|sem|not|no|denies|denied|false|hoax|never)\b")


def _normalize(text):
    return unicodedata.normalize("NFC", " ".join(text.split())).casefold()


PATTERNS = {key: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(_normalize(a)) for a in
            sorted(aliases, key=len, reverse=True)) + r")(?!\w)") for key, aliases in VOCAB.items()}


def _key(kind, values):
    data = json.dumps(values, sort_keys=True, ensure_ascii=False).encode()
    return kind + ":" + hashlib.sha256(data).hexdigest()


def graph(path, start, as_of, market=None):
    snapshot = history(path, start, as_of)
    index = assess(snapshot)["references"]
    if len(index) > 2000:
        raise ValueError("too many revisions, narrow the window")
    signals = triage(snapshot, index)
    nodes, edges, paths = {}, [], {}

    def node(key, label, **data):
        nodes.setdefault(key, dict(kind=key.split(":", 1)[0], label=label, **data))
        return key

    def entity(key):
        return node(key, VOCAB[key][0])

    def link(left, right, relation, revision, **data):
        edges.append(dict(source=left, target=right, relation=relation, revision=revision, **data))

    disputed = set()
    for group in signals["possible_disagreements"]:
        ids = sorted(r for alt in group["alternatives"] for r in alt["revisions"])
        flag = node(_key("discrepancy", [group["reason"], ids]), group["reason"])
        for rev in ids:
            disputed.add(rev)
            link("revision:" + rev, flag, "possible_disagreement", rev)

    for rev, row in sorted(index.items()):
        title = row["title"]
        text = _normalize(title)
        article = node("article:" + row["article"], row["url"])
        host = node("host:" + row["host"], row["host"])
        report = node("revision:" + rev, title, available_in_window=row["available"],
                      published=row["published"], batch_states=row["batch_states"])
        link(host, article, "hosts", rev)
        link(article, report, "has_revision", rev)
        for agency in row["agencies"]:
            link(report, node("agency:" + agency, agency), "agency_hint", rev)
        flags = []
        if len(snapshot["articles"][row["article"]]) > 1:
            flags.append("multiple_versions")
        if rev in disputed:
            flags.append("discrepancy")
        if CAUTION.search(text) or UNCERTAIN.search(text):
            flags.append("negation_or_uncertainty")
        if row["publication_after_cutoff"]:
            flags.append("future_publication")
        if "present" not in row["batch_states"]:
            flags.append("no_fresh_batch")
        candidate = node(_key("candidate", row["wording"]), row["wording"], verified=False)
        link(report, candidate, "headline_wording", rev, flags=flags)
        for key, pattern in PATTERNS.items():
            match = pattern.search(text)
            if not match:
                continue
            link(candidate, entity(key), "mentions", rev, matched=match.group())
            if flags or key not in ROUTES:
                continue
            sector, question = ROUTES[key]
            # Copies share a hypothesis, with individual evidence links.
            hypothesis = node(_key("hypothesis", [candidate, key, sector]), question, rule=key)
            link(entity(key), hypothesis, "suggests_review", rev)
            link(hypothesis, entity(sector), "possible_sector", rev)
            link(hypothesis, entity("country:PT"), "possible_exposure", rev)
            path_info = paths.setdefault(hypothesis, dict(revisions=[], candidate=candidate, trigger=key,
                                                          hypothesis=hypothesis, sector=sector, country="country:PT"))
            path_info["revisions"].append(rev)

    if market:
        revision, asset, benchmark = market
        if revision not in index:
            raise ValueError("market revision outside graph window")
        result = study(path, revision, asset, benchmark, as_of)
        for window in result["windows"]:
            obs = node(_key("market_window", [revision, asset, benchmark, window["minutes"], snapshot["as_of"]]),
                       str(window["minutes"]) + " min", window=window, baseline=result["baseline"],
                       first_available=result["event"]["first_available"])
            link("revision:" + revision, obs, "temporal_comparison", revision)
            for role, symbol in (("asset", asset), ("benchmark", benchmark)):
                link(obs, node("instrument:" + symbol, symbol), role, revision)

    return dict(version=1, start=snapshot["start"], as_of=snapshot["as_of"], nodes=nodes,
                edges=edges, portugal_hypotheses=list(paths.values()), cycles=snapshot["cycles"],
                causal_attribution=False, factual_verification=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--market", nargs=3, metavar=("REVISION", "ASSET", "BENCHMARK"))
    args = parser.parse_args()
    try:
        result = graph(args.database, args.start, args.as_of, args.market)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (sqlite3.Error, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
