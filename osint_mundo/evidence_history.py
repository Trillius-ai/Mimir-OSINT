"""Reconstruct local headline evidence as known at a fixed UTC cutoff."""
import argparse
import hashlib
import json
import sqlite3
import unicodedata
from contextlib import closing
from datetime import timedelta
from urllib.parse import urlsplit

from .forecast_eval import timestamp
from .news import safe_url
from .search import open_readonly

MAX_ROWS = 10000
MAX_CYCLES = 192


def _id(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _reference(payload, article, revision):
    if _id(payload) != revision:
        raise ValueError("invalid revision")
    ref = json.loads(payload)
    if not isinstance(ref, dict) or not safe_url(ref.get("url")) or _id(ref["url"]) != article:
        raise ValueError("invalid reference")
    title = ref.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("invalid headline")
    # Keep case, numbers, punctuation, accents and negations.
    literal = unicodedata.normalize("NFC", " ".join(title.split()))
    return ref, _id("headline-v1|" + literal)


def history(path, start, as_of):
    """Inclusive cycle window. Filter ingestion separately to avoid hindsight."""
    begin, end = timestamp(start), timestamp(as_of)
    if not begin or not end or begin > end or end - begin > timedelta(hours=72):
        raise ValueError("expected an ordered window of at most 72 hours with time zones")
    lo, hi = begin.isoformat(), end.isoformat()
    articles, candidates, cycles = {}, {}, []
    rows = 0
    with closing(open_readonly(path)) as db:
        db.execute("BEGIN")
        batches = db.execute("""SELECT cycle, ingested, news_status, rejected, news_source
            FROM cycles_v1 WHERE cycle BETWEEN ? AND ? ORDER BY cycle LIMIT ?""",
                             (lo, hi, MAX_CYCLES + 1)).fetchall()
        if len(batches) > MAX_CYCLES:
            raise ValueError("too many cycles, narrow the window")
        for cycle, ingested, status, rejected, source in batches:
            recorded = timestamp(ingested)
            if not recorded or not timestamp(cycle):
                raise ValueError("invalid archive timestamp")
            if recorded > end:
                continue
            cycles.append(dict(cycle=cycle, ingested=ingested, status=status,
                               rejected=rejected, source=source))
            sightings = db.execute("""SELECT s.revision, s.observed, r.article, r.payload
                FROM sightings_v1 s LEFT JOIN reports_v1 r ON s.revision=r.revision
                WHERE s.cycle=? ORDER BY s.revision,s.observed""", (cycle,))
            for revision, observed, article, payload in sightings:
                rows += 1
                if rows > MAX_ROWS:
                    raise ValueError("too many sightings, narrow the window")
                if payload is None:
                    raise ValueError("orphaned sighting")
                versions = articles.setdefault(article, {})
                if revision not in versions:
                    ref, key = _reference(payload, article, revision)
                    versions[revision] = dict(reference=ref, candidate=key, sightings=[])
                    group = candidates.setdefault(key, dict(title=ref["title"], references=[],
                                                            verification="unverified",
                                                            event_at=None, independent_origins=None))
                    group["references"].append(dict(article=article, revision=revision,
                                                    host=urlsplit(ref["url"]).hostname))
                versions[revision]["sightings"].append(dict(cycle=cycle, observed=observed or None))
    return dict(version=1, start=lo, as_of=hi, cycles=cycles, articles=articles,
                candidates=candidates, sightings=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    try:
        result = history(args.database, args.start, args.as_of)
    except (sqlite3.Error, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
