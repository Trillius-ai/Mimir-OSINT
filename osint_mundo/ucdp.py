"""UCDP Candidate mensal sem chave (fase 31): chão/base rate, não tempo real.

Descobre o CSV mensal mais recente na página pública de downloads,
agrega eventos/mortes/países e expõe versão, período e lag. Cache de
7 dias; falha mantém o anterior com idade visível, nunca zeros.
Sem token/conta, sem uso em probabilidade, índice ou alertas.
"""
import csv
import io
import re
from datetime import datetime, timezone
from urllib.parse import urljoin

DOWNLOADS = "https://ucdp.uu.se/downloads/"
CACHE_SECONDS = 7 * 24 * 3600
MAX_CSV_BYTES = 16 * 1024 * 1024
_LINK = re.compile(r'href=["\']([^"\']*candidateged/GEDEvent_v(\d+)_(\d+)_(\d+)\.csv)["\']', re.I)


def discover_candidate_url(html):
    matches = []
    for href, major, minor, month in _LINK.findall(html or ""):
        matches.append(((int(major), int(minor), int(month)), href))
    if not matches:
        raise ValueError("UCDP candidate link not found")
    version, href = max(matches)
    return urljoin(DOWNLOADS, href), ".".join(str(v) for v in version)


def parse_candidate_csv(text, version, fetched_at):
    if not isinstance(text, str) or len(text.encode()) > MAX_CSV_BYTES:
        raise ValueError("UCDP CSV unsupported")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise ValueError("UCDP CSV empty")
    deaths, countries, dates = 0, set(), []
    deaths_known = 0
    for row in rows:
        country = (row.get("country") or "").strip()
        if country:
            countries.add(country)
        for key in ("best", "deaths_best", "best_est"):
            try:
                deaths += int(float(row[key]))
                deaths_known += 1
                break
            except (KeyError, TypeError, ValueError):
                continue
        for key in ("date_end", "date_start"):
            raw = (row.get(key) or "")[:10]
            try:
                dates.append(datetime.strptime(raw, "%Y-%m-%d").date())
                break
            except ValueError:
                continue
    if not dates:
        raise ValueError("UCDP CSV without dates")
    first, last = min(dates), max(dates)
    fetched = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
    return {
        "version": version, "events_n": len(rows),
        "deaths_best": deaths if deaths_known else None,
        "deaths_known_n": deaths_known,
        "countries_n": len(countries) if countries else None,
        "period_from": first.isoformat(), "period_to": last.isoformat(),
        "period_days": (last - first).days + 1,
        "events_per_day": round(len(rows) / ((last - first).days + 1), 3),
        "lag_days": max(0, (fetched.date() - last).days),
        "fetched_at": fetched_at, "source": "ucdp_candidate_monthly_csv",
        "licence": "CC BY 4.0",
    }


def collect_ucdp(previous, fetch, now_ts, errors):
    previous = previous if isinstance(previous, dict) else {}
    try:
        fetched = datetime.fromisoformat(str(previous.get("fetched_at")).replace("Z", "+00:00"))
        if 0 <= now_ts - fetched.timestamp() <= CACHE_SECONDS and previous.get("events_n"):
            return previous
    except (ValueError, TypeError, OverflowError):
        pass
    try:
        url, version = discover_candidate_url(fetch(DOWNLOADS, timeout=30))
        fetched_at = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        result = parse_candidate_csv(fetch(url, timeout=60), version, fetched_at)
        result["url"] = url
        return result
    except Exception as exc:  # mantém anterior; idade/lag continuam visíveis
        errors.append(f"UCDP: {exc}")
        return previous or None
