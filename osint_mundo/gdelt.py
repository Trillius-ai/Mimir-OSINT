"""GDELT DOC API: shared IP breaker and independent endpoint metadata."""
import random
import time
from urllib.error import HTTPError

from .fetch import fetch_json
from .source_health import error_kind, record, retry_after

MIN_GAP = 15.0
BASE_PAUSE = 3600
MAX_PAUSE = 6 * 3600
# Orçamento de chamadas DOC: teto rolante por hora, além do breaker.
BUDGET_WINDOW = 3600
BUDGET_LIMIT = 4


class GdeltDoc:
    def __init__(self, meta=None, fetch=None, clock=time.time,
                 sleep=time.sleep, jitter=random.uniform):
        self.meta = meta if meta is not None else {}
        self._fetch = fetch or fetch_json
        self._clock = clock
        self._sleep = sleep
        self._jitter = jitter

    @property
    def blocked_until(self):
        return self.meta.get("blocked_until") or 0

    def blocked(self):
        return self._clock() < self.blocked_until

    def _attempts(self, now=None):
        now = self._clock() if now is None else now
        return [t for t in self.meta.get("attempt_history") or []
                if isinstance(t, (int, float)) and now - BUDGET_WINDOW < t <= now]

    def budget(self):
        now = self._clock()
        used = len(self._attempts(now))
        return {"window_s": BUDGET_WINDOW, "limit": BUDGET_LIMIT,
                "used": used, "remaining": max(0, BUDGET_LIMIT - used),
                "skipped_budget": self.meta.get("skipped_budget", 0)}

    def status(self):
        # Breaker observável: estado, falhas consecutivas, pausa restante
        # e pedidos evitados — sem isto o backoff era invisível na UI/API.
        now = self._clock()
        result = {"state": "ok", "breaker": "closed",
                  "last_ok": self.meta.get("last_ok"),
                  "last_attempt": self.meta.get("last_attempt"),
                  "failures": self.meta.get("failures", 0),
                  "skipped_blocked": self.meta.get("skipped_blocked", 0),
                  "pause_remaining_s": 0, "max_pause_s": MAX_PAUSE, "budget": self.budget()}
        if self.blocked():
            result.update(state="limitado" if self.meta.get("last_error") == "rate_limited"
                          else "indisponível", breaker="open",
                          retry_at=self.blocked_until,
                          pause_remaining_s=round(self.blocked_until - now, 1))
        result["last_error"] = self.meta.get("last_error")
        return result

    def note_skip(self):
        """Count a collection cycle that made no DOC request due to pause."""
        self.meta["skipped_blocked"] = (self.meta.get("skipped_blocked") or 0) + 1

    def get(self, url, timeout=40, *, endpoint="doc", parser=None):
        """Only validated data resets the breaker; shared pause survives restart."""
        if self.blocked():
            self.note_skip()
            return None
        if len(self._attempts()) >= BUDGET_LIMIT:
            # Orçamento esgotado: sem rede, pausa até sair a tentativa
            # mais antiga da janela; cache last-known-good continua.
            self.meta["skipped_budget"] = (self.meta.get("skipped_budget") or 0) + 1
            oldest = min(self._attempts())
            self.meta["blocked_until"] = oldest + BUDGET_WINDOW
            self.meta["last_error"] = "budget"
            return None
        last = self.meta.get("last_attempt") or 0
        gap = MIN_GAP - (self._clock() - last)
        if last and gap > 0:
            self._sleep(gap)
        started = self._clock()
        self.meta["last_attempt"] = started
        self.meta["attempt_history"] = self._attempts(started) + [started]
        source = self.meta.setdefault("endpoints", {}).setdefault(endpoint, {})
        try:
            data = self._fetch(url, timeout=timeout)
            if parser is not None:
                data = parser(data)
        except Exception as error:
            ended = self._clock()
            kind = error_kind(error)
            failures = (self.meta.get("failures") or 0) + 1
            pause = min(MAX_PAUSE, BASE_PAUSE * 2 ** min(failures - 1, 8))
            pause = min(MAX_PAUSE, pause + self._jitter(0, pause * 0.1))
            if isinstance(error, HTTPError):
                pause = max(pause, retry_after(error, ended) or 0)
            self.meta.update(failures=failures, blocked_until=ended + pause, last_error=kind)
            record(source, "gdelt_" + endpoint, started, ended, kind, retry_at=ended + pause)
            return None
        ended = self._clock()
        self.meta.update(failures=0, blocked_until=0, last_ok=ended, last_error=None)
        count = data.get("days") if endpoint == "timeline" and isinstance(data, dict) else (
            len(data) if isinstance(data, (list, dict)) else None)
        record(source, "gdelt_" + endpoint, started, ended, count=count)
        return data
