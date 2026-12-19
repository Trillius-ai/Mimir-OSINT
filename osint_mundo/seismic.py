"""Public earthquake catalogue comparison; not an emergency alert service."""
import math
from datetime import datetime, timezone
from urllib.parse import urlencode

from .news import safe_url

EMSC_URL = "https://www.seismicportal.eu/fdsnws/event/1/query?"
MAX_DISTANCE_KM = 60
MAX_TIME_SECONDS = 45
MAX_MAG_DIFF = 0.6


def _number(value):
    if isinstance(value, bool):
        raise ValueError("boolean measurement")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite measurement")
    return number


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError("missing event time")
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        # FDSN origin times use UTC.
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc)


def _row(source, event_id, mag, place, lat, lon, timestamp, url):
    lat, lon, mag = map(_number, (lat, lon, mag))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= mag <= 10):
        raise ValueError("invalid earthquake measurements")
    if not event_id or not isinstance(event_id, str) or not safe_url(url):
        raise ValueError("missing catalogue reference")
    return {"source": source, "id": event_id[:100], "mag": mag,
            "place": str(place or "")[:300], "lat": lat, "lon": lon,
            "time": _timestamp(timestamp).isoformat(), "url": url}


def parse_catalog(payload, source, limit):
    """Skip isolated malformed records, but distinguish broken from empty feeds."""
    if source not in ("USGS", "EMSC") or not isinstance(payload, dict):
        raise ValueError("invalid catalogue")
    features = payload.get("features")
    if not isinstance(features, list):
        raise ValueError("missing catalogue features")
    rows = {}
    for feature in features[:limit]:
        try:
            p = feature["properties"]
            lon, lat = feature["geometry"]["coordinates"][:2]
            if source == "USGS":
                stamp = datetime.fromtimestamp(_number(p["time"]) / 1000, timezone.utc).isoformat()
                event_id = feature.get("id")
                url = p["url"]
            else:
                stamp = p["time"]
                event_id = p.get("unid") or feature.get("id")
                url = EMSC_URL + urlencode({"format": "json", "eventid": event_id})
            row = _row(source, event_id, p["mag"], p.get("place") or p.get("flynn_region"),
                       lat, lon, stamp, url)
            if source == "USGS":
                row["tsunami"] = bool(p.get("tsunami"))
            rows.setdefault(row["id"], row)
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, OSError):
            continue
    if features and not rows:
        raise ValueError("no valid catalogue observations")
    return list(rows.values())


def _difference(a, b):
    dt = abs((_timestamp(a["time"]) - _timestamp(b["time"])).total_seconds())
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    dlat = lat2 - lat1
    dlon = math.radians(b["lon"] - a["lon"])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    distance = 6371 * 2 * math.asin(math.sqrt(min(1, max(0, h))))
    dm = abs(a["mag"] - b["mag"])
    if dt <= MAX_TIME_SECONDS and distance <= MAX_DISTANCE_KM and dm <= MAX_MAG_DIFF + 1e-9:
        return {"seconds": round(dt, 1), "km": round(distance, 1), "magnitude": round(dm, 2)}
    return None


def compare_catalogues(usgs, emsc, now):
    """Only mutually unique matches; ambiguous clusters are not resolved."""
    sources = {"USGS": usgs, "EMSC": emsc}
    status = {name: "unavailable" if rows is None else "ok" for name, rows in sources.items()}
    result = {"observed": now.isoformat(), "sources": status, "counts": {
        name: None if rows is None else len(rows) for name, rows in sources.items()},
        "matches": [], "ambiguous": 0}
    if usgs is None or emsc is None:
        return result
    candidates = {}
    reverse = {}
    for i, a in enumerate(usgs):
        for j, b in enumerate(emsc):
            diff = _difference(a, b)
            if diff is not None:
                candidates.setdefault(i, []).append((j, diff))
                reverse.setdefault(j, []).append(i)
    for i, matches in candidates.items():
        if len(matches) != 1 or len(reverse[matches[0][0]]) != 1:
            result["ambiguous"] += 1
            continue
        j, diff = matches[0]
        result["matches"].append({"usgs": usgs[i], "emsc": emsc[j], "difference": diff,
                                  "relation": "candidate_same_event"})
    return result
