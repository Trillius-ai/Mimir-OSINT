"""Offline market-model diagnostics around first archived availability."""
import argparse
import json
import math
import sqlite3
from contextlib import closing
from datetime import timedelta
from statistics import StatisticsError, linear_regression

from .forecast_eval import timestamp
from .market_events import MINUTES, _anchor, _pair, _window
from .search import open_readonly

MIN_SAMPLE = 30
LOOKBACK_DAYS = 120


def _metadata(pair):
    return [(q.get("currency"), q.get("provider"), q.get("unit")) for q in pair["quotes"]]


def _prior(db, symbols, anchor, base, minutes):
    start = anchor - timedelta(minutes=minutes)
    earlier = _pair(db, symbols, start)
    result = _window(db, symbols, start, anchor, earlier, minutes)
    if result["status"] == "observed" and result["endpoint"] != base:
        return {"status": "unaligned_baseline"}
    return dict(result, baseline=earlier)


def _sample(db, symbols, anchor, base, minutes):
    # Same UTC slot, leaving at least 48 hours clear before the event.
    # A two-day stride prevents overlap of actual 24-hour quote intervals.
    step = 2 if minutes == 1440 else 1
    sample = []
    for days in range(3, LOOKBACK_DAYS + 1, step):
        start = anchor - timedelta(days=days)
        earlier = _pair(db, symbols, start)
        if not earlier or _metadata(earlier) != _metadata(base):
            continue
        row = _window(db, symbols, start, anchor, earlier, minutes)
        if row["status"] == "observed":
            sample.append((row["benchmark_pct"], row["asset_pct"], start.isoformat()))
    return sample


def _estimate(sample, row):
    info = dict(n=len(sample), minimum=MIN_SAMPLE)
    if len(sample) < MIN_SAMPLE:
        return dict(info, status="insufficient_history")
    x, y, dates = zip(*sample)
    if max(x) - min(x) < 1e-6:
        return dict(info, status="flat_benchmark")
    try:
        beta, alpha = linear_regression(x, y)
        expected = alpha + beta * row["benchmark_pct"]
        abnormal = row["asset_pct"] - expected
        if not all(math.isfinite(z) for z in (alpha, beta, expected, abnormal)):
            return dict(info, status="unstable_fit")
    except (StatisticsError, OverflowError, ValueError, ZeroDivisionError):
        return dict(info, status="unstable_fit")
    return dict(info, status="estimated", first_start=min(dates), last_start=max(dates),
                alpha_pct=alpha, beta=beta, expected_pct=round(expected, 6),
                abnormal_pp=round(abnormal, 6),
                extrapolated=not min(x) <= row["benchmark_pct"] <= max(x))


def _context(db, revision, anchor, cutoff):
    # Group before filtering the lower bound so recurring cached rows stay old.
    start = (anchor - timedelta(days=1)).isoformat()
    end = min(cutoff, anchor + timedelta(days=1)).isoformat()
    rows = db.execute("""WITH arrivals AS (
        SELECT s.revision, min(max(c.cycle,c.ingested)) AS first_at
        FROM sightings_v1 s JOIN cycles_v1 c ON c.cycle=s.cycle
        WHERE c.cycle<=? AND c.ingested<=? AND s.revision<>?
        GROUP BY s.revision)
        SELECT a.revision,a.first_at,r.article,r.payload FROM arrivals a
        JOIN reports_v1 r ON r.revision=a.revision
        WHERE a.first_at BETWEEN ? AND ? ORDER BY a.first_at,a.revision LIMIT 201""",
                      (end, end, revision, start, end)).fetchall()
    article = db.execute("SELECT article FROM reports_v1 WHERE revision=?", (revision,)).fetchone()[0]
    items = []
    for rev, first_at, other, payload in rows[:200]:
        items.append(dict(revision=rev, first_available=first_at, same_article=article == other,
                          title=json.loads(payload)["title"],
                          offset_minutes=round((timestamp(first_at) - anchor).total_seconds() / 60, 3)))
    return dict(start=start, end=end, truncated=len(rows) > 200, revisions=items)


def analyse(path, revision, asset, benchmark, as_of):
    cutoff = timestamp(as_of)
    if not cutoff or not asset or not benchmark or asset == benchmark:
        raise ValueError("provide a zoned cutoff and two distinct symbols")
    symbols = (asset, benchmark)
    with closing(open_readonly(path)) as db:
        db.execute("BEGIN")
        anchor, event = _anchor(db, revision, cutoff)
        base = _pair(db, symbols, anchor)
        windows = []
        for minutes in MINUTES:
            post = _window(db, symbols, anchor, cutoff, base, minutes)
            prior = _prior(db, symbols, anchor, base, minutes)
            model = {"status": post["status"]}
            if post["status"] == "observed":
                model = _estimate(_sample(db, symbols, anchor, base, minutes), post)
            windows.append(dict(minutes=minutes, prior=prior, post=post, model=model))
        context = _context(db, revision, anchor, cutoff)
    return dict(version=1, asset=asset, benchmark=benchmark, event=event, baseline=base,
                as_of=cutoff.isoformat(), windows=windows, contemporaneous=context,
                causal_attribution=False, factual_verification=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    for key in ("revision", "asset", "benchmark", "as-of"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    try:
        result = analyse(args.database, args.revision, args.asset, args.benchmark, args.as_of)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (sqlite3.Error, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
