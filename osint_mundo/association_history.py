"""Descriptive replay of current asset rules on first archived arrivals."""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta
from statistics import median

from .asset_context import select_assets
from .corroboration import _signals
from .evidence_history import _reference
from .forecast_eval import timestamp
from .market_events import MINUTES, _pair, _window
from .search import open_readonly

MIN_SAMPLE = 30
MAX_ROWS = 10000


def _arrivals(db, start, end):
    # Apply the lower bound after ranking so cached revisions cannot re-enter.
    return db.execute("""
        WITH ranked AS (
            SELECT s.revision, c.news_status, max(c.cycle,c.ingested) AS available,
                   row_number() OVER (PARTITION BY s.revision ORDER BY max(c.cycle,c.ingested),c.cycle) AS n
            FROM sightings_v1 s JOIN cycles_v1 c ON c.cycle=s.cycle
            WHERE c.cycle<=? AND c.ingested<=?)
        SELECT a.revision,a.available,a.news_status,r.article,r.payload FROM ranked a
        JOIN reports_v1 r ON r.revision=a.revision
        WHERE a.n=1 AND a.available>=? ORDER BY a.available,a.revision LIMIT ?""",
                      (end, end, start, MAX_ROWS + 1))


def _summary(key, rows):
    rule, asset, benchmark, minutes, proxy, hypothesis = key
    counts = Counter(r["status"] for r in rows)
    observed = [r for r in rows if r["status"] == "observed"]
    spreads = [r["spread_pp"] for r in observed]
    above = sum(v > 0 for v in spreads)
    below = sum(v < 0 for v in spreads)
    n = len(spreads)
    return dict(rule=rule, asset=asset, benchmark=benchmark, minutes=minutes,
                proxy=proxy, hypothesis=hypothesis, total=len(rows), statuses=dict(counts),
                used=n, above=above, below=below, equal=n-above-below,
                median_asset_pct=median(r["asset_pct"] for r in observed) if n else None,
                median_spread_pp=median(spreads) if n else None,
                median_abs_spread_pp=median(map(abs, spreads)) if n else None,
                sample="descriptive" if n >= MIN_SAMPLE else "insufficient",
                dominant_share=max(above, below)/n if n >= MIN_SAMPLE else None,
                observations=rows)


def replay(path, start, as_of, asset="^IXIC", benchmark="^GSPC"):
    begin, cutoff = timestamp(start), timestamp(as_of)
    if not begin or not cutoff or begin > cutoff or cutoff - begin > timedelta(days=120):
        raise ValueError("expected an ordered zoned window up to 120 days")
    if not asset.strip() or not benchmark.strip() or asset == benchmark:
        raise ValueError("two distinct instruments required")
    groups = defaultdict(list)
    last_end = {}
    seen = set()
    counts = Counter()
    with closing(open_readonly(path)) as db:
        db.execute("BEGIN")
        for rev, available, status, article, payload in _arrivals(db, begin.isoformat(), cutoff.isoformat()):
            counts["arrivals"] += 1
            if counts["arrivals"] > MAX_ROWS:
                raise ValueError("too many revisions, narrow the window")
            ref, _ = _reference(payload, article, rev)
            anchor = timestamp(available)
            published = timestamp(ref.get("published"))
            if status != "present" or (published and published > anchor):
                counts["ineligible"] += 1
                continue
            matches = select_assets(ref["title"])[:2]
            if not matches:
                counts["unmatched"] += 1
                continue
            wording = _signals(ref)["wording"]
            keys = {("article", article), ("wording", wording)}
            duplicate = bool(keys & seen)
            seen.update(keys)
            if duplicate:
                counts["duplicate"] += 1
                continue
            counts["matched"] += 1
            for match in matches:
                symbol = match["asset"]
                pair = (symbol, benchmark if symbol != benchmark else asset)
                base = _pair(db, pair, anchor)
                for minutes in MINUTES:
                    key = (match["rule"], *pair, minutes, match["proxy"], match.get("hypothesis", False))
                    row = _window(db, pair, anchor, cutoff, base, minutes)
                    item = dict(revision=rev, available=available, status=row["status"])
                    if row["status"] == "observed":
                        first = min(timestamp(q["quoted_at"]) for q in base["quotes"])
                        end = max(timestamp(q["quoted_at"]) for q in row["endpoint"]["quotes"])
                        if key in last_end and first < last_end[key]:
                            item["status"] = "overlap"
                        else:
                            last_end[key] = end
                            item.update(asset_pct=row["asset_pct"], benchmark_pct=row["benchmark_pct"],
                                        spread_pp=row["spread_pp"])
                    groups[key].append(item)
    return dict(version=1, start=begin.isoformat(), as_of=cutoff.isoformat(), minimum=MIN_SAMPLE,
                counts=dict(counts), groups=[_summary(k, groups[k]) for k in sorted(groups)],
                retrospective=True, causal_attribution=False, affects_risk=False, predictive_validation=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--asset", default="^IXIC")
    parser.add_argument("--benchmark", default="^GSPC")
    args = parser.parse_args()
    try:
        result = replay(args.database, args.start, args.as_of, args.asset, args.benchmark)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (sqlite3.Error, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
