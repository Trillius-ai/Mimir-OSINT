"""Importacao historica ultimo ano, espacada e retomavel (fase 40).

Um passo faz no maximo ``max_requests`` pedidos, com pausa entre eles.
429 para o passo e guarda retry/checkpoint; fontes/meses concluidos
ficam em cache no estado e nao sao pedidos outra vez na mesma janela.
Sem registo, sem contornar breaker GDELT: conflito/manchetes usam
cobertura ja recolhida e declaram o denominador real.
"""
import calendar
import hashlib
import json
import time
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import quote

from .extra import parse_omie
from .fetch import fetch, fetch_json
from .market_assets import MARKET_ASSETS, MARKET_ASSET_SOURCES
from .source_health import retry_after

WINDOW_DAYS = 365
REFRESH_AFTER_DAYS = 30
REQUEST_GAP_SECONDS = 2.0
MAX_REQUESTS_PER_STEP = 8
SCHEMA_VERSION = 3  # fase 44: backfill dos 10 activos de mercado
# Fontes v2 completas continuam validas na v3 (mesma janela/formato);
# so os activos novos sao pedidos, sem refetch nem gasto de rate limit.
COMPATIBLE_SCHEMA_VERSIONS = (2, 3)


def _months(start, end):
    day = start.replace(day=1)
    while day <= end:
        last = day.replace(day=calendar.monthrange(day.year, day.month)[1])
        yield day, min(last, end)
        day = last + timedelta(days=1)


def coverage(daily, start, end, unit="calendar_days"):
    """Denominador por mes recortado a [start,end].

    unit=sessions: esperado = dias uteis (seg-sex) recortados; feriados
    de mercado nao sao conhecidos sem calendario oficial, por isso
    complete fica None (desconhecido), nunca falso por feriado.
    """
    observed = {r.get("date") for r in daily or [] if isinstance(r, dict)}
    rows = []
    for first, last in _months(start, end):
        first, last = max(first, start), min(last, end)
        days = [first + timedelta(days=i)
                for i in range((last - first).days + 1)]
        if unit == "sessions":
            expected = sum(d.weekday() < 5 for d in days)
            got = sum(d.isoformat() in observed for d in days)
            rows.append({"month": first.strftime("%Y-%m"), "unit": unit,
                         "expected_days": expected, "expected_weekdays": expected,
                         "observed_days": got, "observed_sessions": got,
                         "complete": None,
                         "complete_basis": "holidays_unknown"})
        else:
            expected = len(days)
            got = sum(d.isoformat() in observed for d in days)
            rows.append({"month": first.strftime("%Y-%m"), "unit": unit,
                         "expected_days": expected, "observed_days": got,
                         "complete": got == expected})
    return rows


def _hash(payload):
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, default=str).encode()).hexdigest()


