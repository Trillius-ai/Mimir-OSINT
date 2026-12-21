"""Read-only, descriptive market windows around an archived headline revision."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import timedelta

from .evidence_history import _reference
from .forecast_eval import finite, timestamp
from .search import open_readonly

MINUTES = (30, 60, 360, 1440)
MAX_AGE = timedelta(minutes=35)
MAX_SKEW = timedelta(minutes=5)


def _anchor(db, revision, cutoff):
    row = db.execute("SELECT payload, article FROM reports_v1 WHERE revision=?", (revision,)).fetchone()
    if not row:
        raise ValueError("revision unavailable at cutoff")
    ref, _ = _reference(*row, revision)
    first = None
    for cycle, ingested, status in db.execute("""
            SELECT c.cycle,c.ingested,c.news_status FROM sightings_v1 s
            JOIN cycles_v1 c ON s.cycle=c.cycle WHERE s.revision=? AND c.cycle<=?
            ORDER BY c.cycle""", (revision, cutoff.isoformat())):
        at, saved = timestamp(cycle), timestamp(ingested)
        if not at or not saved:
            raise ValueError("invalid cycle")
        if first and at > first[0]:
            break
        available = max(at, saved)
        if available <= cutoff and (not first or available < first[0]):
            first = (available, status)
    if first is None:
        raise ValueError("revision unavailable at cutoff")
    return first[0], dict(revision=revision, title=ref["title"], published=ref["published"],
                          first_available=first[0].isoformat(), batch_status=first[1])


def _pair(db, symbols, target, after=None):
    # Both instruments must come from the same collection, known by the deadline.
    age = MAX_AGE if after is None else min(MAX_AGE, (target - after) / 2)
    lo = (target - age).isoformat()
    rows = db.execute("""SELECT c.cycle,c.ingested,a.payload,b.payload FROM cycles_v1 c
        JOIN quotes_v1 a ON c.cycle=a.cycle AND a.symbol=?
        JOIN quotes_v1 b ON c.cycle=b.cycle AND b.symbol=?
        WHERE c.cycle BETWEEN ? AND ? ORDER BY c.cycle DESC LIMIT 100""",
                      (*symbols, lo, target.isoformat()))
    for cycle, ingested, left, right in rows:
        at, saved = timestamp(cycle), timestamp(ingested)
        if not at or not saved or max(at, saved) > target:
            continue
        pair = [json.loads(left), json.loads(right)]
        times = []
        for symbol, q in zip(symbols, pair):
            if not isinstance(q, dict) or q.get("symbol") != symbol or q.get("status") != "observed":
                break
            quoted, received = timestamp(q.get("quoted_at")), timestamp(q.get("received_at"))
            if not quoted or not received or not target - age <= quoted <= received <= at:
                break
            if after is not None and quoted <= after + (target - after) / 2:
                break
            if not finite(q.get("price")) or q["price"] <= 0 or not q.get("currency"):
                break
            times.append(quoted)
        if len(times) == 2 and abs(times[0] - times[1]) <= MAX_SKEW:
            return dict(cycle=cycle, ingested=ingested, quotes=pair)
    return None


def _window(db, symbols, anchor, cutoff, base, minutes):
    target = anchor + timedelta(minutes=minutes)
    result = dict(minutes=minutes, target=target.isoformat())
    if target > cutoff:
        return dict(result, status="pending")
    if not base:
        return dict(result, status="no_baseline")
    end = _pair(db, symbols, target, anchor)
    if not end:
        return dict(result, status="no_aligned_quotes")
    returns = []
    for a, b in zip(base["quotes"], end["quotes"]):
        if any(a.get(k) != b.get(k) for k in ("currency", "unit", "provider")):
            return dict(result, status="metadata_change")
        change = (b["price"] / a["price"] - 1) * 100
        if not finite(change):
            return dict(result, status="invalid_return")
        returns.append(change)
    if base["quotes"][0]["currency"] != base["quotes"][1]["currency"]:
        return dict(result, status="currency_mismatch")
    return dict(result, status="observed", endpoint=end, asset_pct=round(returns[0], 6),
                benchmark_pct=round(returns[1], 6), spread_pp=round(returns[0] - returns[1], 6))


def study(path, revision, asset, benchmark, as_of):
    cutoff = timestamp(as_of)
    if not cutoff or not asset or not benchmark or asset == benchmark:
        raise ValueError("provide a zoned cutoff and two distinct symbols")
    symbols = (asset, benchmark)
    with closing(open_readonly(path)) as db:
        db.execute("BEGIN")
        anchor, event = _anchor(db, revision, cutoff)
        base = _pair(db, symbols, anchor)
        windows = [_window(db, symbols, anchor, cutoff, base, m) for m in MINUTES]
    return dict(version=1, as_of=cutoff.isoformat(), event=event, asset=asset, benchmark=benchmark,
                baseline=base, windows=windows, causal_attribution=False, factual_verification=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    for key in ("revision", "asset", "benchmark", "as-of"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    try:
        result = study(args.database, args.revision, args.asset, args.benchmark, args.as_of)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (sqlite3.Error, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
