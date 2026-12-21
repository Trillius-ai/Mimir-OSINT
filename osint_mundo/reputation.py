"""Descriptive source history from explicit local adjudications."""
import argparse
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .corroboration import _signals
from .evidence_history import _reference
from .forecast_eval import timestamp
from .news import safe_url
from .search import open_readonly

MAX_REVIEWS = 400
FIELDS = {"claim", "revision", "reviewed_at", "outcome", "basis", "evidence_url"}


def _text(raw):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 1000:
        raise ValueError("missing or oversized review field")
    return raw.strip()


def _archive(db, ids):
    if not ids:
        return {}
    # Archive writes canonical UTC timestamps. Aggregate once across the full history.
    marks = ",".join("?" for _ in ids)
    rows = db.execute(f"""
        WITH first_seen AS (
            SELECT s.revision, MIN(MAX(c.cycle,c.ingested)) AS available
            FROM sightings_v1 s JOIN cycles_v1 c ON c.cycle=s.cycle
            WHERE s.revision IN ({marks}) GROUP BY s.revision
        )
        SELECT r.revision,r.article,r.payload,f.available FROM first_seen f
        JOIN reports_v1 r ON f.revision=r.revision""", sorted(ids))
    refs = {}
    for revision, article, payload, available in rows:
        ref, _ = _reference(payload, article, revision)
        if not timestamp(available):
            raise ValueError("invalid availability")
        refs[revision] = (_signals(ref)["host"], timestamp(available))
    if ids != refs.keys():
        raise ValueError("unknown archived revision")
    return refs


def reputation(path, reviews, as_of):
    cutoff = timestamp(as_of)
    if not cutoff or not isinstance(reviews, list) or len(reviews) > MAX_REVIEWS:
        raise ValueError("expected an aware cutoff and at most 400 reviews")
    ids = set()
    eligible = []
    for row in reviews:
        when = timestamp(row.get("reviewed_at")) if isinstance(row, dict) else None
        if not when:
            raise ValueError("invalid review timestamp")
        if when > cutoff:
            continue
        if not FIELDS <= row.keys() <= FIELDS | {"correction"}:
            raise ValueError("invalid review fields")
        if row["outcome"] not in ("accurate", "inaccurate", "unresolved"):
            raise ValueError("invalid outcome")
        if not safe_url(row["evidence_url"]) or not row["evidence_url"].startswith("https://"):
            raise ValueError("expected HTTPS evidence")
        _text(row["basis"])
        claim = unicodedata.normalize("NFC", " ".join(_text(row["claim"]).split())).casefold()
        for key in ("revision", "correction"):
            if key in row:
                if not isinstance(row[key], str) or not re.fullmatch("[0-9a-f]{64}", row[key]):
                    raise ValueError("invalid revision")
                ids.add(row[key])
        eligible.append((when, claim, row))
    with closing(open_readonly(path)) as db:
        refs = _archive(db, ids)
    latest = defaultdict(dict)
    for when, claim, row in sorted(eligible, key=lambda x: x[0]):
        host, available = refs[row["revision"]]
        if available > when:
            raise ValueError("review precedes observation")
        if "correction" in row:
            other, corrected = refs[row["correction"]]
            if other != host or not available < corrected <= when or row["outcome"] != "inaccurate":
                raise ValueError("invalid correction")
        previous = latest[host].get(claim)
        if previous and timestamp(previous["reviewed_at"]) == when:
            raise ValueError("ambiguous simultaneous adjudications")
        latest[host][claim] = dict(row, reviewed_at=when.isoformat())
    sources = {}
    for host, cases in sorted(latest.items()):
        counts = Counter(r["outcome"] for r in cases.values())
        errors = counts["inaccurate"]
        resolved = counts["accurate"] + errors
        corrections = sum("correction" in r for r in cases.values())
        sources[host] = dict(resolved=resolved, accurate=counts["accurate"], inaccurate=errors,
                             unresolved=counts["unresolved"], documented_corrections=corrections,
                             accuracy=counts["accurate"] / resolved if resolved else None,
                             corrected_fraction=corrections / errors if errors else None,
                             cases=[cases[key] for key in sorted(cases)])
    return dict(version=1, as_of=cutoff.isoformat(), sources=sources,
                reviews_used=len(eligible), factual_verification=False, affects_risk=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    try:
        with args.reviews.open("rb") as stream:
            data = stream.read(1048577)
        if len(data) > 1048576:
            raise ValueError("review file too large")
        result = reputation(args.database, json.loads(data), args.as_of)
    except (sqlite3.Error, ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