def _expected(start, end, unit):
    if unit != "sessions":
        return (end - start).days + 1
    return sum((start + timedelta(days=i)).weekday() < 5
               for i in range((end - start).days + 1))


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
                         "complete": True,
                         "available_at": day.isoformat() + "T23:59:59+00:00",
                         "available_at_basis": "session_close_conservative_eod"})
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
        return (item.get("window") == window and item.get("status") == "complete"
                and item.get("schema_version") in COMPATIBLE_SCHEMA_VERSIONS)

    def _store(self, source, window, daily, start, end, provenance,
               unit="calendar_days", events=None):
        sources = self.state.setdefault("sources", {})
        fetched = datetime.fromtimestamp(self.clock(), timezone.utc).isoformat()
        if isinstance(provenance, str):
            provenance = {"source": provenance}
        provenance = {**provenance, "fetched_at": fetched,
                      "dataset_hash": _hash(daily),
                      "events_hash": _hash(events) if events is not None else None}
        sources[source] = {
            "status": "complete", "window": window, "daily": daily,
            "schema_version": SCHEMA_VERSION, "unit": unit,
            "coverage": coverage(daily, start, end, unit),
            "observed_days": len(daily),
            "expected_days": _expected(start, end, unit),
            "fetched_at": fetched, "provenance": provenance,
            "events": events}

    def step(self, now=None, max_requests=MAX_REQUESTS_PER_STEP):
        now = now or datetime.now(timezone.utc)
        end, start = now.date(), now.date() - timedelta(days=WINDOW_DAYS - 1)
        window = f"{start.isoformat()}/{end.isoformat()}"
        if self.state.get("window") != window:
            # Janela nova: cache antiga nao se mistura; checkpoint recomeca
            # mas so quando refresh devido (gate em import_due).
            self.state = {"window": window, "sources": {}, "status": "running",
                          "schema_version": SCHEMA_VERSION}
        elif self.state.get("schema_version") != SCHEMA_VERSION:
            # v1 nao tinha proveniencia/hash/revisoes: reimportar, OMIE
            # preserva daily/cursor. v2->v3 (fase 44) so acrescenta os
            # activos de mercado em falta: fontes completas ficam em
            # cache, sem refetch (rate limit).
            sources = self.state.get("sources") or {}
            if self.state.get("schema_version") in COMPATIBLE_SCHEMA_VERSIONS:
                keep = sources
            else:
                keep = {k: v for k, v in sources.items() if k == "omie_pt"}
            self.state = {**self.state, "sources": keep, "status": "running",
                          "schema_version": SCHEMA_VERSION,
                          "upgraded_from_schema": self.state.get("schema_version")}
        if self.state.get("retry_at") and self.clock() < self.state["retry_at"]:
            self.state["status"] = "rate_limited_wait"
            return self.state
        self.state.pop("retry_at", None)
        # Fase 44: todos os activos do grafico/live (10), nao so S&P/WTI.
        # Maximo 8 pedidos/passo continua: o resto fica para o ciclo
        # seguinte, com checkpoint das fontes concluidas.
        jobs = [("usgs_m6", lambda: self._usgs(start, end), "calendar_days")]
        jobs += [(asset.source,
                  (lambda asset=asset: self._yahoo(
                      quote(asset.symbol, safe=""), start, end)),
                  asset.unit) for asset in MARKET_ASSETS]
        jobs.append(("cisa_kev", lambda: self._kev(start, end),
                     "calendar_days"))
        try:
            for source, job, unit in jobs:
                if self.requests >= max_requests:
                    break
                if not self._done(source, window):
                    result = job()
                    daily, provenance = result[0], result[1]
                    events = result[2] if len(result) > 2 else None
                    self._store(source, window, daily, start, end, provenance,
                                unit=unit, events=events)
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
                       for s in ("usgs_m6", *MARKET_ASSET_SOURCES,
                                 "cisa_kev", "omie_pt"))
        self.state.update(status="complete" if complete else "running",
                          updated_at=now.isoformat(),
                          requests_last_step=self.requests)
        return self.state

    def _usgs(self, start, end):
        url = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
               f"&starttime={start}&endtime={end + timedelta(days=1)}"
               "&minmagnitude=6&limit=20000")
        payload = self._request(self.fetch_json, url, timeout=60)
        events, days = [], []
        for feature in payload.get("features", []):
            props = feature.get("properties") or {}
            try:
                origin = datetime.fromtimestamp(props["time"] / 1000, timezone.utc)
                updated = datetime.fromtimestamp(props["updated"] / 1000, timezone.utc)
            except (KeyError, TypeError, ValueError, OSError):
                continue
            days.append(origin.date())
            events.append({
                "id": feature.get("id"), "event_at": origin.isoformat(),
                "updated_at": updated.isoformat(), "mag": props.get("mag"),
                "status": props.get("status"), "url": props.get("url"),
                "available_at_basis": "usgs_updated_current_revision"})
        daily = _daily_counts(days, start, end, "m6")
        # Dia so fica conhecivel apos a ultima revisao actual dos seus
        # eventos (conservador); dias zero: fim do dia, caveat snapshot.
        latest = {}
        for event in events:
            day = event["event_at"][:10]
            latest[day] = max(latest.get(day, ""), event["updated_at"])
        for row in daily:
            row["available_at"] = max(
                row["date"] + "T23:59:59+00:00", latest.get(row["date"], ""))
            row["available_at_basis"] = (
                "max_usgs_updated_that_day" if row["date"] in latest
                else "eod_snapshot_absence_caveat")
            row["provenance_url"] = url
        provenance = {
            "source": "USGS FDSN M6+", "url": url,
            "dataset_version": (payload.get("metadata") or {}).get("generated"),
            "available_at_basis": "updated_of_current_revision",
            "revision_history_complete": False,
            "revision_caveat": "catalogo actual: revisoes intermédias, "
                               "merges/deletes e magnitude as-of nao "
                               "reconstruidos; dia atrasado ate updated"}
        return daily, provenance, events

    def _yahoo(self, symbol, start, end):
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
               "?range=1y&interval=1d")
        payload = self._request(self.fetch_json, url, timeout=30)
        meta = (((payload.get("chart") or {}).get("result") or [{}])[0]
                .get("meta") or {})
        daily = _yahoo_daily(payload, start, end)
        for row in daily:
            row["provenance_url"] = url
            row["dataset_version"] = meta.get("symbol") or symbol
        return daily, {
            "source": "Yahoo Finance daily close (nao oficial)", "url": url,
            "dataset_version": meta.get("symbol") or symbol,
            "currency": meta.get("currency"),
            "exchange_timezone": meta.get("exchangeTimezoneName"),
            "available_at_basis": "session_close_conservative_eod",
            "revision_history_complete": False,
            "revision_caveat": "snapshot actual; ajustes posteriores possiveis"}

    def _kev(self, start, end):
        url = ("https://www.cisa.gov/sites/default/files/feeds/"
               "known_exploited_vulnerabilities.json")
        payload = self._request(self.fetch_json, url, timeout=30)
        days, events = [], []
        for row in payload.get("vulnerabilities", []):
            try:
                added = date.fromisoformat(row.get("dateAdded"))
            except (TypeError, ValueError):
                continue
            days.append(added)
            events.append({"id": row.get("cveID"),
                           "date_added": added.isoformat(),
                           "url": url})
        daily = _daily_counts(days, start, end, "kev")
        for row in daily:
            row["available_at"] = row["date"] + "T23:59:59+00:00"
            row["available_at_basis"] = "date_added_eod_snapshot_caveat"
            row["provenance_url"] = url
        return daily, {
            "source": "CISA KEV dateAdded", "url": url,
            "dataset_version": payload.get("catalogVersion"),
            "date_released": payload.get("dateReleased"),
            "available_at_basis": "date_added_eod_snapshot_caveat",
            "revision_history_complete": False}, events

    def _omie(self, start, end, window, max_requests):
        """Um ficheiro/dia: cursor persistido, meses concluidos em cache."""
        sources = self.state.setdefault("sources", {})
        item = sources.get("omie_pt") or {}
        if item.get("window") != window:
            item = {"status": "running", "window": window, "daily": [],
                    "cursor": start.isoformat(), "missing": [],
                    "schema_version": SCHEMA_VERSION, "unit": "calendar_days"}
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
                        "periods_n": len(pt), "complete": True,
                        "available_at": cursor.isoformat() + "T00:00:00+00:00",
                        "available_at_basis": "day_ahead_published_previous_day_conservative_midnight",
                        "provenance_url": "https://www.omie.es/en/file-download?parents%5B0%5D=marginalpdbc&filename=marginalpdbc_" + cursor.strftime("%Y%m%d") + ".1",
                        "dataset_version": "marginalpdbc_" + cursor.strftime("%Y%m%d") + ".1"})
                else:
                    item["missing"].append(cursor.isoformat())
            cursor += timedelta(days=1)
            item["cursor"] = cursor.isoformat()  # checkpoint por dia
        # Enriquecer linhas v1 sem refetch (URL/versao deterministicos).
        for row in item["daily"]:
            day = date.fromisoformat(row["date"])
            row.setdefault("available_at", row["date"] + "T00:00:00+00:00")
            row.setdefault("available_at_basis",
                           "day_ahead_published_previous_day_conservative_midnight")
            row.setdefault("provenance_url",
                           "https://www.omie.es/en/file-download?parents%5B0%5D=marginalpdbc&filename=marginalpdbc_" + day.strftime("%Y%m%d") + ".1")
            row.setdefault("dataset_version",
                           "marginalpdbc_" + day.strftime("%Y%m%d") + ".1")
        item["daily"].sort(key=lambda r: r["date"])
        item["schema_version"] = SCHEMA_VERSION
        item["unit"] = "calendar_days"
        item["coverage"] = coverage(item["daily"], start, end)
        item["observed_days"] = len(item["daily"])
        item["expected_days"] = (end - start).days + 1
        item["provenance"] = {
            "source": "OMIE marginalpdbc day-ahead PT",
            "url": "https://www.omie.es/en/file-download?parents%5B0%5D=marginalpdbc",
            "dataset_version": "marginalpdbc_YYYYMMDD.1",
            "dataset_hash": _hash(item["daily"]),
            "available_at_basis": "day_ahead_published_previous_day_conservative_midnight",
            "revision_history_complete": True}
        if cursor > end:
            item["status"] = "complete"
            item["fetched_at"] = datetime.fromtimestamp(
                self.clock(), timezone.utc).isoformat()


def import_due(checkpoint, now):
    if (not isinstance(checkpoint, dict) or checkpoint.get("status") != "complete"
            or checkpoint.get("schema_version") != SCHEMA_VERSION):
        return True
    try:
        updated = datetime.fromisoformat(str(checkpoint.get("updated_at")).replace("Z", "+00:00"))
    except ValueError:
        return True
    return (now - updated).days > REFRESH_AFTER_DAYS
