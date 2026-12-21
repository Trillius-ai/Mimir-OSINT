"""Private, retrospective comparison. Never feed this back into scoring."""
import json
from pathlib import Path

from .corroboration import assess
from .evidence_history import history
from .forecast_eval import finite, timestamp
from .history import FORMULA_VERSION
from .review_queue import write_snapshot

LIMIT = 512 * 1024


def _reviews(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except FileNotFoundError:
        return {}, "absent"
    except OSError:
        return {}, "unreadable"
    try:
        data = json.loads(raw) if len(raw) <= LIMIT else None
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or len(data) > 20:
        return {}, "invalid"
    return data, "loaded"


def _claim(report, reviews, snapshot):
    rev = report["revision"]
    if rev not in reviews:
        return "unreviewed"
    try:
        review = reviews[rev]
        if not isinstance(review, dict):
            return "invalid_review"
        result = assess(snapshot, review)
        selected = result["references"].get(rev)
        if not selected:
            return "invalid_review"
        if result["status"] != "corroborated_by_review":
            return result["status"]
        if selected["stance"] != "supports" or report["flags"]:
            return "limited"
        return "corroborated_by_review"
    except (ValueError, RecursionError):
        return "invalid_review"


def _risk_by_cycle(rows):
    points = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cycle, recorded = timestamp(row.get("cycle")), timestamp(row.get("t"))
        if not cycle:
            continue
        value = row.get("index")
        valid = (cycle not in points and recorded and recorded <= cycle
                 and row.get("v") == FORMULA_VERSION and row.get("coverage") == 100
                 and row.get("stale") == [] and not row.get("provisional")
                 and finite(value) and 0 <= value <= 100)
        points[cycle] = value if valid else None
    return points


def _comparison(market, claim, points):
    windows = []
    for window in market["windows"]:
        row = dict(minutes=window["minutes"], market_status=window["status"], status="market_unavailable")
        windows.append(row)
        if window["status"] != "observed":
            continue
        row.update(asset_pct=window["asset_pct"], benchmark_pct=window["benchmark_pct"],
                   spread_pp=window["spread_pp"])
        start = timestamp(market["baseline"]["cycle"])
        end = timestamp(window["endpoint"]["cycle"])
        before, after = points.get(start), points.get(end)
        if before is None or after is None or not start < end <= timestamp(market["as_of"]):
            row["status"] = "risk_unavailable"
            continue
        row["index_delta"] = round(after - before, 6)
        row["status"] = ("reviewed_context" if claim == "corroborated_by_review"
                         else "insufficient_evidence")
    return dict(asset=market["asset"], benchmark=market["benchmark"], windows=windows)


def refresh_reliability(cache, impacts, risk_history):
    root = Path(cache).parent
    reviews, source = _reviews(root / "mimir-reviews.json")
    snapshot = None
    if reviews:
        snapshot = history(root / "mimir-evidence.sqlite3", impacts["start"], impacts["as_of"])
    points = _risk_by_cycle(risk_history)
    rows = []
    for report, context in zip(impacts["reports"], impacts["asset_context"], strict=True):
        if report["revision"] != context["revision"] or report["as_of"] != impacts["as_of"]:
            raise ValueError("inconsistent evidence")
        claim = _claim(report, reviews, snapshot)
        specific = [dict(rule=c["rule"], hypothesis=bool(c.get("hypothesis")), proxy=bool(c.get("proxy")),
                         **_comparison(c["market"], claim, points)) for c in context["comparisons"]]
        rows.append(dict(revision=report["revision"], claim=claim,
                         general=_comparison(report["market"], claim, points), specific=specific))
    result = dict(version=1, as_of=impacts["as_of"], start=impacts["start"], review_source=source,
                  reports=rows, affects_risk=False, causal_attribution=False, factual_verification=False)
    write_snapshot(root / "mimir-reliability.json", result)
    return result
