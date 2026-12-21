"""Append-only observations of the bounded headline feed and market quotes."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .forecast_eval import finite, timestamp
from .news import report_reference


def _epoch(value):
    if finite(value) and 0 < value < 253402300800:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    return None


def _utc(value):
    dt = timestamp(value)
    return dt.isoformat() if dt else None


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _headlines(news):
    for item in news[:60]:
        if not isinstance(item, dict):
            yield None
            continue
        yield item
        for key in ("alternate_reports", "related_reports"):
            rows = item.get(key) or []
            if isinstance(rows, list):
                yield from rows[:8]


def _quote(symbol, sample):
    received, meta = sample or (None, {})
    price = meta.get("regularMarketPrice")
    previous = meta.get("chartPreviousClose") or meta.get("previousClose")
    at = _epoch(meta.get("regularMarketTime"))
    currency = meta.get("currency")
    unit = {"^GSPC": "points", "^DJI": "points", "^IXIC": "points", "^VIX": "points",
            "EURUSD=X": "per EUR", "BTC-USD": "per BTC"}.get(symbol)
    status = "missing" if not sample else "invalid" if not finite(price) else "unknown_time" if not at else "observed"
    return {"symbol": symbol, "provider": "Yahoo Finance", "price": price if finite(price) else None,
            "previous_close": previous if finite(previous) else None,
            "currency": currency if isinstance(currency, str) and len(currency) <= 12 else None,
            "unit": unit, "quoted_at": at, "received_at": _epoch(received), "status": status}


def archive_cycle(cache, cycle, news, source, fetched, quotes, max_age):
    """Commit a complete batch or roll back. Never infer events from headline dates."""
    path = Path(cache).with_name("mimir-evidence.sqlite3")
    now = timestamp(cycle)
    if not now:
        raise ValueError("invalid collection time")
    cycle = now.isoformat()
    batch = _epoch(fetched)
    age = now.timestamp() - fetched if batch else None
    status = ("unavailable" if not news else "unknown" if age is None or age < 0
              else "stale" if age > max_age else "cached" if source == "cache" else "present")
    refs = {}
    rejected = 0
    for row in _headlines(news):
        ref = report_reference(row) if isinstance(row, dict) else None
        if not ref or not ref["title"].strip():
            rejected += 1
            continue
        observed = _utc(ref.pop("observed"))
        ref["published"] = _utc(ref["published"])
        payload = _json(ref)
        revision = _digest(payload)
        key = (revision, observed or "")
        refs[key] = (_digest(ref["url"]), payload)
    samples = {symbol: _json(_quote(symbol, sample)) for symbol, sample in quotes.items()}
    complete = not rejected and all(v and finite(v[1].get("regularMarketPrice")) for v in quotes.values())
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={512 * 1024**2 // page_size}")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS cycles_v1(
            cycle TEXT PRIMARY KEY, ingested TEXT NOT NULL, news_source TEXT,
            fetched TEXT, news_status TEXT, rejected INTEGER, missing_quotes INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS reports_v1(
            revision TEXT PRIMARY KEY, article TEXT NOT NULL, payload TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS article_v1 ON reports_v1(article)")
        db.execute("""CREATE TABLE IF NOT EXISTS sightings_v1(
            cycle TEXT, revision TEXT, observed TEXT, PRIMARY KEY(cycle, revision, observed)) WITHOUT ROWID""")
        db.execute("""CREATE TABLE IF NOT EXISTS quotes_v1(
            cycle TEXT, symbol TEXT, payload TEXT NOT NULL, PRIMARY KEY(cycle, symbol)) WITHOUT ROWID""")
        inserted = db.execute("INSERT INTO cycles_v1 VALUES (?,?,?,?,?,?,?) ON CONFLICT(cycle) DO NOTHING",
                              (cycle, datetime.now(timezone.utc).isoformat(), source, batch, status,
                               rejected, sum(v is None for v in quotes.values())))
        if inserted.rowcount:
            db.executemany("INSERT INTO reports_v1 VALUES (?,?,?) ON CONFLICT(revision) DO NOTHING",
                           ((rev, article, payload) for (rev, _), (article, payload) in refs.items()))
            db.executemany("INSERT INTO sightings_v1 VALUES (?,?,?)",
                           ((cycle, rev, observed) for rev, observed in refs))
            db.executemany("INSERT INTO quotes_v1 VALUES (?,?,?)",
                           ((cycle, symbol, payload) for symbol, payload in samples.items()))
    return complete
