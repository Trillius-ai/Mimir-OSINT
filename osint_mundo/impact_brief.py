"""Read-only, revision-specific evidence, market context and Portugal hypotheses."""
import argparse
import json
import sqlite3
from pathlib import Path

from .corroboration import assess
from .evidence_history import history
from .knowledge_graph import graph
from .market_events import study


def brief(path, start, as_of, revision, asset, benchmark, review=None):
    if review is not None and not isinstance(review, dict):
        raise ValueError("expected phase 13 review")
    return _from_graph(path, graph(path, start, as_of), revision, asset, benchmark, review)


def _from_graph(path, network, revision, asset, benchmark, review=None):
    start, as_of = network["start"], network["as_of"]
    node = "revision:" + revision
    if node not in network["nodes"]:
        raise ValueError("revision outside window")
    links = [e for e in network["edges"] if e["revision"] == revision]
    wording, = [e for e in links if e["relation"] == "headline_wording"]
    article, = [e["source"] for e in links if e["relation"] == "has_revision"]
    flags = wording["flags"]
    routes = [dict(trigger=h["trigger"], sector=h["sector"], question=network["nodes"][h["hypothesis"]]["label"])
              for h in network["portugal_hypotheses"] if revision in h["revisions"]]
    assessment = None
    confidence = "unassessed"
    actions = []
    if review is not None:
        assessment = assess(history(path, start, as_of), review)
        if revision not in assessment["references"]:
            raise ValueError("review must cite selected revision")
        stance = assessment["references"][revision]["stance"]
        if assessment["status"] == "corroborated_by_review" and stance == "supports" and not flags:
            confidence = "corroborated_by_review"
        else:
            confidence = "limited"
    if confidence != "corroborated_by_review":
        actions.append("Conferir a alegação com documentos primários e fontes independentes.")
    if flags:
        actions.append("Rever os avisos do grafo antes de avaliar a exposição de Portugal.")
    market = study(path, revision, asset, benchmark, as_of)
    windows = market["windows"]
    observed = sum(w["status"] == "observed" for w in windows)
    pending = sum(w["status"] == "pending" for w in windows)
    if pending:
        actions.append("Repetir a consulta depois das janelas pendentes.")
    if len(windows) > observed + pending:
        actions.append("Verificar a sessão de mercado e as lacunas nas cotações.")
    actions.extend(route["question"] for route in routes)
    return dict(version=1, start=network["start"], as_of=network["as_of"],
                revision=revision, url=network["nodes"][article]["label"], flags=flags,
                claim_confidence=confidence, review=assessment, market=market,
                coverage=dict(observed=observed, pending=pending, unavailable=len(windows)-observed-pending),
                portugal=dict(status="hypothesis_only" if routes else "withheld" if flags else "no_rule",
                              routes=routes), next_checks=actions, affects_risk=False,
                causal_attribution=False, factual_verification=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    for key in ("start", "as-of", "revision", "asset", "benchmark"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    try:
        review = None
        if args.review:
            with args.review.open("rb") as stream:
                raw = stream.read(524289)
            if len(raw) > 524288:
                raise ValueError("review too large")
            review = json.loads(raw)
            if not isinstance(review, dict):
                raise ValueError("expected phase 13 review")
        result = brief(args.database, args.start, args.as_of, args.revision, args.asset, args.benchmark, review)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))
    except (sqlite3.Error, ValueError, OSError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
