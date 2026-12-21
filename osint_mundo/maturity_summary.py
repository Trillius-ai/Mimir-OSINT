"""Periodic aggregate of 19C diagnostics, independent of HTTP requests."""
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .association_controls import compare
from .association_maturity import LEVELS
from .state import lock, state

logger = logging.getLogger(__name__)
_guard = threading.Lock()
_next = 0.0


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
                levels={key: data["levels"][key] for key in LEVELS})


def _refresh(cache):
    global _next
    delay = 1800
    try:
        data = summary(cache, datetime.now(timezone.utc))
        with lock:
            state["maturity_summary"] = data
        logger.info("maturity_summary as_of=%s days=%d groups=%d", data["as_of"], data["days"], data["groups"])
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
