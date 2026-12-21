"""Audit paired US index coverage and recover historical gaps in a separate archive."""
import argparse
import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .forecast_eval import finite, timestamp
from .search import open_readonly

SYMBOLS = ("^GSPC", "^IXIC", "^DJI")
HOLIDAYS = {
    2026: {"01-01", "01-19", "02-16", "04-03", "05-25", "06-19", "07-03", "09-07", "11-26", "12-25"},
    2027: {"01-01", "01-18", "02-15", "03-26", "05-31", "06-18", "07-05", "09-06", "11-25", "12-24"},
}
EARLY = {"2026-11-27", "2026-12-24", "2027-11-26"}
FIELDS = ["symbol", "quoted_at", "price", "currency", "unit", "provider"]


def _now():
    return datetime.now(timezone.utc)


def session(dt):
    if dt.tzinfo is None:
        raise ValueError("timezone required")
    try:
        local = dt.astimezone(ZoneInfo("America/New_York"))
    except ZoneInfoNotFoundError:
        # Minimal Alpine image may only ship Europe/Lisbon. UTC transition instants.
        utc = dt.astimezone(timezone.utc)
        summer = {2026: ((3, 8, 7), (11, 1, 6)), 2027: ((3, 14, 7), (11, 7, 6))}
        start, end = summer.get(utc.year, ((1, 1, 0), (1, 1, 0)))
        daylight = start <= (utc.month, utc.day, utc.hour) < end
        local = utc.astimezone(timezone(timedelta(hours=-4 if daylight else -5)))
    if local.year not in HOLIDAYS:
        return "unknown"
    if local.weekday() >= 5:
        return "weekend"
    if local.strftime("%m-%d") in HOLIDAYS[local.year]:
        return "holiday"
    close = time(13 if local.date().isoformat() in EARLY else 16)
    return "regular" if time(9, 30) <= local.time() < close else "outside"


def sidecar(cache):
    return Path(cache).with_name("mimir-market-history.sqlite3")


