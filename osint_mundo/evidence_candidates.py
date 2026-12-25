"""Prepare bounded, unverified review packets from archived headlines."""
import argparse
import json
import re
import sqlite3
from collections import Counter

from .corroboration import assess
from .evidence_history import history
from .forecast_eval import timestamp
from .knowledge_graph import PATTERNS
from .review_priority import select
from .triage import triage

TOPICS = {
    **PATTERNS,
    "institution:ECB": re.compile(r"\b(?:bce|ecb|banco central europeu|european central bank|banco central europeo)\b"),
    "topic:rates": re.compile(r"\b(?:interest rates?|taxas? de juro[s]?|policy rates?|tipos? de interés|tasas? de interés)\b"),
    "topic:inflation": re.compile(r"\b(?:inflation|inflação|inflación)\b"),
    "topic:policy": re.compile(r"\b(?:monetary policy|política monetária|política monetaria|fomc statement)\b"),
}
OFFICIAL = {"ecb.europa.eu": "institution:ECB", "federalreserve.gov": "institution:Fed",
            "who.int": "institution:WHO", "ec.europa.eu": "institution:EC"}
# Local concepts for retrieval, never an assertion of event identity.
ALIASES = {
    "institution:Fed": r"fed|federal reserve|reserva federal|fomc",
    "country:ES": r"españa", "country:RU": r"rusia", "country:UA": r"ucrania",
    "country:DE": r"alemania", "country:FR": r"francia",
    "country:IL": r"israel", "country:IR": r"irão|iran|irán",
    "country:JP": r"japão|japan|japón", "place:Gaza": r"gaza",
    "event:quake": r"sismos?|terramotos?|terremotos?|earthquakes?",
    "event:flood": r"cheias?|inundações|inundaciones|floods?|flooding",
    "event:fire": r"incêndios?|incendios?|wildfires?|forest fires?",
    "event:ceasefire": r"cessar[ -]fogo|cease[ -]?fire|alto el fuego",
    "event:sanctions": r"sanções|sanctions|sanciones",
    "event:election": r"eleições|elections?|elecciones",
}
CONCEPTS = {key: re.compile(r"\b(?:" + pattern + r")\b") for key, pattern in ALIASES.items()}
STOP = set("para como mais entre sobre após with from after this that their says what have news live".split())


def _features(row):
    text = row["wording"]
    topics = {key for key, pattern in TOPICS.items() if pattern.search(text)}
    topics.update(key for key, pattern in CONCEPTS.items() if pattern.search(text))
    if "topic:rates" in topics and "institution:Fed" in topics:
        topics.add("topic:policy")
    if row["host"] in OFFICIAL:
        topics.add(OFFICIAL[row["host"]])
    terms = set(re.findall(r"\b[^\W\d_]{4,}\b", text)) - STOP
    return topics, terms


def _packet(seed, index, features, differences, as_of):
    source = index[seed]
    topics, terms = features[seed]
    flags = {}
    for group in differences:
        for alt in group["alternatives"]:
            if seed in alt["revisions"]:
                for other in group["alternatives"]:
                    if other is not alt:
                        for rev in other["revisions"]:
                            flags.setdefault(rev, set()).add(group["reason"])
                break
    matches = []
    for rev, row in index.items():
        if rev == seed:
            continue
        overlap = topics & features[rev][0]
        words = terms & features[rev][1]
        same = source["wording"] == row["wording"]
        event = (any(t.startswith("event:") for t in overlap)
                 and any(t.startswith(("country:", "place:")) for t in overlap))
        context = {t for t in overlap if not t.startswith(("event:", "place:"))}
        related = event or (len(context) >= 2 and any(not t.startswith("country:") for t in context))
        official = OFFICIAL.get(row["host"]) in overlap
        lexical = len(words) >= 3 and 2 * len(words) >= len(terms | features[rev][1])
        if not (same or related or lexical or rev in flags):
            continue
        shared = [k for k in ("host", "article", "wording") if source[k] == row[k]]
        if set(source["agencies"]) & set(row["agencies"]):
            shared.append("agency")
        kind = ("disagreement" if rev in flags else "possible_copy" if same else
                "ecb_context" if official and row["host"] == "ecb.europa.eu" else
                "fed_context" if official else "event_lead" if event else "related")
        priority = {"disagreement": 0, "ecb_context": 1, "fed_context": 1, "event_lead": 2, "related": 2, "possible_copy": 3}[kind]
        stale = row["publication_after_cutoff"] or "present" not in row["batch_states"]
        rank = (stale, priority, bool(shared), -len(overlap), -len(words), rev)
        matches.append((rank, dict(revision=rev, kind=kind, shared_signals=shared,
                                   differences=sorted(flags.get(rev, ())), topics=sorted(overlap),
                                   terms=sorted(words)[:10])))
    # Surface distinct leads before repeated deliveries, without claiming independence.
    seen = set()
    leads, repeats = [], []
    for _, match in sorted(matches):
        row = index[match["revision"]]
        keys = {("host", row["host"]), ("wording", row["wording"])}
        keys.update(("agency", name) for name in row["agencies"])
        (repeats if keys & seen else leads).append(match)
        seen.update(keys)
    selected = (leads + repeats)[:10]
    evidence = [dict(revision=seed, stance="unclear", independent=False, basis="seed")]
    evidence.extend(dict(revision=m["revision"], stance="unclear", independent=False,
                         basis=m["kind"]) for m in selected)
    return dict(seed=seed, candidates=selected, omitted=len(matches) - len(selected),
                review_draft=dict(claim=source["title"], reviewed_at=as_of, evidence=evidence))


