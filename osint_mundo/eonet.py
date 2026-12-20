"""EONET coverage and a versioned, non-authoritative disaster-score comparison."""
from .history import FORMULA_VERSION, PART_KEYS
from .source_health import number

API = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open"
DISPLAY_LIMIT = 30
SHADOW_VERSION = "4-eonet-coverage-1"


def _position(event):
    geometries = event.get("geometry") or []
    if not isinstance(geometries, list):
        return None, None
    geometry = geometries[-1] if geometries else {}
    coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
    while isinstance(coords, list) and coords and isinstance(coords[0], list):
        coords = coords[0]
    if (isinstance(coords, list) and len(coords) >= 2 and number(coords[0])
            and number(coords[1]) and -180 <= coords[0] <= 180 and -90 <= coords[1] <= 90):
        return coords[0], coords[1]
    return None, None


def _fire(row):
    return "fire" in (row["cat"] + row["title"]).lower()


def parse_catalogue(payload):
    """Count unique events in the uncapped response; retain the legacy UI sample."""
    rows = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("invalid EONET catalogue")
    display, unique = [], {}
    for event in rows:
        if not isinstance(event, dict):
            raise ValueError("invalid EONET event")
        event_id, title, categories = event.get("id"), event.get("title"), event.get("categories")
        if (not isinstance(event_id, str) or not event_id or not isinstance(title, str) or not title
                or not isinstance(categories, list) or not categories
                or not isinstance(categories[0], dict) or not isinstance(categories[0].get("title"), str)):
            raise ValueError("invalid EONET event identity/category")
        lon, lat = _position(event)
        row = {"title": title, "cat": categories[0]["title"], "lon": lon, "lat": lat,
               "url": event.get("link") if isinstance(event.get("link"), str) else ""}
        if event_id in unique and unique[event_id] != row:
            raise ValueError("conflicting duplicate EONET event")
        unique[event_id] = row
        if len(display) < DISPLAY_LIMIT:
            display.append(row)
    return display, {"raw_events": len(rows), "unique_events": len(unique),
                     "duplicates": len(rows) - len(unique), "displayed": len(display),
                     "wildfires": sum(_fire(row) for row in unique.values()),
                     "without_location": sum(row["lat"] is None for row in unique.values())}


def disaster_points(strong, orange_red, total, fires):
    """Existing v4 formula, applied to explicitly supplied counts."""
    return min(12, strong * 4 + orange_red * 2 + min(2.4, total * 0.08) + min(1.6, fires * 0.24))


def shadow_score(parts, index, quality, eonet, strong, orange_red):
    """Paired comparison only. Never feed into history version, forecasts or alerts."""
    result = {"version": SHADOW_VERSION, "base_version": FORMULA_VERSION,
              "base_index": index, "index": None, "delta": None,
              "coverage": quality["coverage"], "provisional": True, "status": "unavailable"}
    if eonet is None or "disasters" in quality.get("stale", []):
        return result
    name = PART_KEYS["disasters"]
    alternative = disaster_points(strong, orange_red, eonet["unique_events"], eonet["wildfires"])
    score = round(sum(parts.values()) - parts[name] + alternative)
    result.update(index=score, delta=score - index,
                  disaster_points=round(alternative, 2), base_disaster_points=round(parts[name], 2),
                  provisional=bool(quality.get("provisional")),
                  status="provisional" if quality.get("provisional") else "paired",
                  eonet=eonet)
    return result
