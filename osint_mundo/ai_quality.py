"""Read-only, snapshot-level audit of local AI outputs."""
import argparse
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .corroboration import assess
from .evidence_history import history
from .forecast_eval import timestamp
from .intelligence import _validate, evidence_key, publisher_host
from .news import safe_url
from .reliability import _reviews
from .review_cli import _load, _safe
from .review_suggestions import suggestions


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def _reference_labels(snapshot, seed, review, title):
    if not isinstance(review, dict):
        return {}
    try:
        result = assess(snapshot, review)
    except (ValueError, TypeError, RecursionError):
        return {}
    refs = result["references"]
    if (result["claim"] != " ".join(title.split())
            or refs.get(seed, {}).get("stance") != "supports"):
        return {}
    return {rev: ref["stance"] for rev, ref in refs.items()}


def dossier_metrics(root):
    assistant, queue = _load(root)
    proposals = suggestions(root, assistant, queue)
    reviews, source = _reviews(root / "mimir-reviews.json")
    snapshot = None
    if reviews and proposals:
        snapshot = history(root / "mimir-evidence.sqlite3", queue["start"], queue["as_of"])
        # A local review can take place after the queue was collected.
        snapshot = dict(snapshot, as_of=datetime.now(timezone.utc).isoformat())
    counts = {key: dict(suggested=0, compared=0, disputed=0) for key in ("supports", "contradicts")}
    unclear = 0
    candidates = 0
    for item in assistant["items"]:
        seed = item["seed"]
        checks = item["checks"][1:]
        candidates += len(checks)
        if seed not in proposals:
            continue
        labels = _reference_labels(snapshot, seed, reviews.get(seed), queue["references"][seed]["title"])
        for check, stance in zip(checks, proposals[seed]["stances"], strict=True):
            if stance == "unclear":
                unclear += 1
                continue
            row = counts[stance]
            row["suggested"] += 1
            label = labels.get(check["revision"])
            if label in ("supports", "opposes"):
                row["compared"] += 1
                row["disputed"] += int(label != ("supports" if stance == "supports" else "opposes"))
    for row in counts.values():
        row["disputed_rate"] = ratio(row["disputed"], row["compared"])
        row["unassessed"] = row["suggested"] - row["compared"]
    evaluated = unclear + sum(row["suggested"] for row in counts.values())
    return dict(as_of=queue["as_of"], dossiers=len(assistant["items"]), with_ai=len(proposals),
                candidates=candidates, candidate_coverage=ratio(evaluated, candidates), unclear=unclear,
                review_source=source, **counts)


def synthesis_metrics(cache, audit=False):
    if not cache.exists():
        return dict(status="missing")
    with cache.open("rb") as stream:
        raw = stream.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        return dict(status="oversized")
    data = json.loads(raw).get("intelligence") or {}
    if data.get("status") != "experimental":
        return dict(status="no_experimental_synthesis")
    items = data["headlines"]
    created = timestamp(data["created"])
    if not created or not items or evidence_key(items) != data["evidence_key"]:
        return dict(status="inconsistent")
    titles = {item["id"]: item["title"] for item in items}
    claims = data["claims"]
    uncertainties = data["uncertainties"]
    _validate(json.dumps(dict(claims=claims, uncertainties=uncertainties)), items)
    cited = {ref for claim in claims for ref in claim["refs"]}
    all_refs = cited | {ref for entry in uncertainties for ref in entry["refs"]}
    hosts = Counter(publisher_host(item["url"]) for item in items if safe_url(item.get("url")))
    reviewed = unsupported = 0
    if audit:
        print("Revisão privada da síntese", created.isoformat())
        for entry in claims:
            print("Alegação", _safe(entry["text"]))
            for ref in entry["refs"]:
                print(ref, _safe(titles[ref]))
            answer = input("As manchetes citadas sustentam a alegação? [s/n/Enter ignora] ").strip().lower()
            if answer in ("s", "n"):
                reviewed += 1
                unsupported += int(answer == "n")
    return dict(status="experimental", created=created.isoformat(), headlines=len(items), claims=len(claims),
                domains=len(hosts), largest_domain_share=ratio(max(hosts.values(), default=0), sum(hosts.values())),
                claim_cited=len(cited), claim_coverage=ratio(len(cited), len(items)),
                overall_cited=len(all_refs), overall_coverage=ratio(len(all_refs), len(items)),
                reviewed=reviewed, unsupported=unsupported, unsupported_rate=ratio(unsupported, reviewed))


def budget_verdict(result):
    """Fase 32: qualidade mensurável e custo sem sacrificar o PRAGMA.

    Sem chamadas extra ao Ollama: lê só agregados já registados. Veredicto
    abstém-se até haver ciclos e revisões suficientes; recomendação de
    ritmo é conservadora (1 pedido/modelo, cache) e nunca sobe sozinha.
    """
    history = result.get("history") or {}
    cycles = history.get("cycles") or 0
    synthesis = result.get("synthesis") or {}
    dossiers = result.get("dossiers") or {}
    reviewed = synthesis.get("reviewed") or 0
    compared = sum((dossiers.get(k) or {}).get("compared") or 0
                   for k in ("supports", "contradicts"))
    enough = cycles >= 30 and (reviewed + compared) >= 30
    return {"verdict": "descriptive" if enough else "abstain",
            "validated": False, "cycles": cycles,
            "reviewed_claims": reviewed, "compared_dossiers": compared,
            "remaining": {"cycles": max(0, 30 - cycles),
                          "reviews": max(0, 30 - reviewed - compared)},
            "unsupported_rate": synthesis.get("unsupported_rate"),
            "candidate_coverage": dossiers.get("candidate_coverage"),
            "cost_policy": {"extra_ollama_calls": 0, "concurrency": 1,
                            "keep_alive_min": 5, "context": 4096,
                            "raise_budget_automatically": False}}


def report(cache, audit=False):
    result = dict(version=2, factual_verification=False, affects_risk=False)
    for name, function, args in (("dossiers", dossier_metrics, (cache.parent,)),
                                 ("synthesis", synthesis_metrics, (cache, audit))):
        try:
            result[name] = function(*args)
        except (ValueError, TypeError, OSError, KeyError, AttributeError, sqlite3.Error, RecursionError):
            result[name] = dict(status="unavailable")
    from .ai_metrics_history import summary
    result["history"] = summary(cache)
    result["budget"] = budget_verdict(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--audit-synthesis", action="store_true",
                        help="Mostrar alegações e títulos privados e avaliar suporte nesta sessão.")
    args = parser.parse_args()
    print(json.dumps(report(args.cache, args.audit_synthesis), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
