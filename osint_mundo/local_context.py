"""Portugal cost-of-living and migration-pressure context from Eurostat.

Aggregate official statistics only. These series feed the local index in
the UI; they are not real-time arrivals and never individual records.
"""
import math
from itertools import product

from .fetch import fetch_json
from .humanitarian import _cell, _codes

API_BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"

# dataset -> (filters, name, unit, periods kept)
SERIES = {
    # IHPC/IHPC harmonised inflation, monthly annual rate, all items.
    "prc_hicp_minr": (
        {"freq": "M", "unit": "RCH_A", "coicop18": "TOTAL"},
        "HICP annual inflation rate (monthly)", "%", 3),
    # Immigration flow during the year, all citizenships/ages/sexes.
    "migr_imm1ctz": (
        {"freq": "A", "citizen": "TOTAL", "agedef": "COMPLET",
         "age": "TOTAL", "sex": "T", "unit": "NR"},
        "Immigration flow (annual)", "people", 5),
    # Seasonally adjusted unemployment rate, monthly.
    "une_rt_m": (
        {"freq": "M", "s_adj": "SA", "age": "TOTAL", "sex": "T",
         "unit": "PC_ACT"},
        "Unemployment rate (monthly, seasonally adjusted)", "%", 3),
    # House prices, quarterly annual rate of change, all dwellings.
    "prc_hpi_q": (
        {"freq": "Q", "unit": "RCH_A", "purchase": "TOTAL"},
        "House prices annual change (quarterly)", "%", 3),
    # Resident population on 1 January: denominator for the flow rate.
    "demo_pjan": (
        {"freq": "A", "unit": "NR", "age": "TOTAL", "sex": "T"},
        "Population on 1 January", "people", 5),
}


def series_url(dataset):
    filters, _name, _unit, periods = SERIES[dataset]
    query = "&".join(f"{k}={v}" for k, v in filters.items())
    return (f"{API_BASE}{dataset}?lang=EN&{query}&geo=PT"
            f"&lastTimePeriod={periods}")


def parse_series(payload, dataset):
    """Latest PT observation plus the previous one, JSON-stat decoded."""
    filters, name, unit, _periods = SERIES[dataset]
    ids, sizes = payload["id"], payload["size"]
    if (not isinstance(ids, list) or not isinstance(sizes, list)
            or len(ids) != len(sizes) or len(set(ids)) != len(ids)
            or set(ids) != set(filters) | {"geo", "time"}
            or any(type(n) is not int or n < 1 for n in sizes)
            or math.prod(sizes) > 1000):
        raise ValueError("unexpected Eurostat cube")
    dims = {axis: _codes(payload["dimension"][axis], n)
            for axis, n in zip(ids, sizes)}
    for axis, code in filters.items():
        if dims[axis] != [code]:
            raise ValueError("unexpected Eurostat filter slice")
    if dims["geo"] != ["PT"]:
        raise ValueError("unexpected Eurostat geography")
    values, flags = payload["value"], payload.get("status", {})
    rows = []
    for offset, coordinates in enumerate(product(*(dims[a] for a in ids))):
        cell = dict(zip(ids, coordinates))
        period, value = cell["time"], _cell(values, offset)
        if (not isinstance(period, str)
                or type(value) not in (int, float)
                or not math.isfinite(value)):
            continue
        rows.append((period, value, str(_cell(flags, offset) or "")[:50]))
    if not rows:
        return []
    rows.sort()
    period, value, flag = rows[-1]
    row = {"region": "PRT", "year": period, "period": period,
           "name": name, "value": value, "unit": unit,
           "indicator": dataset, "source": "Eurostat",
           "url": "https://ec.europa.eu/eurostat/databrowser/view/"
                  + dataset + "/default/table",
           "flag": flag}
    if len(rows) > 1:
        row["previous_period"], row["previous_value"] = rows[-2][0], rows[-2][1]
    return [row]


def fetch_series(dataset):
    return parse_series(fetch_json(series_url(dataset), timeout=30), dataset)
