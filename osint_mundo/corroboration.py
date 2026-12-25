"""Local provenance hints and claim assessment from reviewed archive references."""
import argparse
import json
import re
import sqlite3
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from .evidence_history import history
from .forecast_eval import timestamp
from .triage import triage

WIRE = re.compile(r"^(Reuters|AFP|AP|Lusa|EFE)\s*[:–—-]|\((Reuters|AFP|AP|Lusa|EFE)\)", re.I)
DOMAINS = {"reuters.com": "reuters", "afp.com": "afp", "apnews.com": "ap",
           "lusa.pt": "lusa", "efe.com": "efe"}


def _signals(ref):
    host = urlsplit(ref["url"]).hostname.lower().rstrip(".").removeprefix("www.")
    title = unicodedata.normalize("NFC", " ".join(ref["title"].split())).casefold()
    agencies = {a for d, a in DOMAINS.items() if host == d or host.endswith("." + d)}
    agencies.update((a or b).lower() for a, b in WIRE.findall(title))
    return {"host": host, "agencies": sorted(agencies), "wording": WIRE.sub("", title).strip() or title}


def _index(snapshot):
    times = {c["cycle"]: timestamp(c["ingested"]) for c in snapshot["cycles"]}
    index = {}
    for article, versions in snapshot["articles"].items():
        for revision, version in versions.items():
            first = min(max(timestamp(s["cycle"]), times[s["cycle"]]) for s in version["sightings"])
            ref = version["reference"]
            index[revision] = dict(article=article, url=ref["url"], title=ref["title"], available=first.isoformat(),
                                   **_signals(ref))
    return index


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ValueError("expected bounded nonempty review text")
    return " ".join(value.split())


def _groups(rows):
    # Shared signals merge components transitively. No similarity-based inference.
    groups = []
    for row in rows:
        keys = {("host", row["host"]), ("article", row["article"]), ("title", row["wording"])}
        keys.update(("agency", a) for a in row["agencies"])
        if row["origin"]:
            keys.add(("origin", row["origin"]))
        members = [row]
        for old_keys, old_rows in groups.copy():
            if keys & old_keys:
                groups.remove((old_keys, old_rows))
                keys.update(old_keys)
                members.extend(old_rows)
        groups.append((keys, members))
    return [sorted(r["revision"] for r in members) for _, members in groups]


def assess(snapshot, review=None):
    index = _index(snapshot)
    result = dict(version=1, start=snapshot["start"], as_of=snapshot["as_of"],
                  factual_verification=False, status="unreviewed")
    if review is None:
        copies = {}
        for rev, row in index.items():
            copies.setdefault(row["wording"], []).append(rev)
        possible = [v for v in copies.values() if len(v) > 1]
        # Denominadores explícitos (fase 22: 0/59 confirmações): cópia com
        # a mesma formulação em vários domínios é candidata a revisão,
        # nunca confirmação independente — factual_verification fica False.
        multi_domain = [v for v in possible
                        if len({index[r]["host"] for r in v}) > 1]
        # Agrupamento determinístico sem revisão: republicação (mesma
        # formulação), agência comum e host comum fundem transitivamente
        # (mesma regra de _groups da revisão). Grupo multi-host sem
        # agência/formulação comum é candidato editorialmente
        # independente para revisão — nunca confirmação automática.
        rows = [dict(row, revision=rev, origin=None) for rev, row in index.items()]
        grouped = _groups(rows)
        republication_groups = [g for g in grouped if len(g) > 1]
        agency_groups = [g for g in republication_groups
                         if any(index[r]["agencies"] for r in g)]
        # Contradição possível: mesma base lexical com negação num lado.
        neg = {"não", "nao", "not", "no", "never", "sem", "nega", "denies"}
        cores = {}
        for rev, row in index.items():
            words = row["wording"].split()
            core = " ".join(w for w in words if w not in neg)
            cores.setdefault(core, []).append((rev, bool(set(words) & neg)))
        contradictions = [[r for r, _ in v] for v in cores.values()
                          if len(v) > 1 and len({n for _, n in v}) > 1]
        independent_candidates = sum(
            1 for g in grouped
            if len({index[r]["host"] for r in g}) == len(g)
            and not any(index[r]["agencies"] for r in g))
        summary = {
            "references": len(index),
            "hosts": len({row["host"] for row in index.values()}),
            "agencies": sorted({a for row in index.values() for a in row["agencies"]}),
            "possible_copy_groups": len(possible),
            "multi_domain_copy_groups": len(multi_domain),
            "independent_confirmations": 0,
            "republication_groups": len(republication_groups),
            "agency_common_groups": len(agency_groups),
            "possible_contradictions": len(contradictions),
            "independent_candidate_groups": independent_candidates,
            "note": "sem revisão humana não há confirmação independente",
        }
        return dict(result, references=index, possible_copies=possible,
                    republication_groups=republication_groups,
                    possible_contradictions=contradictions,
                    corroboration_summary=summary)
    if not isinstance(review, dict):
        raise ValueError("expected review object")
    claim = _text(review.get("claim"))
    reviewed = timestamp(review.get("reviewed_at"))
    entries = review.get("evidence")
    if not reviewed or reviewed > timestamp(snapshot["as_of"]):
        raise ValueError("review unavailable at cutoff")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 100:
        raise ValueError("expected 1 to 100 references")
    rows = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("invalid review entry")
        rev = _text(item.get("revision"))
        if rev not in index or rev in rows or timestamp(index[rev]["available"]) > reviewed:
            raise ValueError("duplicate or unavailable revision")
        stance = item.get("stance")
        if stance not in ("supports", "opposes", "unclear"):
            raise ValueError("invalid stance")
        origin = item.get("origin")
        if origin is not None:
            origin = unicodedata.normalize("NFKC", _text(origin)).casefold()
        independent = item.get("independent", False)
        if type(independent) is not bool or (independent and not origin):
            raise ValueError("independence requires an identified origin")
        rows[rev] = dict(index[rev], revision=rev, stance=stance, origin=origin,
                         independent=independent, basis=_text(item.get("basis")))
    groups = _groups(rows.values())
    support = sum(any(rows[r]["independent"] and rows[r]["stance"] == "supports" for r in group)
                  for group in groups)
    stances = {r["stance"] for r in rows.values()}
    if "opposes" in stances:
        status = "conflicting" if "supports" in stances else "challenged"
    elif support >= 2:
        status = "corroborated_by_review"
    else:
        status = "insufficient"
    return dict(result, claim=claim, reviewed_at=reviewed.isoformat(), references=rows,
                groups=groups, supporting_groups=support, status=status,
                unassessed_revisions=len(index) - len(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", type=Path)
    mode.add_argument("--triage", action="store_true", help="compare headlines for manual review")
    parser.add_argument("--primary", action="append", default=[], metavar="REVISION",
                        help="archived revision designated as primary by the reviewer")
    args = parser.parse_args()
    if args.primary and not args.triage:
        parser.error("--primary requires --triage")
    try:
        snapshot = history(args.database, args.start, args.as_of)
        review = None
        if args.review:
            with args.review.open("rb") as f:
                data = f.read(524289)
            if len(data) > 524288:
                raise ValueError("review too large")
            review = json.loads(data)
            if not isinstance(review, dict):
                raise ValueError("expected review object")
        result = assess(snapshot, review)
        if args.triage:
            result["triage"] = triage(snapshot, result["references"], args.primary)
        print(json.dumps(result, ensure_ascii=False))
    except (sqlite3.Error, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
