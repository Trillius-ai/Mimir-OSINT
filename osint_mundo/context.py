"""Low-frequency, aggregate socioeconomic context; not live movements."""
import logging
import time
from datetime import datetime, timezone

from .fetch import fetch_json
from .humanitarian import DATASET, fetch_asylum
from .state import lock, state

INDICATORS = {
    "SM.POP.TOTL": ("International migrant stock", "people"),
    "SM.POP.REFG": ("Refugee population by country of asylum (stock)", "people"),
    "NY.GDP.MKTP.KD.ZG": ("Real GDP growth", "%"),
    "FP.CPI.TOTL.ZG": ("Consumer price inflation", "%"),
}
REGIONS = ("PRT", "EUU", "WLD")
log = logging.getLogger(__name__)


def parse_indicator(payload, indicator):
    name, unit = INDICATORS[indicator]
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError("invalid World Bank response")
    latest = {}
    for row in payload[1]:
        code, year, value = row.get("countryiso3code"), row.get("date"), row.get("value")
        if code not in REGIONS or not isinstance(value, (int, float)) or not year:
            continue
        if code not in latest or year > latest[code]["year"]:
            latest[code] = {"region": code, "year": year, "value": value,
                            "name": name, "unit": unit, "indicator": indicator,
                            "source": "World Bank / World Development Indicators",
                            "url": "https://data.worldbank.org/indicator/" + indicator}
    return list(latest.values())


def context_loop():
    while True:
        for indicator in INDICATORS:
            try:
                payload = fetch_json("https://api.worldbank.org/v2/country/PRT;EUU;WLD/indicator/"
                                     + indicator + "?format=json&per_page=300", timeout=30)
                rows = parse_indicator(payload, indicator)
                if not rows:
                    raise ValueError("no observations")
                with lock:
                    context = state.setdefault("socioeconomic", {})
                    context[indicator] = {"rows": rows, "fetched": datetime.now(timezone.utc).isoformat(),
                                          "status": "ok"}
            except Exception:
                log.exception("Context source unavailable: %s", indicator)
                with lock:
                    context = state.setdefault("socioeconomic", {})
                    context.setdefault(indicator, {})["status"] = "unavailable"
        try:
            rows = fetch_asylum()
            if not rows:
                raise ValueError("no observations")
            with lock:
                state.setdefault("socioeconomic", {})[DATASET] = {
                    "rows": rows, "fetched": datetime.now(timezone.utc).isoformat(),
                    "status": "ok"}
        except Exception:
            log.exception("Eurostat source unavailable")
            with lock:
                state.setdefault("socioeconomic", {}).setdefault(DATASET, {})["status"] = "unavailable"
        time.sleep(86400)
