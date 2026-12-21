"""Conservative headline comparisons for review. No external I/O or fact labels."""
import re
from collections import defaultdict

from .forecast_eval import timestamp

NUMBER = re.compile(r"(?<![\w.,])[-+−]?\d+(?:[.,]\d+)*(?!\w)")
NEGATION = re.compile(r"\b(?:não|not)\s+")
VERBS = {
    "sobe": "desce", "aumenta": "diminui", "abre": "fecha", "aprova": "rejeita",
    "rises": "falls", "increases": "decreases", "opens": "closes", "approves": "rejects",
}
VERBS.update({v: k for k, v in VERBS.items()})
DIRECTION = re.compile(r"\b(?:" + "|".join(VERBS) + r")\b")
UNCERTAIN = re.compile(r"[?¿]|\b(pode|poderá|talvez|may|might|could|se|if|rumor|rumour)\b")


def _variants(text):
    """Match one change at a time, retaining all other context verbatim."""
    if UNCERTAIN.search(text) or len(re.findall(r"[^\W\d_]+", text)) < 3:
        return
    neg = list(NEGATION.finditer(text))
    if len(neg) <= 1:
        yield ("negation", NEGATION.sub("", text)), bool(neg)
    for reason, pattern in (("number", NUMBER), ("direction", DIRECTION)):
        matches = list(pattern.finditer(text))
        if len(matches) != 1:
            continue
        match = matches[0]
        token = match.group()
        pair = min(token, VERBS[token]) if reason == "direction" else ""
        yield (reason, text[:match.start()], pair, text[match.end():]), token


def triage(snapshot, index, primary=()):
    """Group by signature instead of emitting a quadratic number of pairs."""
    primary = set(primary)
    if not primary.issubset(index):
        raise ValueError("primary revision unavailable in this window")
    states = {c["cycle"]: c["status"] for c in snapshot["cycles"]}
    signals = defaultdict(list)
    variants = defaultdict(lambda: defaultdict(list))
    for rev, row in sorted(index.items()):
        for kind in ("host", "article", "wording"):
            signals[kind, row[kind]].append(rev)
        for agency in row["agencies"]:
            signals["agency", agency].append(rev)
        for signature, value in _variants(row["wording"]):
            variants[signature][value].append(rev)
        version = snapshot["articles"][row["article"]][rev]
        row["batch_states"] = sorted({states[s["cycle"]] for s in version["sightings"]})
        row["published"] = version["reference"].get("published")
        published = timestamp(row["published"])
        row["publication_after_cutoff"] = bool(published and published > timestamp(snapshot["as_of"]))

    def group(ids):
        selected = sorted(primary.intersection(ids))
        return dict(revisions=ids, designated_primary=selected)

    shared = [dict(kind=kind, value=value, **group(ids))
              for (kind, value), ids in signals.items() if len(ids) > 1]
    differences = []
    compared = set()
    for signature, alternatives in variants.items():
        if len(alternatives) < 2:
            continue
        members = [dict(value=val, **group(ids)) for val, ids in alternatives.items()]
        for member in members:
            compared.update(member["designated_primary"])
        differences.append(dict(reason=signature[0], alternatives=members))
    for item in shared:
        if item["kind"] == "wording":
            compared.update(item["designated_primary"])
    return dict(status="review_required" if differences else "inconclusive",
                designated_primary=sorted(primary), unmatched_primary=sorted(primary - compared),
                shared_signals=shared, possible_disagreements=differences,
                independent_confirmation=None, factual_verification=False)
