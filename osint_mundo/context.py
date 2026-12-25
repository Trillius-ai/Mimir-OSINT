"""Low-frequency, aggregate socioeconomic context; not live movements."""
import time
from datetime import datetime, timezone

from .fetch import fetch_json
from .humanitarian import DATASET, fetch_asylum
from .local_context import SERIES, fetch_series
from .operations import observe
from .source_health import CONTEXT_REFRESH, HOUR, number, run_source
from .state import cache_ready, lock, state

INDICATORS = {
    "SM.POP.TOTL": ("International migrant stock", "people"),
    "NY.GDP.MKTP.KD.ZG": ("Real GDP growth", "%"),
    "FP.CPI.TOTL.ZG": ("Consumer price inflation", "%"),
}
REGIONS = ("PRT", "EUU", "WLD")


def prune_retired_context(snapshot):
    """Remove only explicitly retired indicators from restored compatibility cache."""
    context = snapshot.get("socioeconomic")
    if isinstance(context, dict):
        context.pop("SM.POP.REFG", None)


def parse_indicator(payload, indicator):
    name, unit = INDICATORS[indicator]
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError("invalid World Bank response")
    latest = {}
    for row in payload[1]:
        if not isinstance(row, dict):
            continue
        code, year, value = row.get("countryiso3code"), row.get("date"), row.get("value")
        if code not in REGIONS or not number(value) or not isinstance(year, str) or not (
                len(year) == 4 and year.isascii() and year.isdigit() and 1900 <= int(year) <= datetime.now(timezone.utc).year):
            continue
        if code not in latest or year > latest[code]["year"]:
            latest[code] = {"region": code, "year": year, "value": value,
                            "name": name, "unit": unit, "indicator": indicator,
                            "source": "World Bank / World Development Indicators",
                            "url": "https://data.worldbank.org/indicator/" + indicator}
    return list(latest.values())


def _world_bank(indicator):
    payload = fetch_json("https://api.worldbank.org/v2/country/PRT;EUU;WLD/indicator/"
                         + indicator + "?format=json&per_page=300", timeout=30)
    return parse_indicator(payload, indicator)


def collect_context(clock=time.time):
    """Retry failed datasets independently; don't refresh successful ones early."""
    attempted = failures = 0
    for indicator in (*INDICATORS, DATASET, *SERIES):
        with lock:
            previous = dict(state.get("socioeconomic", {}).get(indicator) or {})
        meta = dict(previous.get("source_health") or {})
        if not meta.get("last_ok") and previous.get("fetched"):
            try:
                meta["last_ok"] = datetime.fromisoformat(previous["fetched"]).timestamp()
            except (TypeError, ValueError, OverflowError):
                pass
        if indicator == DATASET:
            loader = fetch_asylum
        elif indicator in SERIES:
            loader = lambda indicator=indicator: fetch_series(indicator)
        else:
            loader = lambda indicator=indicator: _world_bank(indicator)
        previous_attempt = meta.get("last_attempt")
        rows = run_source(meta, indicator, loader, CONTEXT_REFRESH, 6 * HOUR, clock)
        if meta.get("last_attempt") != previous_attempt:
            attempted += 1
            failures += int(bool(meta.get("last_error")))
        if rows is not None:
            if indicator != DATASET:
                meta["regions"] = sorted({row["region"] for row in rows})
                meta["missing_regions"] = sorted(set(REGIONS) - set(meta["regions"]))
            previous.update(rows=rows, fetched=datetime.fromtimestamp(meta["last_ok"], timezone.utc).isoformat(),
                            status="ok")
        elif meta.get("last_error"):
            previous["status"] = "unavailable"
        previous["source_health"] = meta
        with lock:
            state.setdefault("socioeconomic", {})[indicator] = previous
    return "skipped" if not attempted else "unavailable" if failures == attempted else "partial" if failures else "ok"


def context_loop():
    cache_ready.wait()
    while True:
        with observe("collector", "context") as operation:
            operation.result = collect_context()
        time.sleep(HOUR)
