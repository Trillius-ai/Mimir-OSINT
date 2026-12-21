"""Descriptive weekly controls for observed phase 19A intervals."""
import argparse
import json
import sqlite3
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta
from statistics import median

from .asset_context import select_assets
from .association_history import MIN_SAMPLE, replay
from .association_maturity import annotate
from .evidence_history import _reference
from .forecast_eval import timestamp
from .market_coverage import SYMBOLS, session
from .market_events import _pair, _window
from .market_model import _metadata
from .search import open_readonly

WEEKS = 16
GAP = timedelta(minutes=150)


def _coverage(db, start, end):
    fresh, hits, cache = [], defaultdict(list), {}
    rows = db.execute("""
        SELECT max(c.cycle,c.ingested) AS available,c.news_status,c.news_source,c.rejected,
               r.revision,r.article,r.payload
        FROM cycles_v1 c JOIN sightings_v1 s ON c.cycle=s.cycle
        JOIN reports_v1 r ON s.revision=r.revision
        WHERE max(c.cycle,c.ingested) BETWEEN ? AND ? ORDER BY available
        LIMIT 500001""", (start.isoformat(), end.isoformat()))
    for i, (raw, status, source, rejected, rev, article, payload) in enumerate(rows):
        if i >= 500000:
            raise ValueError("too many sightings for controls")
        at = timestamp(raw)
        if status == "present" and not rejected and source not in ("archive_rss", "cache"):
            if not fresh or fresh[-1] != at:
                fresh.append(at)
        if rev not in cache:
            ref, _ = _reference(payload, article, rev)
            cache[rev] = [m["asset"] for m in select_assets(ref["title"])]
        for asset in cache[rev]:
            if not hits[asset] or hits[asset][-1] != at:
                hits[asset].append(at)
    return fresh, hits


def _screen(fresh, hits, first, last):
    left = bisect_right(fresh, first) - 1
    right = bisect_left(fresh, last)
    if left < 0 or right >= len(fresh):
        return "missing_coverage"
    if any(fresh[i+1] - fresh[i] > GAP for i in range(left, right)):
        return "missing_coverage"
    if bisect_left(hits, fresh[left]) < bisect_right(hits, fresh[right]):
        return "associated_headline"
    return None


def _match(db, group, fresh, hits):
    pair = group["asset"], group["benchmark"]
    minutes = group["minutes"]
    span = timedelta(minutes=minutes)
    pairs, used, rejected = [], [], Counter()
    for item in group["observations"]:
        if item["status"] != "observed":
            continue
        anchor = timestamp(item["available"])
        base = _pair(db, pair, anchor)
        actual = _window(db, pair, anchor, anchor + span, base, minutes)
        if actual["status"] != "observed" or actual["spread_pp"] != item["spread_pp"]:
            raise ValueError("archive changed during replay")
        for weeks in range(1, WEEKS + 1):
            at = anchor - timedelta(weeks=weeks)
            if any(s in SYMBOLS for s in pair) and any(
                    session(at + offset) == "unknown" or session(at + offset) != session(anchor + offset)
                    for offset in (timedelta(), span)):
                rejected["session"] += 1
                continue
            earlier = _pair(db, pair, at)
            row = _window(db, pair, at, anchor, earlier, minutes)
            if row["status"] != "observed":
                rejected[row["status"]] += 1
                continue
            if _metadata(earlier) != _metadata(base):
                rejected["metadata"] += 1
                continue
            if any(abs(timestamp(q["quoted_at"]) + timedelta(weeks=weeks) - timestamp(r["quoted_at"]))
                   > timedelta(minutes=5) for left, right in ((earlier, base), (row["endpoint"], actual["endpoint"]))
                   for q, r in zip(left["quotes"], right["quotes"])):
                rejected["timing"] += 1
                continue
            first = min(timestamp(q["quoted_at"]) for q in earlier["quotes"])
            last = max(timestamp(q["quoted_at"]) for q in row["endpoint"]["quotes"])
            reason = _screen(fresh, hits[pair[0]], first, at + span)
            if reason:
                rejected[reason] += 1
                continue
            if any(first < b and last > a for a, b in used):
                rejected["overlap"] += 1
                continue
            used.append((first, last))
            delta = round(abs(item["spread_pp"]) - abs(row["spread_pp"]), 6)
            pairs.append(dict(revision=item["revision"], event=anchor.isoformat(), control=at.isoformat(),
                              event_pp=item["spread_pp"], control_pp=row["spread_pp"], delta_abs_pp=delta))
            break
    n = len(pairs)
    larger = sum(p["delta_abs_pp"] > 0 for p in pairs)
    return dict(**{k: group[k] for k in ("rule", "asset", "benchmark", "minutes", "proxy", "hypothesis")},
                observed=group["used"], matched=n, unmatched=group["used"]-n, rejected_attempts=dict(rejected),
                larger=larger, larger_share=larger/n if n >= MIN_SAMPLE else None,
                median_delta_abs_pp=median(p["delta_abs_pp"] for p in pairs) if n else None, pairs=pairs)


def compare(path, start, as_of, asset="^IXIC", benchmark="^GSPC"):
    events = replay(path, start, as_of, asset, benchmark)
    with closing(open_readonly(path)) as db:
        db.execute("BEGIN")
        fresh, hits = [], defaultdict(list)
        if any(g["used"] for g in events["groups"]):
            fresh, hits = _coverage(db, timestamp(start) - timedelta(weeks=WEEKS, days=1), timestamp(as_of))
        groups = [_match(db, g, fresh, hits) for g in events["groups"]]
    return dict(version=1, start=events["start"], as_of=events["as_of"], groups=groups, maturity=annotate(groups),
                weeks=WEEKS, minimum=MIN_SAMPLE, retrospective=True, causal_attribution=False,
                predictive_validation=False, affects_risk=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--asset", default="^IXIC")
    parser.add_argument("--benchmark", default="^GSPC")
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.database, args.start, args.as_of, args.asset, args.benchmark),
                         sort_keys=True, allow_nan=False))
    except (sqlite3.Error, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
