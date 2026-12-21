"""Refresh a single private, disposable snapshot after collection."""
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .evidence_candidates import candidates

logger = logging.getLogger(__name__)


def refresh_queue(cache, now=None):
    cutoff = now or datetime.now(timezone.utc)
    path = Path(cache).with_name("mimir-evidence.sqlite3")
    target = path.with_name("mimir-review-queue.json")
    for hours in (24, 12, 6, 3, 1):
        try:
            result = candidates(path, (cutoff - timedelta(hours=hours)).isoformat(),
                                cutoff.isoformat(), prioritize=True)
            break
        except ValueError as exc:
            if hours == 1 or str(exc) not in {"too many revisions, narrow the window",
                                              "too many cycles, narrow the window",
                                              "too many sightings, narrow the window"}:
                raise
    result.update(window_hours=hours, selection="review_priority_v1")
    write_snapshot(target, result)
    logger.info("review_queue as_of=%s hours=%d searched=%d packets=%d",
                result["as_of"], hours, result["searched"], len(result["packets"]))
    return result


def write_snapshot(target, result):
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    if len(payload) > 4 * 1024 * 1024:
        raise ValueError("snapshot too large")
    with NamedTemporaryFile(dir=target.parent, prefix=".review-", delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(payload)
            tmp.close()
            os.replace(name, target)
        finally:
            name.unlink(missing_ok=True)