def recover(cache, source):
    """Atomic CSV import. The live archive is never opened for writing."""
    path = sidecar(cache)
    if path.resolve() in (Path(cache).resolve(), Path(source).resolve()) or path.is_symlink():
        raise ValueError("invalid archive path")
    if not Path(cache).is_file():
        raise ValueError("archive missing")
    if path.exists() and (path.samefile(cache) or path.samefile(source)):
        raise ValueError("history must be separate")
    added = total = 0
    now = _now()
    with open(source, encoding="utf-8-sig", newline="") as stream, closing(sqlite3.connect(path)) as db, db:
        rows = csv.DictReader(stream)
        if rows.fieldnames != FIELDS:
            raise ValueError("unexpected CSV header")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS recovered_v1(
            symbol TEXT, quoted_at TEXT, provider TEXT, price REAL NOT NULL, imported_at TEXT NOT NULL,
            PRIMARY KEY(symbol,quoted_at,provider)) WITHOUT ROWID""")
        for total, row in enumerate(rows, 1):
            if total > 100000 or None in row or None in row.values():
                raise ValueError("invalid or oversized CSV")
            at = timestamp(row["quoted_at"])
            provider = row["provider"].strip()
            price = float(row["price"])
            if (not at or at > now or row["symbol"] not in SYMBOLS or row["currency"] != "USD"
                    or row["unit"] != "points" or not 1 <= len(provider) <= 100
                    or not finite(price) or price <= 0):
                raise ValueError(f"invalid observation at line {rows.line_num}")
            key = row["symbol"], at.isoformat(), provider
            existing = db.execute("SELECT price FROM recovered_v1 WHERE symbol=? AND quoted_at=? AND provider=?",
                                  key).fetchone()
            if existing and existing[0] != price:
                raise ValueError(f"conflicting observation at line {rows.line_num}")
            if not existing:
                db.execute("INSERT INTO recovered_v1 VALUES (?,?,?,?,?)", (*key, price, now.isoformat()))
                added += 1
        if not total:
            raise ValueError("empty CSV")
    return dict(rows=total, added=added, duplicates=total - added)


def _live(cache, start, end, pair, width):
    data = {s: {} for s in pair}
    rejected = Counter()
    with closing(open_readonly(cache)) as db:
        rows = db.execute("""SELECT q.symbol,q.payload,c.cycle,c.ingested FROM quotes_v1 q
            JOIN cycles_v1 c ON c.cycle=q.cycle WHERE c.cycle BETWEEN ? AND ?
            AND q.symbol IN (?,?) ORDER BY c.cycle""", (start.isoformat(), end.isoformat(), *pair))
        for symbol, payload, cycle, ingested in rows:
            at, saved = timestamp(cycle), timestamp(ingested)
            if not at or not saved or saved > end:
                rejected["unavailable"] += 1
                continue
            q = json.loads(payload)
            quoted, received = timestamp(q.get("quoted_at")), timestamp(q.get("received_at"))
            if (q.get("symbol") != symbol or q.get("currency") != "USD" or q.get("unit") != "points"
                    or q.get("status") != "observed" or not finite(q.get("price")) or q["price"] <= 0
                    or not quoted or not received or not quoted <= received <= at):
                rejected["invalid_or_missing"] += 1
            elif max(at, saved) - quoted > width:
                rejected["late"] += 1
            elif start <= quoted < end:
                if quoted in data[symbol]:
                    rejected["repeated" if data[symbol][quoted] == q["price"] else "conflict"] += 1
                    if data[symbol][quoted] != q["price"]:
                        data[symbol][quoted] = None
                else:
                    data[symbol][quoted] = q["price"]
    return {s: {t for t, p in values.items() if p is not None} for s, values in data.items()}, dict(rejected)


def _historical(cache, start, end, pair, provider, audit):
    data = {s: set() for s in pair}
    if provider:
        with closing(open_readonly(sidecar(cache))) as db:
            rows = db.execute("""SELECT symbol,quoted_at FROM recovered_v1
                WHERE provider=? AND symbol IN (?,?) AND quoted_at>=? AND quoted_at<? AND imported_at<=?""",
                              (provider, *pair, start.isoformat(), end.isoformat(), audit.isoformat()))
            for symbol, raw in rows:
                data[symbol].add(timestamp(raw))
    return data


def _aligned(left, right):
    right = sorted(right)
    i = 0
    for a in sorted(left):
        while i < len(right) and right[i] < a - timedelta(minutes=5):
            i += 1
        if i < len(right) and right[i] <= a + timedelta(minutes=5):
            return True
    return False


def coverage(cache, start, end, pair, minutes=30, provider=None):
    begin, stop = timestamp(start), timestamp(end)
    audit = _now()
    width = timedelta(minutes=minutes)
    if (not begin or not stop or not begin < stop <= audit
            or stop - begin > timedelta(days=120) or minutes not in (5, 30)
            or any(t.second or t.microsecond or t.minute % minutes for t in (begin, stop))
            or len(pair) != 2 or len(set(pair)) != 2 or not set(pair) <= set(SYMBOLS)):
        raise ValueError("expected two distinct US indices and aligned past UTC boundaries within 120 days")
    live, rejected = _live(cache, begin, stop, pair, width)
    extra = _historical(cache, begin, stop, pair, provider, audit)
    buckets = {}
    for symbol in pair:
        for t in live[symbol] | extra[symbol]:
            key = (t - begin) // width
            buckets.setdefault((key, symbol), set()).add(t)
    sessions, counts, gaps = Counter(), Counter(), []
    for i in range((stop - begin) // width):
        at = begin + i * width
        state = session(at)
        sessions[state] += 1
        if state != "regular":
            continue
        a, b = [buckets.get((i, s), set()) for s in pair]
        x, y = a & live[pair[0]], b & live[pair[1]]
        if _aligned(x, y):
            counts["aligned"] += 1
            continue
        reason = "skew" if x and y else "missing_both" if not x and not y else "missing_" + pair[1 if x else 0]
        counts[reason] += 1
        recovered = _aligned(a, b)
        if recovered:
            counts["recoverable"] += 1
        if len(gaps) < 100:
            gaps.append(dict(start=at.isoformat(), reason=reason, historical_pair=recovered))
    n = sessions["regular"]
    return dict(symbols=pair, start=begin.isoformat(), end=stop.isoformat(), minutes=minutes,
                sessions=dict(sessions), counts=dict(counts), excluded_quotes=rejected,
                live_pct=round(100 * counts["aligned"] / n, 2) if n else None,
                historical_provider=provider, audited_at=audit.isoformat(), gaps=gaps, truncated=n - counts["aligned"] > len(gaps))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("import-csv").add_argument("csv", type=Path)
    report = modes.add_parser("report")
    report.add_argument("--start", required=True)
    report.add_argument("--end", required=True)
    report.add_argument("--pair", nargs=2, default=SYMBOLS[:2], choices=SYMBOLS)
    report.add_argument("--minutes", type=int, default=30, choices=(5, 30))
    report.add_argument("--provider")
    args = parser.parse_args()
    try:
        if args.action == "import-csv":
            result = recover(args.database, args.csv)
        else:
            result = coverage(args.database, args.start, args.end, args.pair, args.minutes, args.provider)
        print(json.dumps(result, allow_nan=False))
    except (ValueError, sqlite3.Error, OSError, csv.Error, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
