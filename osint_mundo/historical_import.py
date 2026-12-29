"""Importacao historica ultimo ano, espacada e retomavel (fase 40).

Um passo faz no maximo ``max_requests`` pedidos, com pausa entre eles.
429 para o passo e guarda retry/checkpoint; fontes/meses concluidos
ficam em cache no estado e nao sao pedidos outra vez na mesma janela.
Sem registo, sem contornar breaker GDELT: conflito/manchetes usam
cobertura ja recolhida e declaram o denominador real.
"""
import calendar
import time
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError

from .extra import parse_omie
from .fetch import fetch, fetch_json
from .source_health import retry_after

WINDOW_DAYS = 365
REFRESH_AFTER_DAYS = 30
REQUEST_GAP_SECONDS = 2.0
MAX_REQUESTS_PER_STEP = 8


def _months(start, end):
    day = start.replace(day=1)
    while day <= end:
        last = day.replace(day=calendar.monthrange(day.year, day.month)[1])
        yield day, min(last, end)
        day = last + timedelta(days=1)


def coverage(daily, start, end):
    """Denominador por mes: dias esperados vs observados na janela."""
    observed = {r.get("date") for r in daily or [] if isinstance(r, dict)}
    rows = []
    for first, last in _months(start, end):
        expected = (last - first).days + 1
        got = sum((first + timedelta(days=i)).isoformat() in observed
                  for i in range(expected))
        rows.append({"month": first.strftime("%Y-%m"), "expected_days": expected,
                     "observed_days": got, "complete": got == expected})
    return rows


def _daily_counts(events, start, end, field):
    counts = {}
    for day in events:
        if start <= day <= end:
            counts[day] = counts.get(day, 0) + 1
    return [{"date": (start + timedelta(days=i)).isoformat(),
             field: counts.get(start + timedelta(days=i), 0),
             "complete": True} for i in range((end - start).days + 1)]


def _yahoo_daily(payload, start, end):
    result = payload["chart"]["result"][0]
    rows = []
    for ts, close in zip(result.get("timestamp") or [],
                         result["indicators"]["quote"][0].get("close") or []):
        if close is None:
            continue
        day = datetime.fromtimestamp(ts, timezone.utc).date()
        if start <= day <= end:
            rows.append({"date": day.isoformat(), "close": close,
                         "complete": True})
    return rows


