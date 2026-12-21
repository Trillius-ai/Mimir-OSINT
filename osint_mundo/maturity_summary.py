"""Periodic aggregate of 19C diagnostics, independent of HTTP requests."""
import logging
import os
import threading
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .association_controls import compare
from .association_maturity import LEVELS
from .deploy_validation import validate
from .search import open_readonly
from .state import lock, state

logger = logging.getLogger(__name__)
_guard = threading.Lock()
_next = 0.0
_validated_once = False


def summary(cache, now):
    path = Path(cache).with_name("mimir-evidence.sqlite3")
    asset = os.getenv("MIMIR_IMPACT_ASSET", "^IXIC").strip()
    benchmark = os.getenv("MIMIR_IMPACT_BENCHMARK", "^GSPC").strip()
    for days in (120, 90, 60, 30, 14, 7, 1):
        try:
            result = compare(path, (now-timedelta(days=days)).isoformat(), now.isoformat(), asset, benchmark)
            break
        except ValueError as exc:
            if days == 1 or str(exc) not in ("too many revisions, narrow the window",
                                              "too many sightings for controls"):
                raise
    data = result["maturity"]
    return dict(as_of=result["as_of"], days=days, groups=data["family_size"],
                levels={key: data["levels"][key] for key in LEVELS},
                coverage=_coverage(path, result, asset, benchmark))


def _coverage(path, result, asset, benchmark):
    """Aggregate archive coverage and why groups remain immature; no identities."""
    with closing(open_readonly(path)) as db:
        row = db.execute("""
            SELECT min(max(cycle,ingested)), max(max(cycle,ingested)),
                   count(DISTINCT substr(max(cycle,ingested),1,10)),
                   count(DISTINCT CASE WHEN news_status='present' AND COALESCE(rejected,0)=0
                       AND COALESCE(news_source,'') NOT IN ('archive_rss','cache')
                       THEN substr(max(cycle,ingested),1,10) END)
            FROM cycles_v1 WHERE max(cycle,ingested)<=?""", (result["as_of"],)).fetchone()
        quote_days = db.execute("""
            SELECT count(DISTINCT substr(max(c.cycle,c.ingested),1,10))
            FROM cycles_v1 c JOIN quotes_v1 a ON a.cycle=c.cycle AND a.symbol=?
            JOIN quotes_v1 b ON b.cycle=c.cycle AND b.symbol=?
            WHERE max(c.cycle,c.ingested)<=?""", (asset, benchmark, result["as_of"])).fetchone()[0]
    first, last, collection_days, fresh_days = row
    span = None
    if first and last:
        span = (datetime.fromisoformat(last).date() - datetime.fromisoformat(first).date()).days + 1
    groups = result["groups"]
    reasons, extended = Counter(), Counter()
    for group in groups:
        checks = group["maturity"]["checks"]
        if not group["observed"]:
            reasons["no_observed_events"] += 1
        if not group["matched"]:
            reasons["no_pairs"] += 1
        for key in ("minimum_pairs", "minimum_weeks", "half_coverage", "positive_week_majority"):
            if not checks[key]:
                reasons[key] += 1
        for key in ("extended_pairs", "extended_weeks", "both_halves_positive", "adjusted_tail"):
            if not checks[key]:
                extended[key] += 1
    return dict(first_cycle=first, last_cycle=last, span_days=span,
                collection_days=collection_days, fresh_news_days=fresh_days,
                quote_days=quote_days,
                observed_events=sum(g["observed"] for g in groups),
                matched_pairs=sum(g["matched"] for g in groups),
                best_pairs=max((g["matched"] for g in groups), default=0),
                best_weeks=max((g["maturity"]["weeks"] for g in groups), default=0),
                reasons=dict(reasons), extended_reasons=dict(extended))


def _refresh(cache):
    global _next, _validated_once
    delay = 1800
    try:
        now = datetime.now(timezone.utc)
        data = summary(cache, now)
        # First refresh after process start (a deploy) also recomputes at the
        # same cut and requires an identical aggregate; later refreshes run
        # the invariant checks only.  A failed validation keeps the previous
        # published summary instead of replacing it with inconsistent data.
        recomputed = summary(cache, now) if not _validated_once else None
        result = validate(data, recomputed)
        _validated_once = True
        data = dict(data, validation=result)
        if result["status"] != "passed":
            logger.warning("maturity_summary validation failed failures=%s",
                           ",".join(result["failures"]))
            return
        with lock:
            state["maturity_summary"] = data
        logger.info("maturity_summary as_of=%s days=%d groups=%d validation=%s checks=%d",
                    data["as_of"], data["days"], data["groups"],
                    result["status"], result["checks"])
        delay = 6 * 3600
    except Exception as exc:
        logger.warning("maturity_summary failed error=%s", type(exc).__name__)
    finally:
        _next = time.monotonic() + delay
        _guard.release()


def schedule(cache):
    if time.monotonic() < _next or not _guard.acquire(blocking=False):
        return
    try:
        threading.Thread(target=_refresh, args=(cache,), name="mimir-maturity", daemon=True).start()
    except Exception:
        _guard.release()
        logger.warning("maturity_summary worker unavailable")
