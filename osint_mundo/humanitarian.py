"""Aggregate annual asylum statistics from Eurostat; never individual records."""
import math
from itertools import product

from .fetch import fetch_json

DATASET = "migr_asyappctza"
DATA_URL = "https://ec.europa.eu/eurostat/databrowser/view/" + DATASET + "/default/table"
# Explicitly select totals for demographic dimensions; first-time applicants
# only. National and EU totals are kept separate, never added together.
FILTERS = {"freq": "A", "unit": "PER", "citizen": "TOTAL", "sex": "T",
           "age": "TOTAL", "asyl_app": "FST_APP"}
REGIONS = {"PT": "PRT", "EU27_2020": "EUU"}
API = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
       + DATASET + "?lang=EN&freq=A&unit=PER&citizen=TOTAL&sex=T&age=TOTAL"
       "&asyl_app=FST_APP&geo=PT&geo=EU27_2020&lastTimePeriod=5")


def _codes(dimension, size):
    index = dimension["category"]["index"]
    if isinstance(index, dict):
        if any(type(v) is not int for v in index.values()):
            raise ValueError("invalid Eurostat category positions")
        if sorted(index.values()) != list(range(size)):
            raise ValueError("invalid Eurostat category positions")
        return sorted(index, key=index.get)
    if isinstance(index, list) and len(index) == size and len(set(index)) == size:
        return index
    raise ValueError("invalid Eurostat category index")


def _cell(values, offset):
    if isinstance(values, dict):
        return values.get(str(offset))
    if isinstance(values, list):
        return values[offset] if offset < len(values) else None
    raise ValueError("invalid Eurostat values")


def parse_asylum(payload):
    """JSON-stat row-major decode independent of dimension order."""
    ids, sizes = payload["id"], payload["size"]
    if (not isinstance(ids, list) or not isinstance(sizes, list)
            or len(ids) != len(sizes) or len(set(ids)) != len(ids)
            or set(ids) != set(FILTERS) | {"geo", "time"}
            or any(type(n) is not int or n < 1 for n in sizes)
            or math.prod(sizes) > 1000):
        raise ValueError("unexpected Eurostat cube")
    dims = {axis: _codes(payload["dimension"][axis], n) for axis, n in zip(ids, sizes)}
    for axis, code in FILTERS.items():
        if dims[axis] != [code]:
            raise ValueError("unexpected Eurostat demographic filter")
    if set(dims["geo"]) - set(REGIONS):
        raise ValueError("unexpected Eurostat geography")
    values, flags = payload["value"], payload.get("status", {})
    latest = {}
    for offset, coordinates in enumerate(product(*(dims[axis] for axis in ids))):
        cell = dict(zip(ids, coordinates))
        year, geo = cell["time"], cell["geo"]
        value = _cell(values, offset)
        flag = _cell(flags, offset) or ""
        if (not isinstance(year, str) or not year.isdigit() or len(year) != 4
                or type(value) not in (int, float) or not math.isfinite(value) or value < 0):
            continue
        if geo not in latest or year > latest[geo]["year"]:
            latest[geo] = {"region": REGIONS[geo], "year": year,
                           "name": "First-time asylum applicants (annual)",
                           "value": value, "unit": "people", "indicator": DATASET,
                           "source": "Eurostat", "url": DATA_URL, "flag": str(flag)[:50]}
    return list(latest.values())


def fetch_asylum():
    return parse_asylum(fetch_json(API, timeout=30))