class HistoricalImporter:
    """Passo retomavel; fetch/sleep injectaveis para testes."""

    def __init__(self, checkpoint=None, fetch_json_fn=fetch_json,
                 fetch_text_fn=fetch, sleep=time.sleep, clock=time.time):
        self.state = checkpoint if isinstance(checkpoint, dict) else {}
        self.fetch_json, self.fetch_text = fetch_json_fn, fetch_text_fn
        self.sleep, self.clock = sleep, clock
        self.requests = 0

    def _request(self, fn, url, timeout=45):
        if self.requests:
            self.sleep(REQUEST_GAP_SECONDS)
        self.requests += 1
        return fn(url, timeout=timeout)

    def _done(self, source, window):
        item = (self.state.get("sources") or {}).get(source) or {}
        return item.get("window") == window and item.get("status") == "complete"

    def _store(self, source, window, daily, start, end, provenance):
        sources = self.state.setdefault("sources", {})
        sources[source] = {
            "status": "complete", "window": window, "daily": daily,
            "coverage": coverage(daily, start, end),
            "observed_days": len(daily),
            "expected_days": (end - start).days + 1,
            "fetched_at": datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(),
            "provenance": provenance}

    def step(self, now=None, max_requests=MAX_REQUESTS_PER_STEP):
        now = now or datetime.now(timezone.utc)
        end, start = now.date(), now.date() - timedelta(days=WINDOW_DAYS - 1)
        window = f"{start.isoformat()}/{end.isoformat()}"
        if self.state.get("window") != window:
            # Janela nova: cache antiga nao se mistura; checkpoint recomeca
            # mas so quando refresh devido (gate em import_due).
            self.state = {"window": window, "sources": {}, "status": "running"}
        if self.state.get("retry_at") and self.clock() < self.state["retry_at"]:
            self.state["status"] = "rate_limited_wait"
            return self.state
        self.state.pop("retry_at", None)
        jobs = [
            ("usgs_m6", lambda: self._usgs(start, end)),
            ("markets_spx", lambda: self._yahoo("%5EGSPC", start, end)),
            ("markets_oil", lambda: self._yahoo("BZ%3DF", start, end)),
            ("cisa_kev", lambda: self._kev(start, end)),
        ]
        try:
            for source, job in jobs:
                if self.requests >= max_requests:
                    break
                if not self._done(source, window):
                    daily, provenance = job()
                    self._store(source, window, daily, start, end, provenance)
            if self.requests < max_requests:
                self._omie(start, end, window, max_requests)
        except HTTPError as error:
            if error.code == 429:
                retry = retry_after(error, self.clock()) or 3600
                self.state.update(status="rate_limited",
                                  retry_at=self.clock() + retry,
                                  last_error="http_429")
                return self.state
            self.state.update(status="error", last_error=f"http_{error.code}")
            return self.state
        except Exception as error:  # checkpoint preserva concluidos
            self.state.update(status="error", last_error=type(error).__name__)
            return self.state
        sources = self.state.get("sources") or {}
        complete = all((sources.get(s) or {}).get("status") == "complete"
                       for s in ("usgs_m6", "markets_spx", "markets_oil",
                                 "cisa_kev", "omie_pt"))
        self.state.update(status="complete" if complete else "running",
                          updated_at=now.isoformat(),
                          requests_last_step=self.requests)
        return self.state

    def _usgs(self, start, end):
        payload = self._request(
            self.fetch_json,
            "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
            f"&starttime={start}&endtime={end + timedelta(days=1)}"
            "&minmagnitude=6&limit=20000", timeout=60)
        days = [datetime.fromtimestamp(f["properties"]["time"] / 1000,
                                       timezone.utc).date()
                for f in payload.get("features", [])]
        return _daily_counts(days, start, end, "m6"), "USGS FDSN M6+"

    def _yahoo(self, symbol, start, end):
        payload = self._request(
            self.fetch_json,
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
            "?range=1y&interval=1d", timeout=30)
        return _yahoo_daily(payload, start, end), "Yahoo Finance daily close (nao oficial)"

    def _kev(self, start, end):
        payload = self._request(
            self.fetch_json,
            "https://www.cisa.gov/sites/default/files/feeds/"
            "known_exploited_vulnerabilities.json", timeout=30)
        days = []
        for row in payload.get("vulnerabilities", []):
            try:
                days.append(date.fromisoformat(row.get("dateAdded")))
            except (TypeError, ValueError):
                continue
        return _daily_counts(days, start, end, "kev"), "CISA KEV dateAdded"

    def _omie(self, start, end, window, max_requests):
        """Um ficheiro/dia: cursor persistido, meses concluidos em cache."""
        sources = self.state.setdefault("sources", {})
        item = sources.get("omie_pt") or {}
        if item.get("window") != window:
            item = {"status": "running", "window": window, "daily": [],
                    "cursor": start.isoformat(), "missing": []}
            sources["omie_pt"] = item
        if item.get("status") == "complete":
            return
        known = {r["date"] for r in item["daily"]}
        cursor = date.fromisoformat(item["cursor"])
        while cursor <= end and self.requests < max_requests:
            if cursor.isoformat() not in known:
                text = self._request(
                    self.fetch_text,
                    "https://www.omie.es/en/file-download?"
                    "parents%5B0%5D=marginalpdbc"
                    f"&filename=marginalpdbc_{cursor:%Y%m%d}.1", timeout=45)
                pt, _es = parse_omie(text)
                if pt:
                    item["daily"].append({
                        "date": cursor.isoformat(),
                        "pt_avg": round(sum(pt) / len(pt), 3),
                        "periods_n": len(pt), "complete": True})
                else:
                    item["missing"].append(cursor.isoformat())
            cursor += timedelta(days=1)
            item["cursor"] = cursor.isoformat()  # checkpoint por dia
        item["daily"].sort(key=lambda r: r["date"])
        item["coverage"] = coverage(item["daily"], start, end)
        item["observed_days"] = len(item["daily"])
        item["expected_days"] = (end - start).days + 1
        item["provenance"] = "OMIE marginalpdbc day-ahead PT"
        if cursor > end:
            item["status"] = "complete"
            item["fetched_at"] = datetime.fromtimestamp(
                self.clock(), timezone.utc).isoformat()


def import_due(checkpoint, now):
    if not isinstance(checkpoint, dict) or checkpoint.get("status") != "complete":
        return True
    try:
        updated = datetime.fromisoformat(str(checkpoint.get("updated_at")).replace("Z", "+00:00"))
    except ValueError:
        return True
    return (now - updated).days > REFRESH_AFTER_DAYS
