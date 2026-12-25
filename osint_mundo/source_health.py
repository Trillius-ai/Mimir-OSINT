"""Bounded source schedules and public health metadata (no payloads or URLs)."""
import logging
import math
import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError

from .operations import dataset_result

HOUR = 3600
NEWS_REFRESH = 2 * HOUR
NEWS_MAX_AGE = 12 * HOUR
TIMELINE_REFRESH = 24 * HOUR
TIMELINE_MAX_AGE = 30 * HOUR
CONTEXT_REFRESH = 24 * HOUR
CONTEXT_MAX_AGE = 30 * HOUR
log = logging.getLogger(__name__)


def number(value):
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def retry_after(error, now):
    raw = error.headers.get("Retry-After") if error.headers else None
    if not raw:
        return None
    try:
        seconds = float(raw)
    except (ValueError, TypeError):
        try:
            stamp = parsedate_to_datetime(raw)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            seconds = stamp.timestamp() - now
        except (ValueError, TypeError, OverflowError, OSError):
            return None
    return max(0, seconds) if number(seconds) else None


def error_kind(error):
    if isinstance(error, HTTPError):
        return "rate_limited" if error.code == 429 else f"http_{error.code}"
    if isinstance(error, (ValueError, TypeError, KeyError, SyntaxError)):
        return "invalid_response"
    return "unavailable"


def due(meta, now, interval):
    return now >= max(meta.get("next_attempt") or 0, (meta.get("last_ok") or 0) + interval)


def record(meta, name, started, ended, error=None, count=None, retry_at=None, outcome=None):
    meta.update(last_attempt=started, duration_seconds=round(max(0, ended - started), 3),
                last_error=error, next_attempt=retry_at or 0)
    if error is None and outcome == "empty":
        # Transport/parse succeeded but there is no fresh observation:
        # do not advance last_ok or claim freshness.
        meta.update(count=0, failures=0, last_result="empty")
    elif error is None:
        meta.update(last_ok=ended, count=count, failures=0, last_result="ok")
    else:
        meta["failures"] = (meta.get("failures") or 0) + 1
        meta["last_result"] = error
    dataset_result(name, error, count, meta["duration_seconds"])
    log.info("source=%s outcome=%s duration_s=%s count=%s next_attempt=%s",
             name, outcome or error or "ok", meta["duration_seconds"], count, meta["next_attempt"])


def run_source(meta, name, load, interval, retry, clock=time.time, allow_empty=False):
    """Call only when due; failures preserve last successful observation."""
    started = clock()
    if not due(meta, started, interval):
        return None
    try:
        rows = load()
        if not rows and not allow_empty:
            raise ValueError("no observations")
    except Exception as error:
        ended = clock()
        delay = min(interval, retry * 2 ** min(meta.get("failures") or 0, 8))
        if isinstance(error, HTTPError):
            delay = max(delay, retry_after(error, ended) or 0)
        record(meta, name, started, ended, error_kind(error), retry_at=ended + delay)
        return None
    ended = clock()
    record(meta, name, started, ended, count=len(rows), retry_at=ended + interval,
           outcome="empty" if not rows else None)
    return rows


def public_status(meta, now, max_age):
    last_ok = meta.get("last_ok")
    age = round(now - last_ok) if number(last_ok) else None
    fresh = age is not None and 0 <= age <= max_age
    return {key: meta.get(key) for key in ("last_attempt", "last_ok", "last_error", "last_result",
            "next_attempt", "duration_seconds", "count", "failures", "regions", "missing_regions")} | {
                "age_seconds": age, "fresh": fresh,
                "status": "fresh" if fresh else "empty" if meta.get("last_result") == "empty"
                else "stale" if age is not None else "unavailable"}


def ship_data_fresh(meta, now, max_age=30 * 60):
    """Last complete AIS snapshot is fresh only if no subsequent partial failure."""
    return isinstance(meta, dict) and meta.get("status") == "ok" and (
        number(meta.get("last_ok")) and 0 <= now - meta["last_ok"] <= max_age)
