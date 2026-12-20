"""Conservative source circuit breakers and loop supervision."""
import logging
import threading
import time
from contextlib import contextmanager
from http.client import HTTPException
from urllib.error import HTTPError, URLError

from .operations import HOSTS, failure, observe, origin
from .source_health import retry_after

log = logging.getLogger(__name__)
THRESHOLD = 3
BASE_DELAY = 60
MAX_DELAY = 30 * 60


class SourcePaused(RuntimeError):
    """No network request was made because the origin is in cooldown."""


class Breakers:
    """One bounded state per configured public origin; one half-open probe."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        self.clock = clock
        self.wall = wall
        self.lock = threading.Lock()
        self.rows = {}

    def enter(self, name):
        # GDELT DOC already has its own persistent, endpoint-aware breaker.
        # Unknown/private origins must not share a single circuit.
        if name not in HOSTS or name == "api.gdeltproject.org":
            return None
        with self.lock:
            row = self.rows.setdefault(name, {
                "failures": 0, "until": 0.0, "generation": 0, "probe": False,
                "skipped": 0, "reason": None,
            })
            if row["until"] > self.clock() or row["probe"]:
                row["skipped"] += 1
                raise SourcePaused("fonte em pausa temporária")
            if row["until"]:
                row["probe"] = True
            return name, row["generation"]

    def finish(self, ticket, error=None):
        if ticket is None:
            return
        name, generation = ticket
        with self.lock:
            row = self.rows[name]
            # In-flight requests from before a trip cannot close a newer circuit.
            if row["generation"] != generation:
                # A concurrent rate limit/Retry-After must still be respected.
                if isinstance(error, HTTPError) and error.code in (429, 503):
                    delay = retry_after(error, self.wall())
                    if error.code == 429 or delay is not None:
                        until = self.clock() + max(BASE_DELAY, delay or 0)
                        if until > row["until"]:
                            row.update(until=until, generation=row["generation"] + 1,
                                       probe=False, failures=max(1, row["failures"]),
                                       reason=failure(error))
                return
            row["probe"] = False
            http_error = isinstance(error, HTTPError)
            hint = retry_after(error, self.wall()) if http_error and error.code in (429, 503) else None
            transient = (error.code == 429 or 500 <= error.code < 600) if http_error else isinstance(
                error, (OSError, URLError, HTTPException))
            if not transient:
                # A response with a parser/ordinary 4xx problem is not an
                # origin outage. The dataset/HTTP telemetry still records it.
                row.update(failures=0, until=0.0, reason=None)
                return
            row["failures"] += 1
            immediate = (http_error and error.code == 429) or hint is not None
            if immediate or row["failures"] >= THRESHOLD or row["until"]:
                delay = min(MAX_DELAY, BASE_DELAY * 2 ** min(max(0, row["failures"] - THRESHOLD), 8))
                row.update(until=self.clock() + max(delay, hint or 0),
                           generation=generation + 1, reason=failure(error))

    def snapshot(self):
        with self.lock:
            now, wall = self.clock(), self.wall()
            return [{
                "source": name, "state": "open" if row["until"] > now else
                "half_open" if row["until"] else "closed",
                "retry_at": round(wall + max(0, row["until"] - now), 3) if row["until"] else None,
                "consecutive_failures": row["failures"], "skipped": row["skipped"],
                "reason": row["reason"], "probe_in_flight": row["probe"],
            } for name, row in sorted(self.rows.items())]


breakers = Breakers()


@contextmanager
def observe_http(url):
    """Record actual attempts only; paused calls never reach urllib."""
    name = origin(url)
    ticket = breakers.enter(name)
    try:
        with observe("http", name) as operation:
            yield operation
    except BaseException as exc:
        breakers.finish(ticket, exc)
        raise
    else:
        breakers.finish(ticket)


def supervise(name, target, *, allow_return=False, sleep=time.sleep, clock=time.monotonic):
    """Restart a crashed worker with finite exponential backoff; no busy loops."""
    failures = 0
    while True:
        started = clock()
        try:
            target()
            if allow_return:
                return
            reason = "unexpected_return"
        except Exception as exc:
            reason = type(exc).__name__
        # Long-running healthy workers reset the consecutive restart penalty.
        if clock() - started >= 1800:
            failures = 0
        delay = min(300, 5 * 2 ** min(failures, 6))
        failures += 1
        log.error("worker=%s stopped=%s restart_in_s=%s", name, reason, delay)
        sleep(delay)
