"""Conservative evaluation of prospective forecasts and calibration summaries."""
import math
from datetime import datetime, timedelta, timezone

MODEL_VERSION = 2


def timestamp(raw):
    if not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def daily_index_prior(rows, now, formula_version):
    """At most one value per UTC day; only earlier complete observations."""
    latest = {}
    for row in rows:
        t = timestamp(row.get("t"))
        if (t is None or t >= now or t.date() >= now.date()
                or row.get("v") != formula_version or not finite(row.get("index"))):
            continue
        if t.date() not in latest or t > latest[t.date()][0]:
            latest[t.date()] = (t, row["index"])
    return [v for _, v in sorted(latest.values())]


def earthquake_observation(quakes, collected_at, complete):
    """Only dated events from a current USGS batch count as evidence."""
    end = timestamp(collected_at)
    events = set()
    for q in quakes:
        t = timestamp(q.get("time"))
        if end and t and end - timedelta(days=1) <= t <= end and finite(q.get("mag")) and q["mag"] >= 6:
            events.add(t.isoformat())
    return {"m6_times": sorted(events), "quake_complete": bool(complete), "quake_observed": collected_at}


def seismic_outcome(forecast, observations):
    """1 for a timed event in (issue, deadline]; 0 only for full feed coverage.

    Complete rolling 24-hour USGS snapshots must cover the entire interval.
    An incomplete feed may supply positive evidence, never negative evidence.
    """
    start = timestamp(forecast.get("created"))
    end = timestamp(forecast.get("resolve_at"))
    if start is None or end is None or end <= start:
        return None
    windows = []
    for row in observations:
        observed = timestamp(row.get("quake_observed"))
        if observed is None or observed < start or observed > end + timedelta(hours=2):
            continue
        for raw in row.get("m6_times") or []:
            event = timestamp(raw)
            if event and start < event <= end and event <= observed:
                return 1
        if row.get("quake_complete") is True:
            windows.append((observed - timedelta(days=1), observed))
    covered = start
    for a, b in sorted(windows):
        if a <= covered:
            covered = max(covered, b)
            if covered >= end:
                return 0
    return None


def calibration(forecasts):
    """Score only terminal, comparable model versions; never mix legacy scores."""
    groups = {}
    for f in forecasts:
        if f.get("model_version") != MODEL_VERSION:
            continue
        key = str(f.get("id", "")).split("-", 1)[0]
        if not key:
            continue
        g = groups.setdefault(key, {"resolved": 0, "open": 0, "indeterminate": 0,
                                    "sum": 0.0, "base": 0.0, "bins": [[0, 0.0, 0] for _ in range(5)]})
        outcome, p, base = f.get("outcome"), f.get("prob"), f.get("baseline")
        if f.get("indeterminate"):
            g["indeterminate"] += 1
        elif outcome is None:
            g["open"] += 1
        elif (outcome in (0, 1) and finite(p) and finite(base)
              and 0 <= p <= 1 and 0 <= base <= 1):
            g["resolved"] += 1
            g["sum"] += (p - outcome) ** 2
            g["base"] += (base - outcome) ** 2
            b = g["bins"][min(4, int(p * 5))]
            b[0] += 1
            b[1] += p
            b[2] += outcome
    result = {}
    for key, g in groups.items():
        n = g["resolved"]
        result[key] = {"resolved": n, "open": g["open"], "indeterminate": g["indeterminate"],
                       "brier": round(g["sum"] / n, 4) if n else None,
                       "baseline": round(g["base"] / n, 4) if n else None,
                       "skill": round(1 - g["sum"] / g["base"], 4) if n and g["base"] > 0 else None,
                       "sample": "limited" if n < 30 else "descriptive",
                       "bins": [{"range": [i / 5, (i + 1) / 5], "n": b[0],
                                 "mean_probability": round(b[1] / b[0], 4) if b[0] else None,
                                 "observed_rate": round(b[2] / b[0], 4) if b[0] else None}
                                for i, b in enumerate(g["bins"])]}
    return {"model_version": MODEL_VERSION, "groups": result,
            "legacy_count": sum(f.get("model_version") != MODEL_VERSION for f in forecasts)}