def _archive_leads(packet, index, features, frequency, start):
    """Fill sparse packets with up to two leads, never votes for independence."""
    seed = packet["seed"]
    current = packet["candidates"]
    if len(current) >= 10 or any(not c["shared_signals"] for c in current):
        return
    used = [index[r] for r in [seed, *(c["revision"] for c in current)]]
    rare = {w for w in features[seed][1] if len(w) >= 5 and frequency[w] <= max(3, len(index) // 20)}
    if len(rare) < 2:
        return
    matches = []
    for rev, row in index.items():
        words = rare & features[rev][1]
        if len(words) < 2 or "present" not in row["batch_states"] or row["publication_after_cutoff"]:
            continue
        published = timestamp(row["published"])
        if published and published < start:
            continue
        matches.append((-len(words), sum(frequency[w] for w in words), rev, sorted(words)[:10]))
    remaining = min(2, 10 - len(current))
    for _, _, rev, words in sorted(matches):
        row = index[rev]
        if any(any(row[k] == old[k] for k in ("host", "article", "wording"))
               or set(row["agencies"]) & set(old["agencies"]) for old in used):
            continue
        used.append(row)
        current.append(dict(revision=rev, kind="archive_lead", shared_signals=[], differences=[],
                            topics=sorted(features[seed][0] & features[rev][0]), terms=words))
        packet["review_draft"]["evidence"].append(dict(revision=rev, stance="unclear",
                                                      independent=False, basis="archive_lead"))
        remaining -= 1
        if not remaining:
            break


def candidates(path, start, as_of, revision=None, *, prioritize=False):
    snapshot = history(path, start, as_of)
    index = assess(snapshot)["references"]
    if len(index) > 2000:
        raise ValueError("too many revisions, narrow the window")
    signals = triage(snapshot, index)
    for rev, row in index.items():
        row["collector"] = snapshot["articles"][row["article"]][rev]["reference"].get("collector")
    if revision is not None and revision not in index:
        raise ValueError("revision unavailable at cutoff")
    features = {rev: _features(row) for rev, row in index.items()}
    ordered = sorted(index, key=lambda r: (timestamp(index[r]["available"]), r), reverse=True)
    if prioritize and revision is not None:
        raise ValueError("priority selection requires batch mode")
    priorities = select(index, signals["possible_disagreements"], snapshot) if prioritize else {}
    seeds = [revision] if revision is not None else list(priorities) if prioritize else ordered[:20]
    packets = [_packet(seed, index, features, signals["possible_disagreements"], snapshot["as_of"])
               for seed in seeds]
    frequency = Counter(w for _, terms in features.values() for w in terms) if prioritize else None
    used = set(seeds)
    for packet in packets:
        if prioritize:
            _archive_leads(packet, index, features, frequency, timestamp(snapshot["start"]))
            packet["priority_reasons"] = priorities[packet["seed"]]
        used.update(c["revision"] for c in packet["candidates"])
    return dict(version=1, start=snapshot["start"], as_of=snapshot["as_of"], searched=len(index),
                packets=packets, references={r: index[r] for r in sorted(used)},
                factual_verification=False, independent_confirmation=None, affects_risk=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--revision")
    args = parser.parse_args()
    try:
        result = candidates(args.database, args.start, args.as_of, args.revision)
    except (sqlite3.Error, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
