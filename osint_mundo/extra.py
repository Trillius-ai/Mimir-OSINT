"""Coletores extra: Polymarket, aeronaves militares, IPMA, EMSC e IODA."""
import json
import time

from .fetch import fetch_json

def collect_extra(errors):
    """Polymarket, voos militares, IPMA. Devolve dict para o estado."""
    out = {}
    try:
        evs = fetch_json("https://gamma-api.polymarket.com/events?tag_slug=geopolitics"
                         "&active=true&closed=false&limit=12&order=volume24hr&ascending=false", timeout=20)
        pm = []
        for e in evs:
            m = (e.get("markets") or [{}])[0]
            try:
                prices = json.loads(m.get("outcomePrices") or "[]")
                prob = float(prices[0]) if prices else None
            except Exception:
                prob = None
            if prob is not None and 0.01 < prob < 0.99:
                pm.append({"title": e.get("title"), "prob": round(prob, 3),
                           "vol24": round(float(e.get("volume24hr") or 0)),
                           "end": (e.get("endDate") or "")[:10],
                           "url": "https://polymarket.com/event/" + (e.get("slug") or "")})
        out["polymarket"] = pm[:10]
    except Exception as e:
        errors.append(f"Polymarket: {e}")
    try:
        d = fetch_json("https://api.adsb.lol/v2/mil", timeout=20)
        ac = [a for a in d.get("ac", []) if a.get("lat") is not None]
        out["mil_count"] = len(ac)
        out["mil"] = [{"hex": a.get("hex"), "lat": a["lat"], "lon": a["lon"],
                       "flight": (a.get("flight") or "").strip(), "type": a.get("t") or "",
                       "track": a.get("track"), "gs": a.get("gs"), "alt": a.get("alt_baro")} for a in ac[:300]]
    except Exception as e:
        errors.append(f"ADS-B militar: {e}")
    try:
        warns = fetch_json("https://api.ipma.pt/open-data/forecast/warnings/warnings_www.json", timeout=20)
        seen, pt = set(), []
        for w in warns:
            key = (w.get("awarenessTypeName"), w.get("awarenessLevelID"), w.get("text"))
            if w.get("awarenessLevelID") in ("yellow", "orange", "red") and key not in seen:
                seen.add(key)
                pt.append({"type": w.get("awarenessTypeName"), "level": w.get("awarenessLevelID"),
                           "text": w.get("text") or "", "area": w.get("idAreaAviso"),
                           "end": w.get("endTime")})
        out["ipma"] = sorted(pt, key=lambda x: {"red": 0, "orange": 1, "yellow": 2}[x["level"]])[:15]
    except Exception as e:
        errors.append(f"IPMA: {e}")
    try:
        d = fetch_json("https://www.seismicportal.eu/fdsnws/event/1/query?format=json&limit=20&minmag=4.5&orderby=time", timeout=20)
        out["emsc"] = [{"mag": f["properties"].get("mag"), "place": f["properties"].get("flynn_region"),
                        "lat": f["geometry"]["coordinates"][1], "lon": f["geometry"]["coordinates"][0],
                        "time": f["properties"].get("time")} for f in d.get("features", [])]
    except Exception as e:
        errors.append(f"EMSC: {e}")
    try:
        now = int(time.time())
        d = fetch_json(f"https://api.ioda.inetintel.cc.gatech.edu/v2/outages/summary?entityType=country&from={now-86400}&until={now}&limit=10", timeout=60)
        rows = d.get("data") or []
        out["ioda"] = sorted(
            [{"country": r.get("entity", {}).get("name") or r.get("entity", {}).get("code"),
              "score": (r.get("scores") or {}).get("overall") or r.get("score")} for r in rows if (r.get("scores") or {}).get("overall") or r.get("score")],
            key=lambda x: -(x["score"] or 0))[:10]
    except Exception as e:
        errors.append(f"IODA: {e}")
    return out
