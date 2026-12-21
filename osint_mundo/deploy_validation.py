"""Aggregate-only consistency checks for the historical maturity summary.

Runs automatically on the first refresh after each process start (i.e. after
a deploy) and on every later refresh.  It never sees titles, URLs, private
identifiers or prices: it only checks the aggregate summary that is already
published, plus a deterministic recomputation on the first run.
"""
from datetime import datetime

from .association_maturity import LEVELS

_PRIVATE_KEYS = {"title", "url", "revision", "article", "pairs", "observations",
                 "groups_detail", "price", "spread_pp"}


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def validate(data, recomputed=None):
    """Return {'status', 'checks', 'failures'} with failure codes only."""
    failures = []

    def check(name, ok):
        if not ok:
            failures.append(name)
        return ok

    check("shape", isinstance(data, dict))
    if failures:
        return dict(status="failed", checks=1, failures=failures)
    try:
        datetime.fromisoformat(str(data.get("as_of")))
        as_of_ok = True
    except ValueError:
        as_of_ok = False
    check("as_of", as_of_ok)
    check("days", data.get("days") in (1, 7, 14, 30, 60, 90, 120))
    groups = data.get("groups")
    check("groups", _is_count(groups))
    levels = data.get("levels") or {}
    check("levels", set(levels) == set(LEVELS)
          and all(_is_count(levels[k]) for k in LEVELS)
          and _is_count(groups) and sum(levels.values()) == groups)
    coverage = data.get("coverage")
    if coverage is not None:
        counts = ("collection_days", "fresh_news_days", "quote_days",
                  "observed_events", "matched_pairs", "best_pairs", "best_weeks")
        check("coverage_counts", all(_is_count(coverage.get(k)) for k in counts))
        if all(_is_count(coverage.get(k)) for k in counts):
            check("coverage_order",
                  coverage["fresh_news_days"] <= coverage["collection_days"]
                  and coverage["quote_days"] <= coverage["collection_days"]
                  and coverage["matched_pairs"] <= coverage["observed_events"]
                  and coverage["best_pairs"] <= coverage["matched_pairs"])
            span = coverage.get("span_days")
            check("coverage_span", span is None or (_is_count(span)
                  and span >= coverage["collection_days"]))
        for key in ("reasons", "extended_reasons"):
            reasons = coverage.get(key) or {}
            check(key, isinstance(reasons, dict) and _is_count(groups)
                  and all(_is_count(v) and v <= groups for v in reasons.values()))
    check("privacy", not (_PRIVATE_KEYS & set(data))
          and not (_PRIVATE_KEYS & set(coverage or {})))
    if recomputed is not None:
        check("deterministic", recomputed == data)
    checks = 6 + (5 if coverage is not None else 0) + (1 if recomputed is not None else 0)
    return dict(status="failed" if failures else "passed",
                checks=checks, failures=failures)
